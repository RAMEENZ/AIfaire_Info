"""Appel unique à l'API Mistral, avec reprise sur limitation de débit.

Extracteur et brief interrogeaient tous deux Mistral avec un `except Exception`
qui renvoyait None : un HTTP 429 — « trop de requêtes, réessayez » — était donc
traité comme un échec définitif. Conséquences observées le 11/08/2026 sur un
échantillon de 15 articles, dont 3 en 429 :

  - l'extracteur retombait sur les règles, produisant un résumé tronqué en
    milieu de phrase (« Le procès d'un réseau de stupéfiants, dont le »),
    aucun tag et un lieu « national » ;
  - le brief, lui, n'aurait tout simplement pas été produit.

Or un 429 se résout en attendant. Le distinguer d'une vraie panne est la
différence entre une dégradation silencieuse et un service fiable.
"""
import asyncio
import logging
import random
import time
from typing import Any, Optional

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

_URL = "https://api.mistral.ai/v1/chat/completions"

# Espacement minimal entre deux départs de requête. La reprise seule ne
# suffisait pas : relevé du 11/08/2026, 5 articles sur 15 ont épuisé leurs
# quatre tentatives en 429. C'était traiter le symptôme — dix appels
# simultanés contre une API limitée en débit produisent forcément des refus,
# et les dix reprises se télescopent ensuite au même instant. On borne donc le
# DÉBIT à la source, comme pour les hôtes RSS ; la reprise ne sert plus qu'aux
# aléas résiduels.
_verrou_cadence = asyncio.Lock()
_dernier_depart = 0.0


async def _respecter_la_cadence() -> None:
    """Retarde le départ pour qu'aucune requête n'en suive une autre de trop près."""
    intervalle = settings.MISTRAL_MIN_INTERVAL_SECONDS
    if intervalle <= 0:
        return
    global _dernier_depart
    # Le verrou sérialise la DÉCISION d'horaire, pas la requête elle-même :
    # les appels restent concurrents, ils partent simplement en file.
    async with _verrou_cadence:
        attente = intervalle - (time.monotonic() - _dernier_depart)
        if attente > 0:
            await asyncio.sleep(attente)
        _dernier_depart = time.monotonic()

# Codes qui méritent une seconde chance : limitation de débit et pannes
# transitoires côté serveur. Un 401 ou un 400 ne se répareront pas en attendant.
_CODES_REESSAYABLES = frozenset({429, 500, 502, 503, 504})


# ── Disjoncteur ──────────────────────────────────────────────────────────────
# La reprise sur 429 suppose que la fenêtre se rouvre « bientôt ». C'est vrai
# d'une limite de débit, faux d'un refus permanent : chaque article paie alors
# quand même ses MISTRAL_MAX_RETRIES tentatives.
#
# Mesuré en production le 03/09/2026 : HTTP 429 « rate_limited », y compris sur
# une requête isolée, sept jours durant. D'abord attribué à un quota épuisé, le
# refus venait en fait du MODÈLE sorti du palier gratuit (diagnostic du 20/09,
# PR #92) — voir _limite_nulle, qui le reconnaît désormais du premier coup. Chaque
# ingestion a continué d'émettre ~105 articles × 4 tentatives = 420 appels voués
# à l'échec, trois fois par jour — de l'ordre de 10 000 appels perdus, et
# plusieurs minutes d'attente ajoutées à chaque run pour un résultat identique
# (le repli par règles).
#
# Même remède que pour les flux RSS morts (FeedCircuitBreaker) : après
# MISTRAL_CIRCUIT_THRESHOLD échecs DÉFINITIFS d'affilée, on cesse d'appeler
# pendant MISTRAL_CIRCUIT_COOLDOWN_SECONDS, puis on retente. L'extraction
# retombe immédiatement sur les règles, sans attendre ; le brief échoue tout de
# suite au lieu de mettre une minute à le faire.
_echecs_consecutifs = 0
_circuit_ouvert_jusqua = 0.0
# Cause connue de l'ouverture, quand elle est plus précise qu'un compte
# d'échecs (modèle hors palier). Exposée par /api/metrics → llm_circuit.
_raison_ouverture: Optional[str] = None


def _limite_nulle(resp: httpx.Response) -> Optional[str]:
    """En-tête ``x-ratelimit-limit-*`` qui vaut 0, s'il y en a un.

    Un 429 n'a pas toujours le même sens. « Limite atteinte » se résout en
    patientant ; « limite NULLE » veut dire que ce modèle n'est pas ouvert à ce
    palier, et aucune attente n'y changera rien. Le 03/09/2026, Mistral a
    répondu `x-ratelimit-limit-req-minute: 0` sur mistral-small-latest, sorti
    du palier gratuit — et 200 sur open-mistral-nemo, à la même seconde, avec
    la même clé. Traité comme une limitation de débit, ce refus a coûté
    dix-sept jours de brief figé avant d'être compris.
    """
    for nom, valeur in resp.headers.items():
        if nom.lower().startswith("x-ratelimit-limit") and valeur.strip() == "0":
            return nom
    return None


def _ouvrir_le_circuit(raison: str) -> None:
    """Ouvre le circuit sans attendre le seuil : la cause est connue et durable."""
    global _circuit_ouvert_jusqua, _raison_ouverture
    if settings.MISTRAL_CIRCUIT_THRESHOLD <= 0:
        return  # disjoncteur désactivé par configuration
    _circuit_ouvert_jusqua = time.monotonic() + settings.MISTRAL_CIRCUIT_COOLDOWN_SECONDS
    _raison_ouverture = raison


def _circuit_est_ouvert() -> bool:
    return time.monotonic() < _circuit_ouvert_jusqua


def _noter_echec(etiquette: str) -> None:
    """Comptabilise un échec définitif ; ouvre le circuit au seuil."""
    global _echecs_consecutifs, _circuit_ouvert_jusqua
    _echecs_consecutifs += 1
    seuil = settings.MISTRAL_CIRCUIT_THRESHOLD
    if seuil > 0 and _echecs_consecutifs >= seuil and not _circuit_est_ouvert():
        repos = settings.MISTRAL_CIRCUIT_COOLDOWN_SECONDS
        _circuit_ouvert_jusqua = time.monotonic() + repos
        logger.warning(
            "Mistral : %d échecs définitifs d'affilée — appels suspendus %d s "
            "(l'extraction retombe sur les règles, le brief ne sera pas produit). "
            "Dernier contexte : %s",
            _echecs_consecutifs, repos, etiquette or "—",
        )


def _noter_succes() -> None:
    """Referme le circuit ; signale un rétablissement après panne."""
    global _echecs_consecutifs, _circuit_ouvert_jusqua, _raison_ouverture
    if _echecs_consecutifs >= settings.MISTRAL_CIRCUIT_THRESHOLD > 0:
        logger.warning("Mistral : rétabli après %d échecs consécutifs", _echecs_consecutifs)
    _echecs_consecutifs = 0
    _circuit_ouvert_jusqua = 0.0
    _raison_ouverture = None


def etat_disjoncteur() -> dict[str, Any]:
    """État du disjoncteur — pour la supervision et les tests."""
    restant = max(0.0, _circuit_ouvert_jusqua - time.monotonic())
    return {
        "ouvert": _circuit_est_ouvert(),
        "echecs_consecutifs": _echecs_consecutifs,
        "reprise_dans_secondes": round(restant),
        "raison": _raison_ouverture,
    }


def reinitialiser_disjoncteur() -> None:
    """Remet le disjoncteur à zéro (tests, et redémarrage à chaud)."""
    global _echecs_consecutifs, _circuit_ouvert_jusqua, _raison_ouverture
    _echecs_consecutifs = 0
    _circuit_ouvert_jusqua = 0.0
    _raison_ouverture = None

# Client partagé : `chat()` est appelé une fois par article, soit jusqu'à
# MAX_PRESSE_ARTICLES fois par ingestion, plus le brief. Un client par appel
# rouvrait une connexion et refaisait une poignée de main TLS à chaque fois,
# vers le même hôte — le geocodeur avait déjà ce correctif (geocoder.py).
# `max_connections` suit MISTRAL_MAX_CONCURRENCY : au-delà, les appels
# attendent de toute façon la cadence minimale.
_CLIENT: httpx.AsyncClient | None = None


def _client() -> httpx.AsyncClient:
    global _CLIENT
    if _CLIENT is None or _CLIENT.is_closed:
        # Pas de timeout au niveau du client : il varie d'un appel à l'autre
        # (l'extraction et le brief n'ont pas les mêmes besoins) et se passe
        # donc par requête. Le figer ici imposerait à tous celui du premier
        # appelant.
        _CLIENT = httpx.AsyncClient(
            limits=httpx.Limits(max_connections=8, max_keepalive_connections=4),
        )
    return _CLIENT


async def close_client() -> None:
    """Ferme le client partagé (appelé à l'arrêt de l'application)."""
    global _CLIENT
    if _CLIENT is not None and not _CLIENT.is_closed:
        await _CLIENT.aclose()
        _CLIENT = None


def _delai_avant_reprise(resp: Optional[httpx.Response], tentative: int) -> float:
    """Combien de temps patienter avant la tentative suivante.

    Respecte l'en-tête `Retry-After` quand l'API le fournit — elle sait mieux
    que nous quand sa fenêtre se rouvre. À défaut, recul exponentiel. Le bruit
    aléatoire évite que les appels concurrents, tous repoussés ensemble, ne
    repartent à la même seconde et ne provoquent un nouveau 429.
    """
    if resp is not None:
        brut = resp.headers.get("Retry-After")
        if brut:
            try:
                # Borné : une API qui annonce 300 s ne doit pas figer l'ingestion.
                return min(float(brut), 30.0)
            except ValueError:
                pass
    return min(2.0 ** tentative, 16.0) + random.uniform(0, 0.5)


async def chat(
    messages: list[dict[str, str]],
    *,
    max_tokens: int,
    temperature: float,
    response_format: Optional[dict[str, str]] = None,
    timeout: float = 30.0,
    etiquette: str = "",
) -> Optional[str]:
    """Une complétion Mistral. Retourne le texte, ou None si tout a échoué.

    `etiquette` n'apparaît que dans les journaux, pour situer l'appel.
    """
    if not settings.MISTRAL_API_KEY:
        return None

    # Circuit ouvert : on n'appelle pas. Sans clé configurée on est sorti plus
    # haut, donc aucun risque de compter comme « panne » une absence de clé.
    if _circuit_est_ouvert():
        logger.debug("Mistral %s : circuit ouvert, appel ignoré", etiquette)
        return None

    charge: dict[str, Any] = {
        "model": settings.MISTRAL_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if response_format is not None:
        charge["response_format"] = response_format

    tentatives = max(1, settings.MISTRAL_MAX_RETRIES)
    client = _client()
    for tentative in range(tentatives):
        try:
            await _respecter_la_cadence()
            resp = await client.post(
                _URL,
                headers={
                    "Authorization": f"Bearer {settings.MISTRAL_API_KEY}",
                    "Content-Type": "application/json",
                },
                json=charge,
                timeout=timeout,
            )
            resp.raise_for_status()
            contenu = resp.json()["choices"][0]["message"]["content"].strip()
            _noter_succes()
            return contenu

        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            entete_nulle = _limite_nulle(exc.response) if code == 429 else None
            if entete_nulle:
                raison = (f"modèle « {settings.MISTRAL_MODEL} » inaccessible à ce palier "
                          f"({entete_nulle}: 0) — changer MISTRAL_MODEL")
                logger.error("Mistral %s : %s. Ce n'est pas une limitation de débit : "
                             "aucune reprise ne la lèvera.", etiquette, raison)
                _noter_echec(f"{etiquette} HTTP 429, limite nulle")
                _ouvrir_le_circuit(raison)
                return None
            if code not in _CODES_REESSAYABLES or tentative == tentatives - 1:
                logger.warning("Mistral %s : HTTP %d%s", etiquette, code,
                               " (dernière tentative)" if code in _CODES_REESSAYABLES else "")
                _noter_echec(f"{etiquette} HTTP {code}")
                return None
            attente = _delai_avant_reprise(exc.response, tentative)
            logger.info("Mistral %s : HTTP %d, reprise dans %.1f s (%d/%d)",
                        etiquette, code, attente, tentative + 1, tentatives)
            await asyncio.sleep(attente)

        except (httpx.TimeoutException, httpx.TransportError) as exc:
            # Coupure réseau : même traitement qu'un 5xx.
            if tentative == tentatives - 1:
                logger.warning("Mistral %s : %s (dernière tentative)", etiquette, exc)
                _noter_echec(f"{etiquette} {type(exc).__name__}")
                return None
            attente = _delai_avant_reprise(None, tentative)
            logger.info("Mistral %s : %s, reprise dans %.1f s (%d/%d)",
                        etiquette, type(exc).__name__, attente, tentative + 1, tentatives)
            await asyncio.sleep(attente)

        except Exception as exc:
            # Réponse illisible, JSON inattendu… : rien à gagner à insister.
            logger.warning("Mistral %s : %s", etiquette, exc)
            _noter_echec(f"{etiquette} {type(exc).__name__}")
            return None

    return None
