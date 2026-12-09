"""Qualité des données des sources temps réel.

- SNCF : un jeu qui n'est pas un jeu de perturbations (statistiques mensuelles,
  incidents historiques) ne doit plus produire de « Perturbation SNCF
  inconnue » ; les dates gardent leur fuseau.
- source_url est la clé d'unicité des événements : une URL vide ou partagée
  fondait plusieurs événements en un seul.
- Dates RSS : toujours ramenées en UTC.
- Ingesteur : un lot entièrement rejeté par NOTRE traitement n'est pas un
  retour au calme.
"""
from datetime import timedelta, timezone
from types import SimpleNamespace

import pytest

from app.connectors import bison_fute, sncf
from app.connectors.rss_dates import entry_datetime
from tests.test_realtime_connectors import _FakeResponse, _fake_client


# ── SNCF ────────────────────────────────────────────────────────────────────

_STATS_MENSUELLES = {"results": [
    {"date": "2026-10", "service": "National", "gare_depart": "PARIS LYON",
     "gare_arrivee": "MARSEILLE ST CHARLES", "nb_train_prevu": 412},
    {"date": "2026-10", "service": "National", "gare_depart": "PARIS MONTPARNASSE",
     "gare_arrivee": "BORDEAUX ST JEAN", "nb_train_prevu": 388},
]}

_PERTURBATIONS = {"results": [
    {"disruption_id": "d-1", "severity": "major", "cause": "Panne de signalisation",
     "updated": "2026-12-09T10:00:00+01:00", "stop_area_name": "Lyon Part-Dieu"},
    {"links": [{"href": "https://www.sncf.com/fr/itineraire-reservation/info-trafic/d-2"}],
     "cause": "Travaux", "updated": "2026-12-09T08:30:00Z"},
]}


async def test_sncf_jeu_sans_identifiant_passe_au_suivant(monkeypatch):
    """Le premier jeu répond 200 mais n'a pas le schéma des perturbations :
    on prend le suivant, au lieu de publier des « Perturbation SNCF inconnue »."""
    def handler(url):
        return _FakeResponse(200, _STATS_MENSUELLES if url == sncf._ENDPOINTS[0] else _PERTURBATIONS)

    monkeypatch.setattr(sncf.httpx, "AsyncClient", _fake_client(handler))
    c = sncf.SNCFConnector()
    items = await c.run()
    assert c.last_error is None
    assert [it["titre"] for it in items] == ["Panne de signalisation", "Travaux"]
    assert all(it["source_url"] for it in items)
    assert len({it["source_url"] for it in items}) == 2


async def test_sncf_aucun_jeu_exploitable_signale(monkeypatch):
    """Aucun jeu n'a le bon schéma : erreur (les perturbations en cours sont
    conservées), pas une liste de faux événements."""
    monkeypatch.setattr(sncf.httpx, "AsyncClient",
                        _fake_client(lambda url: _FakeResponse(200, _STATS_MENSUELLES)))
    c = sncf.SNCFConnector()
    assert await c.run() == []
    assert c.last_error and "SNCF" in c.last_error


def test_sncf_ecarte_les_seuls_enregistrements_sans_identifiant():
    records = _PERTURBATIONS["results"] + _STATS_MENSUELLES["results"] + ["pas un dict"]
    items = sncf.SNCFConnector()._parse_records(records)
    assert [it["source_url"] for it in items] == [
        "https://ressources.data.sncf.com/disruption/d-1",
        "https://www.sncf.com/fr/itineraire-reservation/info-trafic/d-2",
    ]


def test_sncf_dates_ramenees_en_utc():
    # L'ancienne version tronquait à 19 caractères : 10:00+01:00 devenait 10:00 UTC.
    assert sncf._parse_iso("2026-12-09T10:00:00+01:00") == "2026-12-09T09:00:00+00:00"
    assert sncf._parse_iso("2026-12-09T08:30:00Z") == "2026-12-09T08:30:00+00:00"
    assert sncf._parse_iso("2026-12-09T08:30:00.123+00:00") == "2026-12-09T08:30:00.123000+00:00"
    assert sncf._parse_iso("2026-12-09T08:30:00") == "2026-12-09T08:30:00+00:00"
    assert sncf._parse_iso("pas une date") is None
    assert sncf._parse_iso(None) is None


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


def test_bison_fute_date_rss_en_utc():
    parsed = SimpleNamespace(entries=[SimpleNamespace(
        title="A7 : bouchon à Vienne", link="https://www.bison-fute.gouv.fr/x",
        published="Wed, 09 Dec 2026 10:00:00 +0100",
    )])
    (item,) = bison_fute._items_from_parsed(parsed)
    assert item["date_publication"] == "2026-12-09T09:00:00+00:00"


# ── Bison Futé : une URL par item ───────────────────────────────────────────

def test_bison_fute_repli_html_garde_chaque_condition():
    """Toutes les conditions du repli HTML portaient l'URL de la page
    d'accueil : le dédoublonnage par source_url n'en gardait qu'une."""
    html = "".join(
        f'<td class="couleur-orange">{t}</td>'
        for t in ("Rhône-Alpes : orange au départ", "Île-de-France : vert", "PACA : rouge au retour")
    )
    items = bison_fute._items_from_html(html)
    assert len(items) == 3
    assert len({it["source_url"] for it in items}) == 3
    assert all(it["source_url"].startswith(bison_fute._HOMEPAGE) for it in items)
    # Stable d'un passage à l'autre.
    assert [it["source_url"] for it in bison_fute._items_from_html(html)] == [
        it["source_url"] for it in items
    ]


def test_bison_fute_entree_rss_sans_lien():
    parsed = SimpleNamespace(entries=[
        SimpleNamespace(title="A7 : bouchon à Vienne"),
        SimpleNamespace(title="A6 : accident à Auxerre"),
    ])
    urls = [it["source_url"] for it in bison_fute._items_from_parsed(parsed)]
    assert all(urls) and len(set(urls)) == 2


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
