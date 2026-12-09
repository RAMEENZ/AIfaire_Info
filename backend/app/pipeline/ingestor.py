import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.config import settings
from app.database import AsyncSessionLocal
from app.models import Event, ConnectorStatus
from app.connectors.meteo_france import MeteoFranceConnector
from app.connectors.vigicrues import VigicruesConnector
from app.connectors.renass import RenassConnector
from app.connectors.presse_rss import PresseRSSConnector
from app.connectors.sncf import SNCFConnector
from app.connectors.bison_fute import BisonFuteConnector
from app.connectors.incendies import IncendiesConnector
from app.connectors.cert_fr import CertFrConnector
from app.connectors.irsn import IRSNConnector
from app.connectors.air_quality import AirQualityConnector
from app.connectors.opensky import OpenSkyConnector
from app.connectors.bluesky import BlueSkyConnector
from app.connectors.wikipedia_fr import WikipediaFRConnector
from app.connectors.spf import SPFConnector
from app.pipeline.extractor import maybe_extract
from app.pipeline.geocoder import geocode
from app.pipeline.dedup import title_fingerprint

logger = logging.getLogger(__name__)

# Tâches de fond en cours. La boucle asyncio ne garde qu'une référence FAIBLE
# sur les tâches : sans référence forte, le ramasse-miettes peut interrompre une
# tâche en pleine exécution (documenté dans asyncio.create_task). Les
# notifications push et les alertes webhook étaient donc perdues au hasard.
_background_tasks: set[asyncio.Task] = set()


def _spawn(coro) -> None:
    """Lance une tâche de fond en gardant une référence jusqu'à son terme."""
    task = asyncio.create_task(coro)
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)


CONNECTORS = [
    MeteoFranceConnector(),
    VigicruesConnector(),
    RenassConnector(),
    # Enedis : retiré 07/2026 — le portail open data a migré (Opendatasoft →
    # Koumoul) et le dataset temps réel des coupures a disparu ; ne restent que
    # des statistiques annuelles, inexploitables pour la carte.
    PresseRSSConnector(),
    SNCFConnector(),
    BisonFuteConnector(),
    IncendiesConnector(),
    CertFrConnector(),
    IRSNConnector(),
    AirQualityConnector(),
    OpenSkyConnector(),
    BlueSkyConnector(),
    WikipediaFRConnector(),
    SPFConnector(),
]


_GEO_COORD_MIN_CONFIDENCE = 0.55  # seuil en-dessous duquel on refuse de placer sur la carte


def _build_event(item: dict[str, Any], geo: dict[str, Any]) -> dict[str, Any]:
    # Utiliser "is not None" et non "or" : une coordonnée légitime de 0.0
    # (méridien de Greenwich, qui traverse la France) ne doit pas être écartée.
    # Les deux coordonnées sont solidaires : on les prend du connecteur si et
    # seulement si le connecteur a fourni une latitude (les deux vont ensemble).
    connector_has_coords = item.get("lieu_lat") is not None
    lat = item.get("lieu_lat") if connector_has_coords else geo.get("lat")
    lon = item.get("lieu_lon") if connector_has_coords else geo.get("lon")

    _item_conf = item.get("lieu_confiance_geo")
    confiance_geo = _item_conf if _item_conf is not None else geo.get("confiance_geo", 0.0)

    # Si les coordonnées viennent du geocoding (pas du connecteur) et que la
    # confiance est trop faible, on ne les retient pas — évite les faux positifs
    # sur la carte.
    if not connector_has_coords and confiance_geo < _GEO_COORD_MIN_CONFIDENCE:
        lat = None
        lon = None

    geom = None
    if lat is not None and lon is not None:
        geom = f"SRID=4326;POINT({lon} {lat})"

    niveau = geo.get("niveau") or item.get("lieu_niveau", "national")
    code_insee = item.get("lieu_code_insee") or geo.get("code_insee")

    if lat is None:
        niveau = "national"
        confiance_geo = 0.0

    date_pub_raw = item.get("date_publication")
    if isinstance(date_pub_raw, str):
        try:
            date_pub = datetime.fromisoformat(date_pub_raw.replace("Z", "+00:00"))
        except ValueError:
            date_pub = datetime.now(timezone.utc)
    elif isinstance(date_pub_raw, datetime):
        date_pub = date_pub_raw
    else:
        date_pub = datetime.now(timezone.utc)

    if date_pub.tzinfo is None:
        date_pub = date_pub.replace(tzinfo=timezone.utc)

    # Garde-fou anti-date-future : une date de publication aberrante (parsing RSS
    # erroné, ex. +1 mois) squatte le haut du fil en permanence et pollue la
    # fenêtre 24h du brief. On tolère une marge pour les sources qui datent à
    # court terme dans le futur (vigilances météo <48h, coupures planifiées),
    # mais au-delà de 7 jours on ramène à maintenant.
    _now = datetime.now(timezone.utc)
    if date_pub > _now + timedelta(days=7):
        logger.warning(
            "date_publication future aberrante (%s) ramenée à maintenant — source_url=%s",
            date_pub.isoformat(), item.get("source_url", "?"),
        )
        date_pub = _now

    date_evt_raw = item.get("date_evenement")
    date_evt = None
    if date_evt_raw:
        if isinstance(date_evt_raw, str):
            try:
                date_evt = datetime.fromisoformat(date_evt_raw.replace("Z", "+00:00"))
            except ValueError:
                pass
        elif isinstance(date_evt_raw, datetime):
            date_evt = date_evt_raw
        if date_evt and date_evt.tzinfo is None:
            date_evt = date_evt.replace(tzinfo=timezone.utc)

    return {
        "source": item["source"],
        "source_url": item["source_url"],
        "titre": item.get("titre", "")[:2000],
        "auteur": item.get("auteur"),
        "date_publication": date_pub,
        "date_evenement": date_evt,
        "categorie": item.get("categorie", "actualite"),
        "gravite": int(item.get("gravite", 0)),
        "lieu_nom": item.get("lieu_nom"),
        "lieu_code_insee": str(code_insee) if code_insee else None,
        "lieu_lat": lat,
        "lieu_lon": lon,
        "lieu_niveau": niveau,
        "lieu_confiance_geo": float(confiance_geo),
        "geom": geom,
        "resume_ia": item.get("resume_ia"),
        "tags": item.get("tags", []),
        # Empreinte de titre déterministe : les reprises d'une même dépêche
        # (mêmes mots significatifs) partagent un cluster_id et seront regroupées
        # à l'affichage. None si le titre est trop court pour clusteriser.
        "cluster_id": title_fingerprint(item.get("titre")),
        "score_confiance": float(item.get("score_confiance", 1.0)),
    }


async def _process_item(item: dict[str, Any]) -> dict[str, Any] | None:
    # Sans source_url, un événement n'a pas d'identité. La colonne est UNIQUE :
    # le premier « "" » inséré occupait la place, et tous les suivants, toutes
    # sources confondues, disparaissaient sans bruit (ON CONFLICT DO NOTHING).
    # Écarté avant l'extraction, donc sans dépense LLM.
    if not str(item.get("source_url") or "").strip():
        logger.warning(
            "Item sans source_url écarté (source=%s, titre=%r)",
            item.get("source", "?"), str(item.get("titre", ""))[:80],
        )
        return None
    try:
        item = await maybe_extract(item)

        if item.get("skip_geocoding"):
            geo: dict[str, Any] = {
                "lat": item.get("lieu_lat"),
                "lon": item.get("lieu_lon"),
                "code_insee": item.get("lieu_code_insee"),
                "niveau": item.get("lieu_niveau", "commune"),
                "confiance_geo": item.get("lieu_confiance_geo", 1.0),
            }
        else:
            lieu_nom = item.get("lieu_nom")
            geo = await geocode(lieu_nom)

        return _build_event(item, geo)
    except Exception as exc:
        logger.error("Failed to process item '%s': %s", item.get("source_url", "?"), exc, exc_info=True)
        return None


async def _send_webhook_alert(name: str, failures: int, error: str | None) -> None:
    """Envoie une notification au WEBHOOK_URL configuré. Fire-and-forget."""
    url = settings.WEBHOOK_URL
    if not url:
        return
    text = (
        f"⚠️ Connecteur **{name}** en erreur chronique "
        f"({failures} échecs consécutifs)\nErreur : {error or 'inconnue'}"
    )
    payload: dict = {
        "webhook_event": "connector_chronic_failure",
        "connector": name,
        "consecutive_failures": failures,
        "last_error": error or "",
    }
    if "discord.com" in url or "discordapp.com" in url:
        payload["content"] = text
    elif "hooks.slack.com" in url:
        payload["text"] = text
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            await client.post(url, json=payload)
    except Exception as exc:
        logger.warning("Webhook notification failed for %s: %s", name, exc)


async def _send_recovery_alert(name: str, previous_failures: int) -> None:
    """Signale qu'un connecteur en panne chronique refonctionne.

    Sans cela, on était averti de la panne mais jamais de sa résolution : il
    fallait aller voir la StatusBar pour savoir si le problème durait encore.
    """
    url = settings.WEBHOOK_URL
    if not url:
        return
    text = (
        f"✅ Connecteur **{name}** rétabli "
        f"(après {previous_failures} échecs consécutifs)"
    )
    payload: dict = {
        "webhook_event": "connector_recovered",
        "connector": name,
        "previous_consecutive_failures": previous_failures,
    }
    if "discord.com" in url or "discordapp.com" in url:
        payload["content"] = text
    elif "hooks.slack.com" in url:
        payload["text"] = text
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            await client.post(url, json=payload)
    except Exception as exc:
        logger.warning("Webhook de rétablissement échoué pour %s: %s", name, exc)


async def _upsert_connector_status(
    name: str,
    last_run: datetime,
    last_error: str | None,
    count: int,
) -> None:
    now = datetime.now(timezone.utc)
    has_error = last_error is not None
    async with AsyncSessionLocal() as session:
        try:
            # Compteur d'échecs AVANT mise à jour : c'est lui qui dit si ce
            # succès constitue un rétablissement après panne chronique.
            previous_failures = (
                await session.execute(
                    select(ConnectorStatus.consecutive_failures).where(
                        ConnectorStatus.name == name
                    )
                )
            ).scalar_one_or_none() or 0

            stmt = pg_insert(ConnectorStatus).values(
                name=name,
                last_run=last_run,
                last_error=last_error,
                last_count=count,
                # Première insertion : 1 échec si erreur, sinon 0 et succès = maintenant.
                last_success=None if has_error else now,
                consecutive_failures=1 if has_error else 0,
                updated_at=now,
            ).on_conflict_do_update(
                index_elements=["name"],
                set_={
                    "last_run": last_run,
                    "last_error": last_error,
                    "last_count": count,
                    # has_error est connu à la construction de la requête : pas
                    # besoin de CASE SQL. En erreur, on incrémente le compteur
                    # (ConnectorStatus.consecutive_failures = valeur courante de la
                    # ligne en base lors d'un ON CONFLICT) et on conserve l'ancien
                    # last_success. En succès, compteur à 0 et last_success rafraîchi.
                    "consecutive_failures": (
                        ConnectorStatus.consecutive_failures + 1 if has_error else 0
                    ),
                    "last_success": ConnectorStatus.last_success if has_error else now,
                    "updated_at": now,
                },
            )
            await session.execute(stmt)
            await session.commit()

            # Webhook : si le connecteur franchit le seuil d'échecs chroniques, notifie.
            if has_error and settings.WEBHOOK_URL:
                row = await session.execute(
                    select(ConnectorStatus.consecutive_failures).where(
                        ConnectorStatus.name == name
                    )
                )
                failures = row.scalar_one_or_none() or 0
                # Au franchissement du seuil seulement. Avec `>=`, chaque run
                # suivant renvoyait l'alerte : 3 messages/jour pour une source
                # morte, et 24 depuis que le passage horaire couvre six
                # connecteurs. Le rétablissement fait l'objet de son propre
                # message (ci-dessous), la panne en cours reste visible dans la
                # StatusBar et /api/health.
                if failures == settings.WEBHOOK_THRESHOLD:
                    _spawn(_send_webhook_alert(name, failures, last_error))
            # Rétablissement : on ne savait jamais si une panne signalée était
            # résolue. Notifié une seule fois, au passage de « chronique » à
            # « rétabli » (le compteur d'échecs vient d'être remis à zéro).
            elif not has_error and settings.WEBHOOK_URL and previous_failures >= settings.WEBHOOK_THRESHOLD:
                _spawn(_send_recovery_alert(name, previous_failures))
        except Exception as exc:
            logger.error("Failed to update connector status for %s: %s", name, exc)
            await session.rollback()


async def _save_events(events: list[dict[str, Any]]) -> list[str]:
    if not events:
        return []

    # Déduplique par source_url à l'intérieur du lot (un même article peut
    # apparaître dans plusieurs flux) — sinon ON CONFLICT échoue sur le lot.
    deduped: dict[str, dict[str, Any]] = {}
    for e in events:
        deduped[e["source_url"]] = e

    now = datetime.now(timezone.utc)
    rows: list[dict[str, Any]] = []
    for evt_data in deduped.values():
        row = dict(evt_data)
        # Les inserts bulk (Core) ne déclenchent pas les defaults Python de l'ORM —
        # on fournit id et created_at explicitement.
        row.setdefault("id", str(uuid.uuid4()))
        row.setdefault("created_at", now)
        rows.append(row)

    async with AsyncSessionLocal() as session:
        try:
            stmt = (
                pg_insert(Event)
                .values(rows)
                .on_conflict_do_nothing(index_elements=["source_url"])
                # RETURNING : seuls les identifiants réellement insérés
                # remontent (les conflits ignorés n'en produisent pas). C'est
                # aussi ce qui permet de ne notifier que les vraies nouveautés.
                .returning(Event.id)
            )
            result = await session.execute(stmt)
            await session.commit()
            return [row[0] for row in result.all()]
        except Exception as exc:
            logger.error("Failed to save events batch: %s", exc, exc_info=True)
            await session.rollback()
            return []


# Plafond du nombre d'items traités simultanément. Le vrai back-pressure vient
# des sémaphores internes (geocoder=8, Mistral=MISTRAL_MAX_CONCURRENCY, Ollama=2,
# fetch=15) — la valeur Mistral est un réglage, elle n'a pas sa place en dur ici ; ce
# plafond se contente d'éviter une explosion du nombre de coroutines sur de gros
# lots, sans étrangler les items qui ne font ni géocodage ni extraction.
_PROCESS_SEMAPHORE = asyncio.Semaphore(32)


async def _process_item_limited(item: dict[str, Any]) -> dict[str, Any] | None:
    async with _PROCESS_SEMAPHORE:
        return await _process_item(item)


# Taille des lots traités-puis-sauvegardés. Sur une VM CPU, l'enrichissement LLM
# d'un article de presse prend plusieurs secondes : sans sauvegarde incrémentale,
# un run de 120 articles ne commitait qu'au bout de ~12 min, et toute coupure
# (rebuild, redémarrage) perdait l'intégralité du travail. En sauvegardant par
# lots, les événements apparaissent progressivement (~1 min pour le 1er lot) et
# la progression survit à un redémarrage.
_SAVE_BATCH_SIZE = 10


async def _replace_source_events(source: str, rows: list[dict[str, Any]]) -> list[str]:
    """Remplace d'un bloc tous les événements d'une source, en UNE transaction.

    La séquence précédente — supprimer, commiter, puis réinsérer par lots —
    laissait une fenêtre pendant laquelle la carte ne montrait plus aucune
    vigilance. Un arrêt au mauvais moment (redéploiement, autoheal) les perdait
    jusqu'au passage horaire suivant. Ici, tant que l'insertion n'est pas
    validée, l'ancienne liste reste servie.

    Réservé aux sources sans extraction LLM (météo, crues, séismes) : leur
    traitement est immédiat, il n'y a donc rien à gagner à commiter par lots.

    ``rows`` vide = retour au calme : la suppression seule. Un ``return []``
    en tête court-circuitait ce cas, et ``_delete_source_events``, censée le
    traiter, n'était plus appelée nulle part : une vigilance levée, un avion
    posé après un 7700, restaient affichés jusqu'à la purge par âge (36 h pour
    la météo et les crues, 72 h pour SNCF, Bison Futé et OpenSky).
    """
    now = datetime.now(timezone.utc)
    prepared: list[dict[str, Any]] = []
    seen: set[str] = set()
    for evt in rows:
        if evt["source_url"] in seen:
            continue
        seen.add(evt["source_url"])
        row = dict(evt)
        row.setdefault("id", str(uuid.uuid4()))
        row.setdefault("created_at", now)
        prepared.append(row)

    async with AsyncSessionLocal() as session:
        try:
            deleted = await session.execute(delete(Event).where(Event.source == source))
            inserted: list[str] = []
            if prepared:
                stmt = (
                    pg_insert(Event)
                    .values(prepared)
                    .on_conflict_do_nothing(index_elements=["source_url"])
                    .returning(Event.id)
                )
                result = await session.execute(stmt)
                inserted = [r[0] for r in result.all()]
            await session.commit()
            logger.info(
                "replace_on_ingest %s : %d supprimés, %d insérés (une transaction)",
                source, deleted.rowcount, len(inserted),
            )
            return inserted
        except Exception as exc:
            await session.rollback()
            logger.error("Remplacement des événements %s échoué : %s", source, exc, exc_info=True)
            return []


async def ingest_connector(connector: Any) -> tuple[str, int, str | None, list[str]]:
    # Garde-fou wall-clock sur la collecte : un connecteur qui répond au
    # compte-gouttes (au-delà des timeouts httpx par requête) ne doit pas figer
    # toute l'ingestion. connector.run() avale déjà ses propres exceptions ; ici
    # on borne sa durée totale. En cas de dépassement, on simule un échec de fetch
    # (last_error renseigné) pour que la logique en aval saute la suppression
    # destructive et incrémente le compteur d'échecs consécutifs.
    timeout = settings.CONNECTOR_FETCH_TIMEOUT_SECONDS
    try:
        raw_items = await asyncio.wait_for(connector.run(), timeout=timeout)
    except asyncio.TimeoutError:
        connector.last_run = datetime.now(timezone.utc)
        connector.last_error = f"timeout de collecte (> {timeout}s)"
        logger.error("Connector %s: fetch timed out after %ds", connector.name, timeout)
        raw_items = []

    # On ne supprime les anciens événements QUE si le fetch a réussi (last_error
    # est remis à None par run() en cas de succès). Sinon un échec transitoire
    # (5xx amont → liste vide) viderait la carte alors que les alertes en cours
    # sont toujours valides. Une liste vide après un fetch réussi = vrai
    # « retour au calme » → suppression légitime.
    if connector.replace_on_ingest:
        if connector.last_error is not None:
            logger.warning(
                "replace_on_ingest: remplacement ignoré pour %s — collecte en échec (%s), "
                "les événements existants sont conservés",
                connector.name, connector.last_error,
            )
            raw_items = []
        else:
            # Traitement complet PUIS remplacement atomique : la carte n'est
            # jamais vide entre les deux (cf. _replace_source_events).
            processed = await asyncio.gather(
                *(_process_item_limited(item) for item in raw_items),
                return_exceptions=True,
            )
            valid: list[dict[str, Any]] = []
            for r in processed:
                if isinstance(r, Exception):
                    logger.warning("Processing raised exception: %s", r)
                elif r is not None:
                    valid.append(r)
            if raw_items and not valid:
                # Des items collectés, aucun traité : la panne est dans NOTRE
                # chaîne (géocodage, item malformé…), pas un retour au calme.
                # Remplacer par rien effacerait des alertes toujours valides.
                connector.last_error = (
                    f"aucun des {len(raw_items)} items collectés n'a pu être traité"
                )
                logger.error(
                    "replace_on_ingest: remplacement ignoré pour %s — %s",
                    connector.name, connector.last_error,
                )
                inserted = []
            else:
                inserted = await _replace_source_events(connector.name, valid)
            await _upsert_connector_status(
                name=connector.name,
                last_run=connector.last_run or datetime.now(timezone.utc),
                last_error=connector.last_error,
                count=len(inserted),
            )
            logger.info(
                "Connector %s: %d raw → %d saved", connector.name, len(raw_items), len(inserted)
            )
            return connector.name, len(inserted), connector.last_error, inserted

    # Traitement et sauvegarde par lots : les événements sont commités au fur et
    # à mesure (pas seulement en fin de run), pour qu'ils apparaissent vite et
    # survivent à un redémarrage en cours d'ingestion.
    total_saved = 0
    run_inserted: list[str] = []
    if not raw_items:
        # Aucun item (ex. connecteur replace_on_ingest revenu au calme) : la
        # boucle ne tournerait pas, on met quand même le statut à jour.
        await _upsert_connector_status(
            name=connector.name,
            last_run=connector.last_run or datetime.now(timezone.utc),
            last_error=connector.last_error,
            count=0,
        )
    for batch_start in range(0, len(raw_items), _SAVE_BATCH_SIZE):
        batch = raw_items[batch_start : batch_start + _SAVE_BATCH_SIZE]
        processed = await asyncio.gather(
            *(_process_item_limited(item) for item in batch),
            return_exceptions=True,
        )

        valid_events: list[dict[str, Any]] = []
        for r in processed:
            if isinstance(r, Exception):
                logger.warning("Processing raised exception: %s", r)
            elif r is not None:
                valid_events.append(r)

        inserted_ids = await _save_events(valid_events)
        total_saved += len(inserted_ids)
        # Les identifiants sont accumulés puis notifiés UNE fois en fin de run.
        # Notifier par lot faisait sauter le plafond anti-avalanche : sur
        # 120 articles (12 lots), il autorisait 12 × 3 événements au lieu de 3.
        run_inserted.extend(inserted_ids)

        # Statut mis à jour à chaque lot : la table ConnectorStatus (lue par
        # /api/health) reflète la progression au lieu de rester vide jusqu'à la
        # fin du run.
        await _upsert_connector_status(
            name=connector.name,
            last_run=connector.last_run or datetime.now(timezone.utc),
            last_error=connector.last_error,
            count=total_saved,
        )

    logger.info("Connector %s: %d raw → %d saved", connector.name, len(raw_items), total_saved)
    return connector.name, total_saved, connector.last_error, run_inserted


# Verrou global : empêche plusieurs ingestions de tourner en parallèle.
# Protège à la fois le job planifié et l'endpoint manuel /ingest/run contre
# l'empilement (déclenchements rapides / cross-origin) qui saturerait la base,
# le pool de connexions et le budget API Mistral.
_INGEST_LOCK = asyncio.Lock()


def ingestion_in_progress() -> bool:
    return _INGEST_LOCK.locked()


# Sources d'alerte à passage horaire : connecteurs structurés (API publiques,
# aucun article ne transite par le LLM) dont la valeur est le temps réel —
# une vigilance orange de 14h ne doit pas attendre l'ingestion de 19h.
#
# SNCF, Bison Futé et OpenSky en font partie depuis le 09/12/2026 : ce sont
# des états instantanés (perturbation en cours, avion en urgence) remplacés à
# chaque passage, qui pouvaient avoir jusqu'à 12 h de retard la nuit. Aucun
# ne passe par le LLM (skip_extraction). Prérequis : qu'un échec amont lève
# SourceUnavailable au lieu de renvoyer [] — sinon chaque 429 aurait effacé
# leurs événements, et la cadence horaire aurait multiplié les occasions.
# OpenSky anonyme : ~27 appels/jour sur ce cadre, sous le plafond de crédits.
#
# Restent à 3 runs/jour : la presse et `incendies`, dont les articles passent
# par le LLM (le coût suivrait la cadence), et les sources documentaires
# (CERT-FR, ASNR, Atmo, SPF, Wikinews, BlueSky) qui ne décrivent pas un état.
ALERT_CONNECTOR_NAMES = ("meteo_france", "vigicrues", "renass", "sncf", "bison_fute", "opensky")


async def ingest_all() -> dict[str, Any]:
    return await _run_ingestion(CONNECTORS, label="full")


async def ingest_alerts() -> dict[str, Any]:
    """Passage léger : uniquement les sources d'alerte temps réel."""
    subset = [c for c in CONNECTORS if c.name in ALERT_CONNECTOR_NAMES]
    return await _run_ingestion(subset, label="alerts")


async def _run_ingestion(connectors: list[Any], label: str) -> dict[str, Any]:
    if _INGEST_LOCK.locked():
        logger.info("Ingestion already in progress — skipping this %s trigger", label)
        return {"status": "skipped", "reason": "already_running", "total_saved": 0}

    async with _INGEST_LOCK:
        return await _ingest_inner(connectors, label)


async def _ingest_inner(connectors: list[Any], label: str) -> dict[str, Any]:
    logger.info("Starting %s ingestion pipeline (%d connectors)", label, len(connectors))
    start = datetime.now(timezone.utc)

    tasks = [ingest_connector(c) for c in connectors]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    summary: dict[str, Any] = {
        "started_at": start.isoformat(),
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "connectors": {},
    }

    inserted_ids: list[str] = []
    for r in results:
        if isinstance(r, Exception):
            logger.error("Connector task raised: %s", r, exc_info=r)
        else:
            name, saved, error, ids = r
            summary["connectors"][name] = {"saved": saved, "error": error}
            inserted_ids.extend(ids)

    total = sum(v["saved"] for v in summary["connectors"].values())
    summary["total_saved"] = total

    # Notifications push : une seule fois, sur l'ensemble du run — c'est là que
    # le plafond anti-avalanche prend son sens.
    if inserted_ids:
        from app.pipeline.push import notify_new_events
        _spawn(notify_new_events(inserted_ids))

    # Le cache Redis de /events devenait obsolète pendant sa durée de vie
    # (120 s) : un rafraîchissement manuel juste après une ingestion ne montrait
    # rien de neuf. On le purge dès que des événements sont arrivés.
    if total:
        _spawn(_invalidate_events_cache())

    logger.info("Ingestion complete: %d events saved", total)
    return summary


async def _invalidate_events_cache() -> None:
    """Purge les réponses /events mises en cache. Silencieux si Redis est absent."""
    try:
        from app.api.routes.events import invalidate_events_cache
        removed = await invalidate_events_cache()
        if removed:
            logger.info("Cache Redis /events purgé : %d clés", removed)
    except Exception as exc:
        logger.warning("Purge du cache Redis impossible : %s", exc)
