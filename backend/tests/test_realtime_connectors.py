"""Connecteurs temps réel : un échec amont n'est pas un retour au calme.

SNCF, Bison Futé et OpenSky sont en ``replace_on_ingest`` : leurs événements
sont remplacés à chaque passage, et une liste vide obtenue SANS erreur les
efface (« plus rien en cours »). Les trois renvoyaient ``[]`` sur un 429, un
5xx ou une coupure réseau — l'ingesteur, qui ne conserve les événements que si
``last_error`` est renseigné, vidait alors la carte. Ils lèvent désormais
``SourceUnavailable``, que ``run()`` convertit en ``last_error``.
"""
import httpx
import pytest

from app.connectors import bison_fute, opensky, sncf


class _FakeResponse:
    def __init__(self, status_code: int, payload=None, content: bytes = b"", text: str = ""):
        self.status_code = status_code
        self._payload = payload
        self.content = content
        self.text = text

    def json(self):
        return self._payload


def _fake_client(handler):
    """Remplace httpx.AsyncClient : chaque GET est confié à ``handler(url)``."""

    class _Client:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def get(self, url, **kwargs):
            return handler(url)

    return _Client


def _raise_network(url):
    raise httpx.ConnectError("connexion refusée")


# ── OpenSky ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("handler", [
    lambda url: _FakeResponse(429),
    lambda url: _FakeResponse(503),
    _raise_network,
])
async def test_opensky_echec_amont_signale(monkeypatch, handler):
    monkeypatch.setattr(opensky.httpx, "AsyncClient", _fake_client(handler))
    c = opensky.OpenSkyConnector()
    assert await c.run() == []
    assert c.last_error, "un échec amont doit renseigner last_error"


async def test_opensky_ciel_calme_n_est_pas_une_erreur(monkeypatch):
    """Réponse valide sans aucun squawk d'urgence : vrai retour au calme."""
    monkeypatch.setattr(opensky.httpx, "AsyncClient",
                        _fake_client(lambda url: _FakeResponse(200, {"states": []})))
    c = opensky.OpenSkyConnector()
    assert await c.run() == []
    assert c.last_error is None


# ── SNCF ────────────────────────────────────────────────────────────────────

# Flux SIRI Situation Exchange valide, sans aucune situation : un vrai retour au calme.
_SIRI_VIDE = (b'<Siri xmlns="http://www.siri.org.uk/siri"><ServiceDelivery>'
              b'<SituationExchangeDelivery version="2.0"/></ServiceDelivery></Siri>')


async def test_sncf_flux_en_erreur_signale(monkeypatch):
    monkeypatch.setattr(sncf.httpx, "AsyncClient", _fake_client(lambda url: _FakeResponse(404)))
    c = sncf.SNCFConnector()
    assert await c.run() == []
    assert c.last_error and "SNCF" in c.last_error


async def test_sncf_flux_valide_sans_perturbation_n_est_pas_une_erreur(monkeypatch):
    monkeypatch.setattr(sncf.httpx, "AsyncClient",
                        _fake_client(lambda url: _FakeResponse(200, content=_SIRI_VIDE)))
    c = sncf.SNCFConnector()
    assert await c.run() == []
    assert c.last_error is None


async def test_sncf_reponse_illisible_signale(monkeypatch):
    """Une page d'erreur en 200 n'est pas un retour au calme."""
    monkeypatch.setattr(sncf.httpx, "AsyncClient",
                        _fake_client(lambda url: _FakeResponse(200, content=b"<html>maintenance</html>")))
    c = sncf.SNCFConnector()
    assert await c.run() == []
    assert c.last_error and "SNCF" in c.last_error


# ── Bison Futé ──────────────────────────────────────────────────────────────

async def test_bison_fute_source_injoignable_signale(monkeypatch):
    monkeypatch.setattr(bison_fute.httpx, "AsyncClient", _fake_client(_raise_network))
    c = bison_fute.BisonFuteConnector()
    assert await c.run() == []
    assert c.last_error


async def test_bison_fute_flux_en_erreur_signale(monkeypatch):
    monkeypatch.setattr(bison_fute.httpx, "AsyncClient", _fake_client(lambda url: _FakeResponse(404)))
    c = bison_fute.BisonFuteConnector()
    assert await c.run() == []
    assert c.last_error and "Bison Futé" in c.last_error


# ── Ingesteur : l'erreur protège les événements en cours ────────────────────

async def test_un_echec_amont_ne_vide_pas_la_carte(monkeypatch):
    """Bout de chaîne : connecteur en 429 → aucun remplacement, statut en échec."""
    from app.pipeline import ingestor

    monkeypatch.setattr(opensky.httpx, "AsyncClient", _fake_client(lambda url: _FakeResponse(429)))

    remplacements: list[str] = []
    statuts: list[str | None] = []

    async def _replace(source, rows):
        remplacements.append(source)
        return []

    async def _status(name, last_run, last_error, count):
        statuts.append(last_error)

    monkeypatch.setattr(ingestor, "_replace_source_events", _replace)
    monkeypatch.setattr(ingestor, "_upsert_connector_status", _status)

    name, saved, error, ids = await ingestor.ingest_connector(opensky.OpenSkyConnector())
    assert remplacements == [], "les urgences en cours ont été effacées sur un 429"
    assert error and "429" in error
    assert statuts and statuts[-1] == error


def test_passage_horaire_couvre_les_etats_instantanes():
    from app.pipeline import ingestor

    for name in ("sncf", "bison_fute", "opensky"):
        assert name in ingestor.ALERT_CONNECTOR_NAMES
    # incendies passe par le LLM (skip_extraction=False) : la cadence horaire
    # ferait suivre le coût.
    assert "incendies" not in ingestor.ALERT_CONNECTOR_NAMES
