import asyncio
import html as _html
import time
import re as _re
import unicodedata
import feedparser
import httpx
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

from app.config import settings
from app.connectors.base import BaseConnector
from app.connectors.rss_dates import entry_datetime

# La liste des flux vit dans presse_feeds.py (données). Ré-exportée ici :
# `from app.connectors.presse_rss import RSS_FEEDS` reste valable, et c'est
# CE nom que le connecteur lit — un test peut donc le remplacer.
from app.connectors.presse_feeds import RSS_FEEDS

UA = "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"

# En-têtes d'un vrai navigateur. Un User-Agent Firefox envoyé SEUL, sans aucun
# en-tête d'acceptation, est une signature de robot que beaucoup de WAF
# repèrent. Cela n'annule pas un blocage d'IP déjà posé, mais évite d'en
# mériter de nouveaux.
# PAS d'Accept-Encoding ici : httpx compose le sien à partir des codecs
# réellement installés (gzip, deflate — pas Brotli, absent des dépendances).
# L'annoncer à la main fait répondre les serveurs en Brotli, que le client ne
# sait pas décoder : le corps arrive en binaire illisible sous un HTTP 200, et
# le flux paraît vide sans qu'aucune erreur ne soit levée. Constaté sur
# letelegramme.fr — 20 entrées sans l'en-tête, 0 avec.
BROWSER_HEADERS = {
    "User-Agent": UA,
    "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, text/xml;q=0.8, */*;q=0.5",
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.5",
    "Cache-Control": "no-cache",
}
# Articles older than this are skipped — matches presse_rss TTL in purge.py
_MAX_ARTICLE_AGE = timedelta(hours=72)

# Limit simultaneous HTTP requests to avoid overwhelming news sites or the local connection pool
_FETCH_SEMAPHORE = asyncio.Semaphore(20)

# Limite de concurrence PAR HÔTE : plusieurs flux d'un même éditeur (12 flux
# Le Télégramme, 43 France Bleu, 13 actu.fr…) partaient simultanément vers le
# même serveur — rafale que les WAF anti-bot sanctionnent en 403 (constaté sur
# letelegramme.fr en 07/2026 : 403 en production sur les 12 flux d'un coup,
# alors que chaque flux pris isolément répond 200, même avec notre User-Agent).
_HOST_CONCURRENCY = 3
_host_semaphores: dict[str, asyncio.Semaphore] = {}

# Intervalle minimal entre deux requêtes vers un même hôte (voir
# FEED_HOST_MIN_INTERVAL_SECONDS). La concurrence seule ne borne pas le DÉBIT :
# trois requêtes simultanées qui se renouvellent aussitôt, ce sont toujours des
# dizaines d'appels en quelques secondes vers le même éditeur.
#
# Le dimensionnement est contraint par le plus gros hôte : actu.fr compte 114
# flux, soit 114 × l'intervalle en temps sérialisé, à tenir dans les 120 s de
# CONNECTOR_FETCH_TIMEOUT_SECONDS. À 0,3 s → 34 s, marge confortable ; à 0,7 s
# → 80 s, trop juste.
_host_last_request: dict[str, float] = {}


def _host_semaphore(url: str) -> asyncio.Semaphore:
    host = urlparse(url).hostname or ""
    sem = _host_semaphores.get(host)
    if sem is None:
        sem = _host_semaphores[host] = asyncio.Semaphore(_HOST_CONCURRENCY)
    return sem


async def _respect_host_interval(url: str) -> None:
    """Attend le temps qu'il faut pour espacer les requêtes vers un même hôte.

    Appelé sous le sémaphore de l'hôte : la lecture puis l'écriture de
    l'horodatage sont séparées par un await, mais la concurrence par hôte est
    déjà bornée et un léger chevauchement ne coûte qu'un espacement imparfait.
    """
    host = urlparse(url).hostname or ""
    if not host:
        return
    intervalle = settings.FEED_HOST_MIN_INTERVAL_SECONDS
    if intervalle <= 0:
        return
    maintenant = time.monotonic()
    precedent = _host_last_request.get(host)
    if precedent is not None:
        attente = intervalle - (maintenant - precedent)
        if attente > 0:
            await asyncio.sleep(attente)
    _host_last_request[host] = time.monotonic()

# Plafond d'articles conservés par flux (les plus récents). Évite qu'un flux
# volumineux (Google News renvoie ~100 entrées) ne monopolise à lui seul le
# budget de traitement IA au détriment de la diversité des sources.
_MAX_PER_FEED = 25


def _round_robin(items: list[dict[str, Any]], max_n: int) -> list[dict[str, Any]]:
    """Jusqu'à max_n articles, un par flux et par tour (tête la plus fraîche
    d'abord), au lieu des N plus récents tous flux confondus. Les articles
    doivent porter une clé "_feed" identifiant leur flux d'origine."""
    by_feed: dict[Any, list[dict[str, Any]]] = {}
    for it in items:
        by_feed.setdefault(it.get("_feed"), []).append(it)
    for group in by_feed.values():
        group.sort(key=lambda it: it.get("date_publication") or "", reverse=True)
    # Flux ordonnés par récence de leur tête : les sources fraîches passent d'abord.
    ordered = sorted(by_feed.values(),
                     key=lambda g: g[0].get("date_publication") or "", reverse=True)
    selected: list[dict[str, Any]] = []
    depth = 0
    while len(selected) < max_n:
        advanced = False
        for group in ordered:
            if depth < len(group):
                selected.append(group[depth])
                advanced = True
                if len(selected) >= max_n:
                    break
        if not advanced:
            break
        depth += 1
    return selected


def _select_diverse(
    items: list[dict[str, Any]], max_n: int, part_nationale: float = 1.0
) -> list[dict[str, Any]]:
    """Sélectionne jusqu'à max_n articles en RÉPARTISSANT le plafond entre flux,
    au lieu de garder les N plus récents tous flux confondus.

    Le tri global par récence laissait les gros publicateurs (Le Parisien poste
    en continu) monopoliser le plafond et évinçait les flux régionaux. D'où le
    round-robin par flux (_round_robin) — qui exploite la diversité
    géographique des sources, et capte plus d'actu.fr/Ouest-France, qui
    encodent l'INSEE/CP → commune exacte sur la carte.

    Restait un biais du même ordre : au premier tour, les flux passent par
    fraîcheur de leur tête, et les nationaux (Le Monde, BFM, Frandroid…)
    publient en continu. Les 56 flux sans région — 7 % des 848 — pouvaient
    ainsi prendre près de la moitié des places à chaque passage. D'où
    ``part_nationale`` : la part maximale du plafond accordée aux flux sans
    région (``lieu_nom`` vide). Les places que les flux régionaux ne
    remplissent pas leur reviennent : rien n'est perdu.
    """
    if max_n <= 0:
        return []
    quota = max(0, round(max_n * part_nationale))
    selected: list[dict[str, Any]] = []
    reportes: list[dict[str, Any]] = []
    nationaux = 0
    # L'ordre du round-robin est conservé ; un national au-delà de sa part
    # cède sa place au suivant, et n'est repris que si les régionaux manquent.
    for it in _round_robin(items, len(items)):
        if len(selected) >= max_n:
            break
        if not it.get("lieu_nom"):
            if nationaux >= quota:
                reportes.append(it)
                continue
            nationaux += 1
        selected.append(it)
    selected.extend(reportes[: max_n - len(selected)])
    return selected


def _strip_html(text: str) -> str:
    """Supprime les balises HTML et décode les entités d'une chaîne RSS."""
    text = _re.sub(r'<[^>]+>', ' ', text)
    text = _html.unescape(text)
    return ' '.join(text.split())


# Balises éditoriales en tête de titre, à retirer avant déduplication : un même
# article publié par deux médias peut s'intituler "VIDÉO. X" chez l'un et "X"
# chez l'autre. On les neutralise pour que les variantes se regroupent.
_EDITORIAL_PREFIX_RE = _re.compile(
    r'^(?:'
    r'vid[ée]o|photos?|en\s+images?|en\s+direct|direct|live|replay|reportage|'
    r'interview|portrait|analyse|d[ée]cryptage|t[ée]moignage|exclusif|exclusivit[ée]|'
    r'info\s+\w+|carte|infographie|tribune|[ée]dito|chronique|podcast|enqu[êe]te|'
    r'r[ée]cit|fait\s+divers|insolite|bonne\s+nouvelle'
    r')\s*[:.\-–—]\s*',
    _re.IGNORECASE,
)


# Google Actualités accole « - <Source> » à chaque titre (« Centrafrique :
# l'ambassadeur de France visé - Le Figaro »). La déduplication par titre ne
# reconnaît alors PAS l'article que Le Figaro publie aussi en direct, et le
# même fait occupe deux des créneaux LLM du plafond. Le retrait est réservé aux
# flux d'agrégateurs : appliqué à tout le corpus, il fusionnerait à tort des
# titres distincts se terminant par un tiret.
_FLUX_AGREGATEURS = frozenset({
    "Google News France", "Google News Régions",
    "Google Actualités : à la une", "Google Actualités : France",
})
# Le séparateur d'attribution est un tiret ENTOURÉ d'espaces. Cette exigence
# distingue « … - Ouest-France » du trait d'union interne aux noms de titres —
# Ouest-France, Sud-Ouest, Nice-Matin, Paris-Normandie en portent tous un.
_SEPARATEUR_SOURCE_RE = _re.compile(r"\s+[-–—]\s+")


def _sans_suffixe_source(titre: str) -> str:
    """Retire le « - <Source> » final d'un titre d'agrégateur."""
    dernier = None
    for m in _SEPARATEUR_SOURCE_RE.finditer(titre):
        dernier = m
    if dernier is None:
        return titre
    tete = titre[:dernier.start()].strip()
    source = titre[dernier.end():].strip()
    # Un nom de média est court, et ce qui reste doit rester un titre : sans ces
    # deux bornes, « PSG - Marseille » perdrait la moitié de son sens.
    if 2 <= len(source) <= 40 and len(tete.split()) >= 4:
        return tete
    return titre


def _title_key(title: str) -> str:
    """Clé de normalisation pour déduplication par titre.

    Retire accents, balises éditoriales de tête ("VIDÉO.", "EN IMAGES :") et
    ponctuation, afin que le même sujet repris par plusieurs médias produise
    la même clé et soit dédupliqué.
    """
    t = title.lower().strip()
    # Retire une éventuelle balise éditoriale en tête (potentiellement répétée)
    prev = None
    while prev != t:
        prev = t
        t = _EDITORIAL_PREFIX_RE.sub('', t, count=1).strip()
    # Supprime les accents (é → e) pour fusionner "décès" / "deces"
    t = unicodedata.normalize('NFKD', t)
    t = ''.join(c for c in t if not unicodedata.combining(c))
    # Ne garde que les caractères alphanumériques
    return _re.sub(r'[^a-z0-9]', '', t)[:100]



async def _fetch_feed(
    client: httpx.AsyncClient,
    feed_cfg: dict[str, Any],
    feed_cache: dict[str, dict[str, str]] | None = None,
    logger: Any = None,
) -> tuple[list[dict[str, Any]], bool]:
    """Récupère un flux RSS.

    Renvoie ``(items, not_modified)`` où ``not_modified`` indique un 304
    (flux inchangé) — dans ce cas ``items`` est vide. ``feed_cache`` conserve
    les validateurs conditionnels (ETag / Last-Modified) par URL de flux.
    """
    feed_name: str = feed_cfg["name"]
    feed_url: str = feed_cfg["url"]
    region: str | None = feed_cfg.get("region")

    # Construit les en-têtes conditionnels à partir du cache (si disponible).
    # Toute anomalie du cache est ignorée → GET inconditionnel (robustesse).
    req_headers: dict[str, str] = {}
    if feed_cache is not None:
        try:
            cached = feed_cache.get(feed_url)
            if isinstance(cached, dict):
                etag = cached.get("etag")
                last_modified = cached.get("last_modified")
                if etag:
                    req_headers["If-None-Match"] = etag
                if last_modified:
                    req_headers["If-Modified-Since"] = last_modified
        except Exception:
            req_headers = {}

    async with _FETCH_SEMAPHORE, _host_semaphore(feed_url):
        await _respect_host_interval(feed_url)
        try:
            resp = await client.get(feed_url, timeout=15.0, headers=req_headers or None)
            if resp.status_code == 304:
                # Flux inchangé : on conserve les validateurs et on ne parse rien.
                if logger is not None:
                    logger.debug("presse_rss: %s inchangé (304)", feed_url)
                return [], True
            resp.raise_for_status()
            content = resp.content
        except Exception as exc:
            raise RuntimeError(f"{feed_name}: fetch failed: {exc}") from exc

    # 200 OK : met à jour le cache avec les validateurs renvoyés (ou les efface
    # s'ils sont absents, pour ne pas réémettre des validateurs périmés).
    if feed_cache is not None:
        try:
            new_etag = resp.headers.get("ETag")
            new_last_modified = resp.headers.get("Last-Modified")
            if new_etag or new_last_modified:
                validators: dict[str, str] = {}
                if new_etag:
                    validators["etag"] = new_etag
                if new_last_modified:
                    validators["last_modified"] = new_last_modified
                feed_cache[feed_url] = validators
            else:
                feed_cache.pop(feed_url, None)
        except Exception:
            pass

    loop = asyncio.get_running_loop()
    parsed = await loop.run_in_executor(None, feedparser.parse, content)

    cutoff = datetime.now(timezone.utc) - _MAX_ARTICLE_AGE
    results: list[dict[str, Any]] = []
    for entry in parsed.entries:
        try:
            title: str = getattr(entry, "title", "").strip()
            if not title:
                continue
            agregateur = feed_name in _FLUX_AGREGATEURS
            if agregateur:
                title = _sans_suffixe_source(title)
            link: str = getattr(entry, "link", "") or ""
            if not link:
                continue

            # Try full content first (richer), fall back to summary/description
            summary = ""
            content_list = getattr(entry, "content", None)
            if isinstance(content_list, list) and content_list:
                summary = _strip_html(content_list[0].get("value", ""))[:800]
            if not summary:
                for attr in ("summary", "description"):
                    val = getattr(entry, attr, None)
                    if isinstance(val, list) and val:
                        val = val[0].get("value", "")
                    if val and isinstance(val, str):
                        summary = _strip_html(val)[:500]
                        break

            # La « description » d'un agrégateur n'est pas un chapô : c'est une
            # liste HTML d'articles APPARENTÉS. Dépouillée de ses balises, elle
            # donne « Titre1 Source1 Titre2 Source2… ». Deux dégâts constatés le
            # 11/08/2026 : le nom de la source finissait recopié dans le résumé
            # (« …à la recherche des disparus franceinfo »), et surtout le
            # modèle recevait les titres d'AUTRES articles comme contexte du
            # premier. Le titre, lui, est propre une fois son suffixe retiré :
            # on s'en contente.
            if agregateur:
                summary = ""

            date_pub = entry_datetime(entry)
            if date_pub < cutoff:
                continue

            results.append(
                {
                    "source": "presse_rss",
                    "source_url": link,
                    "titre": title,
                    "auteur": feed_name,
                    "date_publication": date_pub.isoformat(),
                    "date_evenement": None,
                    "categorie": "actualite",
                    "gravite": 0,
                    "lieu_nom": region,
                    "lieu_code_insee": None,
                    "lieu_niveau": "region" if region else "national",
                    "description": summary,
                }
            )
        except Exception:
            continue

    # Ne garde que les plus récents de ce flux (les chaînes ISO-8601 en UTC se
    # trient lexicographiquement dans l'ordre chronologique).
    results.sort(key=lambda r: r["date_publication"], reverse=True)
    return results[:_MAX_PER_FEED], False


class FeedCircuitBreaker:
    """Met de côté les flux RSS morts au lieu de les re-tenter à chaque run.

    Après ``threshold`` échecs consécutifs, le flux est ignoré pendant
    ``skip_runs`` cycles d'ingestion, puis re-testé une fois (demi-ouvert) :
    succès → circuit refermé (compteur remis à zéro) ; échec → nouvelle mise à
    l'écart de ``skip_runs`` cycles. État en mémoire uniquement (même modèle
    que le cache ETag du connecteur) : un redémarrage re-teste tous les flux,
    ce qui est auto-réparant et sans migration de schéma.
    """

    def __init__(self, threshold: int, skip_runs: int) -> None:
        self._threshold = max(1, threshold)
        self._skip_runs = max(1, skip_runs)
        self._run_index = 0
        self._failures: dict[str, int] = {}      # URL → échecs consécutifs
        self._skip_until: dict[str, int] = {}    # URL → run_index de re-test

    def begin_run(self) -> None:
        self._run_index += 1

    def should_skip(self, url: str) -> bool:
        return self._skip_until.get(url, 0) > self._run_index

    def record_success(self, url: str) -> None:
        self._failures.pop(url, None)
        self._skip_until.pop(url, None)

    def record_failure(self, url: str) -> bool:
        """Enregistre un échec. Retourne True si le circuit vient de s'ouvrir
        (ou de se ré-ouvrir après un re-test raté)."""
        count = self._failures.get(url, 0) + 1
        self._failures[url] = count
        if count >= self._threshold:
            self._skip_until[url] = self._run_index + self._skip_runs + 1
            return True
        return False

    @property
    def open_count(self) -> int:
        """Nombre de flux actuellement mis de côté."""
        return sum(1 for until in self._skip_until.values() if until > self._run_index)

    def snapshot(self) -> dict[str, dict[str, Any]]:
        """État courant par URL en échec : compteur et mise à l'écart."""
        return {
            url: {"failures": n, "sidelined": self.should_skip(url)}
            for url, n in self._failures.items()
        }


class PresseRSSConnector(BaseConnector):
    def __init__(self) -> None:
        super().__init__()
        # Cache des validateurs HTTP conditionnels par URL de flux (ETag /
        # Last-Modified). Persiste entre les runs car ce connecteur est un
        # singleton instancié une seule fois dans le pipeline → permet aux
        # flux inchangés de répondre 304 (pas de corps) et d'économiser de la
        # bande passante / réduire le risque de 429.
        self._feed_cache: dict[str, dict[str, str]] = {}
        # Circuit-breaker : les flux en échec chronique sont mis de côté
        # quelques runs puis re-testés, au lieu d'être re-tentés (timeout,
        # DNS…) à chaque ingestion.
        self._breaker = FeedCircuitBreaker(
            threshold=settings.FEED_FAILURE_THRESHOLD,
            skip_runs=settings.FEED_SKIP_RUNS,
        )
        # Dernière erreur par URL de flux (pour le rapport GET /api/health/feeds) :
        # transforme le nettoyage des flux morts en routine de lecture rapide.
        self._feed_errors: dict[str, str] = {}
        # Bilan de la dernière sélection (exposé par /api/metrics) : combien
        # d'articles neufs le plafond a laissés de côté. C'est le chiffre qui
        # manquait pour décider de remonter MAX_PRESSE_ARTICLES ou non.
        self.last_selection: dict[str, Any] | None = None

    async def _known_urls(self, urls: list[str]) -> set[str]:
        """URLs déjà présentes en base, parmi ``urls``.

        Un article déjà ingéré qui reprend une place du plafond est un double
        gaspillage : il repasse par le téléchargement et par le modèle, puis
        l'insertion l'écarte (ON CONFLICT DO NOTHING) — et il a pris la place
        d'un article neuf. Échec de la base → ensemble vide : on retombe sur
        le comportement d'avant, sans bloquer la collecte.
        """
        if not urls:
            return set()
        try:
            from sqlalchemy import select

            from app.database import AsyncSessionLocal
            from app.models import Event

            known: set[str] = set()
            async with AsyncSessionLocal() as session:
                # Par tranches : un IN de plusieurs milliers de paramètres
                # approcherait la limite de 32 767 du protocole PostgreSQL.
                for start in range(0, len(urls), 5000):
                    chunk = urls[start : start + 5000]
                    rows = await session.execute(
                        select(Event.source_url).where(Event.source_url.in_(chunk))
                    )
                    known.update(r[0] for r in rows)
            return known
        except Exception as exc:
            self._logger.warning("presse_rss: URLs connues illisibles (%s) — aucun filtrage", exc)
            return set()

    def feed_health(self) -> dict[str, Any]:
        """Rapport des flux en échec : nom, URL, échecs consécutifs, dernière
        erreur, mis de côté ou non. Les flux sains ne sont pas listés."""
        by_url = {cfg["url"]: cfg["name"] for cfg in RSS_FEEDS}
        failing = [
            {
                "name": by_url.get(url, "?"),
                "url": url,
                "consecutive_failures": state["failures"],
                "sidelined": state["sidelined"],
                "last_error": self._feed_errors.get(url),
            }
            for url, state in self._breaker.snapshot().items()
        ]
        failing.sort(key=lambda f: (-f["consecutive_failures"], f["name"]))
        return {
            "total_feeds": len(RSS_FEEDS),
            "failing_count": len(failing),
            "sidelined_count": self._breaker.open_count,
            "failing": failing,
        }

    @property
    def name(self) -> str:
        return "presse_rss"

    async def fetch(self) -> list[dict[str, Any]]:
        # Circuit-breaker : les flux en échec chronique sont sautés ce run-ci.
        # `active` conserve l'index d'origine dans RSS_FEEDS : il sert
        # d'identité de flux pour la sélection diversifiée (round-robin).
        self._breaker.begin_run()
        active: list[tuple[int, dict[str, Any]]] = [
            (i, cfg) for i, cfg in enumerate(RSS_FEEDS)
            if not self._breaker.should_skip(cfg["url"])
        ]
        n_skipped = len(RSS_FEEDS) - len(active)

        async with httpx.AsyncClient(headers=BROWSER_HEADERS, follow_redirects=True) as client:
            tasks = [
                _fetch_feed(client, cfg, self._feed_cache, self._logger)
                for _, cfg in active
            ]
            feed_results = await asyncio.gather(*tasks, return_exceptions=True)

        raw: list[dict[str, Any]] = []
        n_not_modified = 0
        n_fetched = 0
        for (i, cfg), res in zip(active, feed_results):
            if isinstance(res, Exception):
                self._logger.warning("Feed %s failed: %s", cfg["name"], res)
                self._feed_errors[cfg["url"]] = str(res)[:300]
                if self._breaker.record_failure(cfg["url"]):
                    self._logger.warning(
                        "presse_rss: flux %s mis de côté pour %d runs (%d échecs consécutifs)",
                        cfg["name"], settings.FEED_SKIP_RUNS, settings.FEED_FAILURE_THRESHOLD,
                    )
            else:
                self._breaker.record_success(cfg["url"])
                self._feed_errors.pop(cfg["url"], None)
                items, not_modified = res
                if not_modified:
                    n_not_modified += 1
                else:
                    n_fetched += 1
                for it in items:
                    it["_feed"] = i  # identité du flux, pour la sélection diversifiée
                raw.extend(items)

        # Contenus marchands : écartés AVANT la déduplication et le plafond,
        # pour ne pas consommer une place du budget LLM (ni figurer sur la
        # carte). Relevé en production : « Ce ventilateur Philips est 40 €
        # moins cher » classé en économie, sans lieu, aux côtés des incendies.
        n_marchands = 0
        if settings.FILTER_COMMERCIAL_CONTENT:
            from app.pipeline.commercial import is_commercial
            gardes: list[dict[str, Any]] = []
            for item in raw:
                if is_commercial(item.get("titre", ""), item.get("description", "")):
                    n_marchands += 1
                    self._logger.debug("presse_rss: article marchand écarté — %s",
                                       item.get("titre", "")[:90])
                else:
                    gardes.append(item)
            raw = gardes

        # Déduplication par titre normalisé : préférer les articles avec une région
        seen: dict[str, dict[str, Any]] = {}
        for item in raw:
            key = _title_key(item.get("titre", ""))
            if not key:
                continue
            if key not in seen:
                seen[key] = item
            elif item.get("lieu_nom") and not seen[key].get("lieu_nom"):
                # Remplace la version nationale par la version régionale
                seen[key] = item

        # Plafond global : on ne traite que les N articles les plus récents
        # (chaque article coûte un appel LLM ~12 s sur CPU). Sans ce plafond, un
        # run de ~1000 articles sature le CPU plus d'une heure avant tout commit.
        # Sélection diversifiée (round-robin par flux) au lieu des N plus récents :
        # exploite la diversité régionale des ~870 sources au lieu de laisser les
        # gros publicateurs monopoliser le plafond.
        items = list(seen.values())
        # Les articles déjà en base sont écartés AVANT le plafond : chaque
        # place doit revenir à un article neuf (cf. _known_urls).
        known = await self._known_urls(
            [it["source_url"] for it in items if it.get("source_url")]
        )
        nouveaux = [it for it in items if it.get("source_url") not in known]
        capped = _select_diverse(
            nouveaux, settings.MAX_PRESSE_ARTICLES, settings.PRESSE_PART_NATIONALE
        )
        regionaux_retenus = sum(1 for it in capped if it.get("lieu_nom"))
        for it in capped:
            it.pop("_feed", None)
        self.last_selection = {
            "at": datetime.now(timezone.utc).isoformat(),
            "after_dedup": len(items),
            "already_known": len(items) - len(nouveaux),
            "new": len(nouveaux),
            "selected": len(capped),
            # Articles neufs que le plafond n'a pas pu traiter — perdus : au
            # run suivant, des articles plus frais passent devant eux.
            "dropped_new": len(nouveaux) - len(capped),
            "cap": settings.MAX_PRESSE_ARTICLES,
            # Origine des articles retenus : flux régionaux / nationaux (sans
            # région), et la part maximale accordée aux seconds.
            "selected_regional": regionaux_retenus,
            "selected_national": len(capped) - regionaux_retenus,
            "national_share_max": settings.PRESSE_PART_NATIONALE,
        }
        self._logger.info(
            "presse_rss: %d flux récupérés, %d inchangés (304), %d sautés (circuit ouvert) | "
            "marchands : %s | %d raw → %d after title dedup → %d déjà en base → "
            "%d neufs → %d after cap (max=%d, round-robin par flux, %d neufs laissés)",
            n_fetched, n_not_modified, n_skipped,
            # « 0 écartés » et « filtre désactivé » donnaient la même trace :
            # impossible de savoir si le filtre n'avait rien trouvé ou n'avait
            # pas tourné. Le log doit distinguer les deux.
            (f"{n_marchands} écartés" if settings.FILTER_COMMERCIAL_CONTENT
             else "filtre désactivé"),
            len(raw), len(items), len(items) - len(nouveaux), len(nouveaux),
            len(capped), settings.MAX_PRESSE_ARTICLES, len(nouveaux) - len(capped),
        )
        return capped
