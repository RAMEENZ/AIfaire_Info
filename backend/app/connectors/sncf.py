"""Alertes trafic SNCF : flux SIRI Lite « Situation Exchange » (open data).

Source : jeu « Réseau SNCF TGV, Intercités et TER » du Point d'Accès National aux
données de mobilité (transport.data.gouv.fr), licence ODbL (SNCF). Le flux SIRI
SX Lite est servi en XML par le proxy du PAN et mis à jour en continu.

Pourquoi ce flux : le portail ressources.data.sncf.com (Opendatasoft) n'expose
plus aucun des jeux « disruptions » que ce connecteur interrogeait (tous en 404,
soit 30 échecs par jour du 09 au 16/12/2026). Il n'y reste que
« temps-reel-siri-sx-lite », qui est ce même flux.

Ce qu'il contient : TOUS les messages d'exploitation, en six langues (385
situations le 16/12/2026). L'immense majorité concerne UN train (« Votre train
est retardé », « Voitures hors quai », « Positionnement rame ») ou UNE gare
(guichet fermé, distributeur en panne), sans numéro de train ni gare
exploitable : sans valeur dans un fil d'actualité, qu'elle noierait. On ne garde
que les perturbations de circulation d'une ligne ou d'un secteur.

Gravité : jamais plus de 1. Le niveau 2 ouvre le brief d'alertes et les
notifications push (pipeline/push.py) ; il est réservé aux alertes officielles
(météo, crues, séismes), pas à un trafic ralenti.
"""
import hashlib
import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any

import httpx

from app.connectors.base import BaseConnector, SourceUnavailable
from app.connectors.xml_utils import couper as _couper, date_utc as _dt, lire_xml, texte_brut as _texte

logger = logging.getLogger("connector.sncf")

_URL = "https://proxy.transport.data.gouv.fr/resource/sncf-siri-lite-situation-exchange"
# Page du jeu de données : les situations n'ont pas d'URL propre, source_url
# (clé d'unicité des événements) en dérive par un fragment stable.
_PAGE_SOURCE = "https://transport.data.gouv.fr/datasets/horaires-sncf"

UA = "faire-info/1.0"

# Même plafond que l'ancien connecteur (limit=100 côté Opendatasoft).
_MAX_EVENEMENTS = 100
# Un flux de cette taille sans AUCUN texte français a changé de schéma.
_SEUIL_SCHEMA = 50

_LANG = "{http://www.w3.org/XML/1998/namespace}lang"
# Avancement SIRI d'une situation qui n'est plus (ou pas encore) d'actualité.
_AVANCEMENT_INACTIF = frozenset({"draft", "pendingapproval", "closing", "closed"})

# Perturbation de circulation en cours : une ligne, un secteur, une gare.
_PERTURBATION = tuple(re.compile(p, re.I) for p in (
    r"trafic (?:est |reste |restera |restent )?(?:fortement |totalement |très )?(?:interrompu|perturbé|ralenti|suspendu)",
    r"circulations? .{0,60}?(?:perturbée?s?|ralentie?s?|interrompue?s?|suspendue?s?)",
    r"perturbe(?:nt)? (?:actuellement |fortement )?(?:la circulation|le trafic)",
    r"ralentissements? des circulations",
    r"plan de transport (?:est |fait l['’]objet d['’])?(?:adapté|adaptations?|modifié)",
    r"obstacle sur la voie",
    r"\ba heurté\b",
    r"panne d['’]une installation",
    r"panne de signalisation",
    r"mouvement social|\bgrève\b",
    r"bagage abandonné|accident de personne|\bincendie\b|inondation|intempéries|tempête",
))
# Information de même nature, sans perturbation en cours : retour à la normale,
# travaux qui coupent la circulation.
_INFORMATION = tuple(re.compile(p, re.I) for p in (
    r"reprise (?:progressive )?du trafic",
    r"remise en circulation",
    r"travaux .{0,160}?(?:interrompent|interrompu|suppriment|supprimés)",
    r"impact(?:ant|e|ent)? (?:sur )?les circulations|adaptations? des circulations",
))
_TRAVAUX = re.compile(r"\btravaux\b", re.I)

# Remplissage pur (« Plus d'information : ») : le détail dit tout.
_REMPLISSAGE = re.compile(
    r"^(?:plus d['’]infos?(?:rmations?)?|informations?|perturbations?|perturbation publiée à [\d:h]+)\s*[:.]?$",
    re.I,
)
# Titres sans contenu : le remplissage, et les intitulés vagues (« Trafic perturbé »,
# « Reprise progressive du trafic ») que le détail précise.
_TITRE_VIDE = re.compile(
    r"^(?:trafic perturbé(?: depuis [\dh]+)?|reprise (?:progressive )?du trafic|remise en circulation)\s*[:.]?$",
    re.I,
)
# Message propre à UN train : « Attention, votre TGV… », « Votre train… », « TER 865810 »,
# « liO Train », ou tout titre portant un numéro de train (5 ou 6 chiffres).
_TITRE_PAR_TRAIN = re.compile(
    r"^(?:attention\b|votre\b|train\b|lio train\b|ter\b.*\d)|\b\d{5,6}\b|\bn°\s*\d{3,6}\b", re.I
)
_CAUSE = re.compile(r"\bcause\s*:\s*(.+?)(?:\.\s|\.$|$)", re.I)
_TITRE_MAX = 130


def _en_francais(situation: ET.Element, champ: str) -> str:
    """Texte français du premier ``champ`` dont la langue est le français.

    Le flux répète Summary / Detail / Description en six langues, avec la langue
    en MAJUSCULES (``lang="FR"``).
    """
    for enfant in situation.findall("{*}" + champ):
        if (enfant.get(_LANG) or "").lower().startswith("fr"):
            return _texte(enfant.text)
    return ""


def _gravite(texte: str) -> int | None:
    """1 : perturbation de circulation en cours ; 0 : information associée
    (reprise, travaux annoncés) ; None : hors sujet (message propre à un train
    ou à une gare)."""
    if any(p.search(texte) for p in _PERTURBATION):
        # Des travaux annoncés ne sont pas une perturbation en cours : le flux
        # les publie des semaines avant leur début, avec une validité déjà ouverte.
        return 0 if _TRAVAUX.search(texte) else 1
    if any(p.search(texte) for p in _INFORMATION):
        return 0
    return None


def _est_vide(texte: str) -> bool:
    """Texte de remplissage ou intitulé trop vague pour servir de titre."""
    texte = texte.strip()
    return bool(_REMPLISSAGE.match(texte) or _TITRE_VIDE.match(texte))


def _titre(resume: str, detail: str) -> str:
    """Titre d'affichage : le résumé du flux, complété quand il ne dit rien.

    « Trafic perturbé » ou « Reprise progressive du trafic » sans la cause ni le
    lieu n'apprennent rien : on y joint la cause quand le détail la donne, sinon
    sa première phrase.
    """
    base = resume.rstrip(" :")
    if base and not _est_vide(resume):
        return _couper(base, _TITRE_MAX, prefer_sentence=True)
    # Un intitulé vague mais porteur de sens (« Trafic perturbé ») reste en tête
    # du titre ; du simple remplissage (« Plus d'information : ») est abandonné.
    vague = "" if _REMPLISSAGE.match(resume.strip()) else base
    cause = _CAUSE.search(detail)
    if cause:
        return _couper(f"{vague or 'Trafic perturbé'} ({cause.group(1).strip(' .')})", _TITRE_MAX)
    premiere = re.split(r"(?<=[.!?])\s", detail, maxsplit=1)[0] if detail else ""
    return _couper(premiere or vague or "Perturbation SNCF", _TITRE_MAX, prefer_sentence=True)


def _description(titre: str, *textes: str) -> str | None:
    """Premier texte du flux qui apporte quelque chose : ni vide, ni de
    remplissage (« Plus d'information : »), ni répétition du titre."""
    cible = re.sub(r"\W+", " ", titre.lower()).strip()
    for texte in textes:
        if not texte or _est_vide(texte):
            continue
        if re.sub(r"\W+", " ", texte.lower()).strip() == cible:
            continue
        return _couper(texte, 400, prefer_sentence=True)
    return None


def _verifier_schema(racine: ET.Element, situations: list[ET.Element]) -> None:
    """Lève SourceUnavailable si le document n'a pas la forme d'un flux SIRI SX.

    Deux dérives silencieuses effaceraient les perturbations en cours (le
    connecteur est en replace_on_ingest, où « aucune perturbation » signifie
    « retour au calme ») : un document qui n'est pas du SIRI, et un flux dont
    les textes français ont disparu (champ renommé).
    """
    if racine.find(".//{*}SituationExchangeDelivery") is None:
        raise SourceUnavailable("SNCF : le document reçu n'est pas un flux SIRI Situation Exchange")
    if len(situations) >= _SEUIL_SCHEMA and not any(_en_francais(s, "Summary") for s in situations):
        raise SourceUnavailable(
            f"SNCF : aucun des {len(situations)} messages n'a de texte français (schéma modifié ?)"
        )


def _evenement(situation: ET.Element, maintenant: datetime) -> tuple[int, datetime, dict[str, Any]] | None:
    """(gravité, date, événement) d'une situation, ou None si elle n'est pas
    une perturbation de circulation en cours."""
    numero = situation.findtext("{*}SituationNumber", "").strip()
    if not numero:
        return None
    if situation.findtext("{*}Progress", "").strip().lower() in _AVANCEMENT_INACTIF:
        return None

    periode = situation.find("{*}ValidityPeriod")
    debut = _dt(periode.findtext("{*}StartTime")) if periode is not None else None
    fin = _dt(periode.findtext("{*}EndTime")) if periode is not None else None
    if (debut and debut > maintenant) or (fin and fin < maintenant):
        return None  # à venir, ou échue

    resume = _en_francais(situation, "Summary")
    detail = _en_francais(situation, "Detail")
    complement = _en_francais(situation, "Description")
    gravite = _gravite(" ".join(t for t in (resume, detail, complement) if t))
    if gravite is None:
        return None

    titre = _titre(resume, detail or complement)
    if _TITRE_PAR_TRAIN.search(titre):
        return None
    description = _description(titre, detail, complement, resume)
    publication = debut or _dt(situation.findtext("{*}CreationTime")) or maintenant
    return gravite, publication, {
        "source": "sncf",
        "source_url": f"{_PAGE_SOURCE}#{hashlib.sha1(numero.encode('utf-8')).hexdigest()[:16]}",
        "titre": titre,
        "auteur": "SNCF",
        "date_publication": publication.isoformat(),
        "date_evenement": None,
        "categorie": "transport",
        "gravite": gravite,
        "lieu_nom": None,
        "lieu_code_insee": None,
        "lieu_niveau": "national",
        "resume_ia": description,
        "skip_extraction": True,
    }


def parse_situations(contenu: bytes, maintenant: datetime | None = None) -> list[dict[str, Any]]:
    """Événements (perturbations de circulation en cours) d'un flux SIRI SX Lite.

    Lève SourceUnavailable si ``contenu`` n'est pas un flux exploitable. Une
    liste vide signifie « flux valide, aucune perturbation » : un vrai calme.
    """
    maintenant = maintenant or datetime.now(timezone.utc)
    racine = lire_xml(contenu, "SNCF")
    situations = racine.findall(".//{*}PtSituationElement")
    _verifier_schema(racine, situations)

    candidats: list[tuple[int, datetime, dict[str, Any]]] = []
    for situation in situations:
        try:
            trouve = _evenement(situation, maintenant)
        except Exception as exc:  # une situation illisible ne doit pas coûter les autres
            logger.warning("Situation SNCF ignorée (%s) : %s", situation.findtext("{*}SituationNumber", "?"), exc)
            continue
        if trouve:
            candidats.append(trouve)

    # Gravité décroissante, puis plus récent d'abord. Un même incident est publié
    # plusieurs fois (un message par offre : TGV, Intercités, TER) sous un titre
    # identique : seul le premier, donc le plus récent, est gardé.
    candidats.sort(key=lambda c: (c[0], c[1]), reverse=True)
    vus: set[str] = set()
    evenements: list[dict[str, Any]] = []
    for _gravite_, _date, evt in candidats:
        cle = re.sub(r"\W+", " ", evt["titre"].lower()).strip()
        if cle in vus:
            continue
        vus.add(cle)
        evenements.append(evt)
    return evenements[:_MAX_EVENEMENTS]


class SNCFConnector(BaseConnector):
    @property
    def name(self) -> str:
        return "sncf"

    @property
    def replace_on_ingest(self) -> bool:
        return True

    async def fetch(self) -> list[dict[str, Any]]:
        try:
            async with httpx.AsyncClient(
                timeout=30.0, headers={"User-Agent": UA}, follow_redirects=True
            ) as client:
                resp = await client.get(_URL)
        except Exception as exc:
            raise SourceUnavailable(f"SNCF : flux SIRI injoignable ({type(exc).__name__}: {exc})") from exc
        if resp.status_code != 200:
            raise SourceUnavailable(f"SNCF : flux SIRI en erreur HTTP {resp.status_code}")

        # Lever plutôt que renvoyer [] : en replace_on_ingest, le vide effacerait
        # les perturbations en cours (cf. base.SourceUnavailable).
        evenements = parse_situations(resp.content)
        self._logger.info("SNCF : %d perturbation(s) de circulation en cours", len(evenements))
        return evenements
