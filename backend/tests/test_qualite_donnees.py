"""Qualité des données des sources temps réel.

- Dates RSS : toujours ramenées en UTC (le décalage est converti, pas tronqué).
- Ingesteur : un lot entièrement rejeté par NOTRE traitement n'est pas un
  retour au calme.

Les garanties qui portaient sur SNCF et Bison Futé (source_url non vide et unique,
« jeu qui n'est pas un jeu de perturbations », dates en UTC) vivent désormais dans
test_sncf_siri.py et test_bison_fute_datex.py : ces connecteurs ne lisent plus
Opendatasoft ni RSS, et les anciens tests décrivaient ces anciens flux.
"""
from datetime import timedelta, timezone
from types import SimpleNamespace

import pytest

from app.connectors.rss_dates import entry_datetime


# ── Dates RSS ───────────────────────────────────────────────────────────────

def test_date_rss_brute_convertie_en_utc():
    """Repli sur la chaîne brute (feedparser n'a rien pu analyser) : le
    décalage d'origine était conservé, la chaîne ISO ne se triait plus."""
    dt = entry_datetime(SimpleNamespace(published="Wed, 09 Dec 2026 10:00:00 +0100"))
    assert dt.utcoffset() == timedelta(0)
    assert dt.isoformat() == "2026-12-09T09:00:00+00:00"


def test_date_rss_analysee_par_feedparser():
    entry = SimpleNamespace(published_parsed=(2026, 12, 9, 9, 0, 0, 2, 343, 0))
    assert entry_datetime(entry).isoformat() == "2026-12-09T09:00:00+00:00"


def test_date_rss_absente_vaut_maintenant():
    dt = entry_datetime(SimpleNamespace(published="n'importe quoi"))
    assert dt.tzinfo == timezone.utc


# ── Ingesteur ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("url", ["", "   ", None])
async def test_item_sans_url_ecarte_avant_le_llm(monkeypatch, url):
    from app.pipeline import ingestor

    extraits: list[dict] = []

    async def _extract(item):
        extraits.append(item)
        return item

    monkeypatch.setattr(ingestor, "maybe_extract", _extract)
    item = {"source": "incendies", "source_url": url, "titre": "Feu de forêt"}
    assert await ingestor._process_item(item) is None
    assert extraits == [], "l'item sans URL est parti à l'extraction LLM"


async def test_lot_entierement_rejete_ne_vide_pas_la_carte(monkeypatch):
    """Des items collectés, aucun traité (géocodage en panne) : ce n'est pas un
    retour au calme, les alertes en cours restent et le statut le signale."""
    from app.connectors.base import BaseConnector
    from app.pipeline import ingestor

    class _Source(BaseConnector):
        @property
        def name(self):
            return "sncf"

        @property
        def replace_on_ingest(self):
            return True

        async def fetch(self):
            return [{"source": "sncf", "source_url": f"https://x/{i}", "titre": "Panne",
                     "lieu_nom": "Lyon", "skip_extraction": True} for i in range(3)]

    async def _identite(item):
        return item

    async def _geocode_en_panne(nom):
        raise RuntimeError("géocodeur injoignable")

    remplacements: list[tuple[str, list]] = []
    statuts: list[str | None] = []

    async def _replace(source, rows):
        remplacements.append((source, rows))
        return []

    async def _status(name, last_run, last_error, count):
        statuts.append(last_error)

    monkeypatch.setattr(ingestor, "maybe_extract", _identite)
    monkeypatch.setattr(ingestor, "geocode", _geocode_en_panne)
    monkeypatch.setattr(ingestor, "_replace_source_events", _replace)
    monkeypatch.setattr(ingestor, "_upsert_connector_status", _status)

    name, saved, error, ids = await ingestor.ingest_connector(_Source())
    assert remplacements == [], "les perturbations en cours ont été effacées"
    assert saved == 0 and error and "3" in error
    assert statuts == [error]
