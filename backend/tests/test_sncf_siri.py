"""Connecteur SNCF : flux SIRI Lite « Situation Exchange » (open data).

Le connecteur interrogeait des jeux Opendatasoft qui ont tous disparu (404, 30
échecs par jour du 09 au 16/12/2026). Il lit maintenant le flux SIRI SX du Point
d'Accès National.

Deux familles de tests :
- ``tests/fixtures/siri_sx_extrait.xml`` : 19 situations RÉELLES du flux du
  16/12/2026 (seuls les blocs « Consequences », très lourds et non lus, et les
  langues autres que FR/EN en sont retirés). Le flux mêle des perturbations de
  ligne, utiles, et une majorité de messages propres à un train ou à une gare.
- un petit constructeur de XML pour les cas limites.
"""
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

from app.connectors import sncf
from app.connectors.base import SourceUnavailable
from tests.test_realtime_connectors import _FakeResponse, _fake_client, _raise_network

EXTRAIT = Path(__file__).parent / "fixtures" / "siri_sx_extrait.xml"
# Instant du relevé : les situations « en cours » le sont par rapport à lui.
MAINTENANT = datetime(2026, 12, 16, 13, 30, tzinfo=timezone.utc)


def _extrait() -> list[dict]:
    return sncf.parse_situations(EXTRAIT.read_bytes(), MAINTENANT)


def _situation(numero: str, *, resume: str = "", detail: str = "", description: str = "",
               debut: str = "2026-12-16T08:00:00+01:00", fin: str | None = "2026-12-17T08:00:00+01:00",
               avancement: str = "published") -> str:
    def champ(nom: str, texte: str) -> str:
        return f'<{nom} xml:lang="FR">{escape(texte)}</{nom}>' if texte else ""

    periode_fin = f"<EndTime>{fin}</EndTime>" if fin else ""
    return (f"<PtSituationElement><CreationTime>2026-12-16T07:00:00Z</CreationTime>"
            f"<SituationNumber>{numero}</SituationNumber><Progress>{avancement}</Progress>"
            f"<ValidityPeriod><StartTime>{debut}</StartTime>{periode_fin}</ValidityPeriod>"
            f"{champ('Summary', resume)}{champ('Detail', detail)}{champ('Description', description)}"
            f"</PtSituationElement>")


def _siri(*situations: str) -> bytes:
    return ('<?xml version="1.0" encoding="UTF-8"?><Siri xmlns="http://www.siri.org.uk/siri" version="2.0">'
            '<ServiceDelivery><SituationExchangeDelivery version="2.0"><Situations>'
            + "".join(situations) + "</Situations></SituationExchangeDelivery></ServiceDelivery></Siri>").encode()


def _perturbation(i: int, **kw) -> str:
    return _situation(f"SIT:{i}", resume=f"Trafic interrompu entre Ville{i} et Gare{i}", **kw)


# ── L'extrait réel ──────────────────────────────────────────────────────────

def test_extrait_reel_ne_garde_que_les_perturbations_de_ligne():
    titres = {e["titre"] for e in _extrait()}
    assert titres == {
        "Panne d'un passage à niveau",
        "Obstacle sur la voie à Salon",
        "Trafic perturbé (panne de signalisation à BORDEAUX SAINT-JEAN)",
        "Reprise progressive du trafic (un train a heurté un animal à PARIS-MONTPARNASSE)",
        "Un incident sur le réseau de notre fournisseur électrique perturbe actuellement la circulation des trains.",
        "Mouvement social local à partir du vendredi 18 décembre 2026",
        "Trafic interrompu entre Toulouse Matabiau et Brive-la-Gaillarde",
        "Remise en circulation des Ter :L55 Pau-Bedous 17H36;L55 Bedous-Pau 19H16 et L55 Pau-Oloron 20H30",
        "Travaux SNCF RESEAU sur la ligne Marseille Aix-en-Provence du lundi au vendredi du 04 janvier au 05 février 2027",
    }


def test_les_messages_propres_a_un_train_ou_a_une_gare_sont_ecartes():
    """Dix des dix-neuf situations de l'extrait sont du bruit : un train retardé,
    des voitures hors quai, un distributeur en panne… Sans numéro de train
    exploitable, ils noieraient le fil."""
    texte = " ".join(e["titre"] + " " + (e["resume_ia"] or "") for e in _extrait())
    for bruit in ("AFFLUENCE", "Hors Quai", "Votre train est retardé", "Positionnement rame",
                  "Lille Flandres", "LORIENT", "865810", "Train supprimé"):
        assert bruit not in texte, f"message de train ou de gare publié : {bruit}"


def test_un_meme_incident_publie_deux_fois_donne_un_seul_evenement():
    """« Obstacle sur la voie à Salon » est publié deux fois (avec et sans point final)."""
    assert sum(1 for e in _extrait() if e["titre"].startswith("Obstacle sur la voie à Salon")) == 1


def test_un_titre_vague_est_complete_par_la_cause():
    titres = [e["titre"] for e in _extrait()]
    assert "Trafic perturbé (panne de signalisation à BORDEAUX SAINT-JEAN)" in titres
    assert "Trafic perturbé" not in titres and "Reprise progressive du trafic" not in titres


def test_un_remplissage_est_remplace_par_la_premiere_phrase_du_detail():
    (evt,) = [e for e in _extrait() if "fournisseur électrique" in e["titre"]]
    assert "Plus d'information" not in evt["titre"]
    assert evt["resume_ia"] and "Plus d'information" not in evt["resume_ia"]


def test_la_description_complete_un_detail_vide():
    (evt,) = [e for e in _extrait() if e["titre"] == "Panne d'un passage à niveau"]
    assert "est perturbée" in evt["resume_ia"]


def test_des_travaux_annonces_ne_sont_pas_une_perturbation_en_cours():
    """Le flux publie les travaux des semaines avant leur début, avec une validité déjà ouverte."""
    (evt,) = [e for e in _extrait() if e["titre"].startswith("Travaux SNCF RESEAU")]
    assert evt["gravite"] == 0


def test_la_gravite_ne_depasse_jamais_1():
    """Le niveau 2 déclenche les notifications push (pipeline/push.py) : un trafic
    ralenti ne doit pas réveiller les abonnés."""
    gravites = {e["gravite"] for e in _extrait()}
    assert gravites == {0, 1}


def test_gravite_decroissante_puis_plus_recent_d_abord():
    evts = _extrait()
    cles = [(e["gravite"], e["date_publication"]) for e in evts]
    assert cles == sorted(cles, key=lambda c: (c[0], datetime.fromisoformat(c[1])), reverse=True)


def test_les_champs_attendus_par_l_ingesteur():
    for e in _extrait():
        assert e["source"] == "sncf" and e["auteur"] == "SNCF" and e["categorie"] == "transport"
        assert e["skip_extraction"] is True
        assert e["lieu_niveau"] == "national" and e["lieu_nom"] is None and e["lieu_code_insee"] is None
        assert "lieu_lat" not in e, "le flux n'a aucune coordonnée : pas de position inventée"
        assert e["titre"] and len(e["titre"]) <= 131
        assert e["resume_ia"] is None or 0 < len(e["resume_ia"]) <= 401
        # Dates en UTC, relisibles par l'ingesteur
        dt = datetime.fromisoformat(e["date_publication"])
        assert dt.utcoffset().total_seconds() == 0 and dt <= MAINTENANT


def test_aucun_balisage_html_ne_ressort():
    for e in _extrait():
        for texte in (e["titre"], e["resume_ia"] or ""):
            assert "<" not in texte and "&lt;" not in texte and "&amp;" not in texte, texte


def test_source_url_est_unique_stable_et_non_vide():
    """source_url est la clé d'unicité des événements : vide ou partagé, il fondrait
    plusieurs perturbations en une seule."""
    premier = [e["source_url"] for e in _extrait()]
    assert all(premier) and len(set(premier)) == len(premier)
    assert all(u.startswith(sncf._PAGE_SOURCE + "#") for u in premier)
    assert [e["source_url"] for e in _extrait()] == premier, "l'URL doit être la même d'un passage à l'autre"


def test_les_dates_viennent_de_la_validite_du_flux_en_utc():
    (evt,) = [e for e in _extrait() if e["titre"].startswith("Mouvement social local")]
    # Début de validité 2026-12-16T11:00:00+01:00 dans le flux = 10:00 UTC (pas 11:00).
    assert evt["date_publication"] == "2026-12-16T10:00:00+00:00"


# ── Cas limites (flux construit) ────────────────────────────────────────────

def test_une_situation_a_venir_ou_echue_est_ignoree():
    flux = _siri(
        _perturbation(1, debut="2026-12-16T08:00:00+01:00", fin="2026-12-17T08:00:00+01:00"),
        _perturbation(2, debut="2026-12-17T08:00:00+01:00", fin="2026-12-18T08:00:00+01:00"),  # demain
        _perturbation(3, debut="2026-12-10T08:00:00+01:00", fin="2026-12-15T08:00:00+01:00"),  # hier
    )
    assert [e["titre"] for e in sncf.parse_situations(flux, MAINTENANT)] == ["Trafic interrompu entre Ville1 et Gare1"]


def test_une_situation_sans_date_de_fin_reste_en_cours():
    flux = _siri(_perturbation(1, fin=None))
    assert len(sncf.parse_situations(flux, MAINTENANT)) == 1


@pytest.mark.parametrize("avancement", ["closed", "closing", "draft", "pendingApproval"])
def test_une_situation_cloturee_ou_en_brouillon_est_ignoree(avancement):
    assert sncf.parse_situations(_siri(_perturbation(1, avancement=avancement)), MAINTENANT) == []


def test_une_situation_sans_numero_est_ignoree():
    sans_numero = _perturbation(1).replace("<SituationNumber>SIT:1</SituationNumber>", "")
    assert sncf.parse_situations(_siri(sans_numero), MAINTENANT) == []


def test_aucune_perturbation_n_est_pas_une_erreur():
    """Flux valide, rien que des messages de train : un vrai retour au calme."""
    flux = _siri(_situation("SIT:1", resume="AFFLUENCE", detail="Beaucoup de voyageurs sur ce train."),
                 _situation("SIT:2", resume="Votre train est retardé."))
    assert sncf.parse_situations(flux, MAINTENANT) == []
    assert sncf.parse_situations(_siri(), MAINTENANT) == []


def test_le_plafond_est_de_100_evenements():
    evts = sncf.parse_situations(_siri(*[_perturbation(i) for i in range(150)]), MAINTENANT)
    assert len(evts) == 100


def test_le_plafond_garde_les_plus_graves_puis_les_plus_recents():
    flux = _siri(
        *[_situation(f"INFO:{i}", resume=f"Reprise du trafic à Gare{i}") for i in range(100)],  # gravité 0
        _perturbation(999, debut="2026-12-01T08:00:00+01:00", fin="2026-12-31T08:00:00+01:00"),  # gravité 1, ancienne
    )
    evts = sncf.parse_situations(flux, MAINTENANT)
    assert len(evts) == 100
    assert evts[0]["titre"] == "Trafic interrompu entre Ville999 et Gare999", "la gravité prime sur la date"


def test_un_balisage_html_est_retire_meme_doublement_encode():
    flux = _siri(_situation(
        "SIT:1",
        resume="Trafic interrompu entre A et B",
        detail="<p>Le trafic est interrompu.</p><script>alert(1)</script> &lt;b&gt;Retards&lt;/b&gt; &amp; suppressions",
    ))
    (evt,) = sncf.parse_situations(flux, MAINTENANT)
    assert "<" not in evt["resume_ia"] and "alert(1)" in evt["resume_ia"]  # le texte reste, jamais la balise
    assert "Retards & suppressions" in evt["resume_ia"]


def test_les_pictogrammes_sont_retires_des_titres():
    flux = _siri(_situation("SIT:1", resume="⚠️ Trafic interrompu entre A et B 🚧"))
    (evt,) = sncf.parse_situations(flux, MAINTENANT)
    assert evt["titre"] == "Trafic interrompu entre A et B"


def test_la_langue_est_lue_en_majuscules_ou_minuscules():
    xml = _siri(_situation("SIT:1", resume="Trafic interrompu entre A et B"))
    assert b'xml:lang="FR"' in xml, "le constructeur doit émettre la langue en majuscules, comme le vrai flux"
    assert len(sncf.parse_situations(xml, MAINTENANT)) == 1
    assert len(sncf.parse_situations(xml.replace(b'xml:lang="FR"', b'xml:lang="fr"'), MAINTENANT)) == 1


def test_seuls_les_textes_francais_sont_lus():
    xml = _siri(
        '<PtSituationElement><SituationNumber>SIT:1</SituationNumber><Progress>published</Progress>'
        '<ValidityPeriod><StartTime>2026-12-16T08:00:00+01:00</StartTime></ValidityPeriod>'
        '<Summary xml:lang="DE">Verkehr unterbrochen</Summary>'
        '<Summary xml:lang="FR">Trafic interrompu entre A et B</Summary>'
        '<Summary xml:lang="EN">Traffic interrupted</Summary></PtSituationElement>'
    )
    (evt,) = sncf.parse_situations(xml, MAINTENANT)
    assert evt["titre"] == "Trafic interrompu entre A et B"


def test_une_situation_illisible_n_empeche_pas_les_autres(monkeypatch, caplog):
    reel = sncf._evenement
    appels = []

    def _evenement_piege(situation, maintenant):
        appels.append(1)
        if len(appels) == 1:
            raise ValueError("situation corrompue")
        return reel(situation, maintenant)

    monkeypatch.setattr(sncf, "_evenement", _evenement_piege)
    evts = sncf.parse_situations(_siri(_perturbation(1), _perturbation(2), _perturbation(3)), MAINTENANT)
    assert len(evts) == 2
    assert "situation corrompue" in caplog.text


# ── Flux inexploitable : une panne, pas un retour au calme ──────────────────

@pytest.mark.parametrize("contenu,motif", [
    (b"", "illisible"),
    (b"<html><body>502 Bad Gateway</body>", "illisible"),
    ("<?xml version='1.0'?><erreur>quota dépassé</erreur>".encode(), "SIRI"),
    (b"<Siri xmlns='http://www.siri.org.uk/siri'><ServiceDelivery/></Siri>", "SIRI"),
])
def test_un_document_qui_n_est_pas_un_flux_siri_leve(contenu, motif):
    with pytest.raises(SourceUnavailable, match=motif):
        sncf.parse_situations(contenu, MAINTENANT)


def test_un_flux_sans_aucun_texte_francais_a_change_de_schema():
    """Cinquante messages sans un mot de français : le champ a été renommé. Renvoyer
    « aucune perturbation » effacerait les perturbations en cours."""
    anglais = ('<PtSituationElement><SituationNumber>SIT:{i}</SituationNumber><Progress>published</Progress>'
               '<Summary xml:lang="EN">Traffic interrupted between A and B</Summary></PtSituationElement>')
    flux = _siri(*[anglais.format(i=i) for i in range(sncf._SEUIL_SCHEMA)])
    with pytest.raises(SourceUnavailable, match="schéma"):
        sncf.parse_situations(flux, MAINTENANT)


def test_un_petit_flux_sans_francais_n_est_pas_un_changement_de_schema():
    anglais = ('<PtSituationElement><SituationNumber>SIT:1</SituationNumber><Progress>published</Progress>'
               '<Summary xml:lang="EN">Traffic interrupted</Summary></PtSituationElement>')
    assert sncf.parse_situations(_siri(anglais), MAINTENANT) == []


def test_un_flux_piege_est_refuse():
    piege = (b'<?xml version="1.0"?><!DOCTYPE d [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;">]>'
             b'<Siri xmlns="http://www.siri.org.uk/siri"><ServiceDelivery><SituationExchangeDelivery>&b;'
             b'</SituationExchangeDelivery></ServiceDelivery></Siri>')
    with pytest.raises(SourceUnavailable, match="DOCTYPE"):
        sncf.parse_situations(piege, MAINTENANT)


# ── Le connecteur, de bout en bout (réseau simulé) ──────────────────────────

async def test_le_connecteur_lit_le_flux_siri_du_pan(monkeypatch):
    demandees = []

    def handler(url):
        demandees.append(url)
        return _FakeResponse(200, content=EXTRAIT.read_bytes())

    monkeypatch.setattr(sncf.httpx, "AsyncClient", _fake_client(handler))
    connecteur = sncf.SNCFConnector()
    evts = await connecteur.run()
    assert demandees == [sncf._URL]
    assert sncf._URL.startswith("https://proxy.transport.data.gouv.fr/resource/")
    assert connecteur.last_error is None and len(evts) > 0
    assert connecteur.replace_on_ingest is True and connecteur.name == "sncf"


@pytest.mark.parametrize("handler", [
    lambda url: _FakeResponse(404),
    lambda url: _FakeResponse(429),
    lambda url: _FakeResponse(503),
    _raise_network,
    lambda url: _FakeResponse(200, content=b"<html>maintenance</html>"),
    lambda url: _FakeResponse(200, content=b""),
])
async def test_une_panne_de_la_source_est_signalee_et_ne_vide_pas_la_carte(monkeypatch, handler):
    monkeypatch.setattr(sncf.httpx, "AsyncClient", _fake_client(handler))
    connecteur = sncf.SNCFConnector()
    assert await connecteur.run() == []
    assert connecteur.last_error and "SNCF" in connecteur.last_error


async def test_un_flux_valide_sans_perturbation_est_un_vrai_calme(monkeypatch):
    monkeypatch.setattr(sncf.httpx, "AsyncClient", _fake_client(lambda url: _FakeResponse(200, content=_siri())))
    connecteur = sncf.SNCFConnector()
    assert await connecteur.run() == []
    assert connecteur.last_error is None, "un flux valide et vide efface les perturbations : c'est le retour au calme"


# ── Contrat avec l'ingesteur ────────────────────────────────────────────────

async def test_les_evenements_traversent_l_ingesteur(monkeypatch):
    """Le contrat entre le connecteur et pipeline.ingestor : tous les éléments de l'extrait
    deviennent des événements prêts pour la base, sans position inventée."""
    from app.pipeline import ingestor

    async def _geocode_national(nom):
        assert not nom, "le flux SNCF n'a aucun lieu : rien à géocoder"
        return {"lat": None, "lon": None, "code_insee": None, "niveau": "national", "confiance_geo": 0.0}

    monkeypatch.setattr(ingestor, "geocode", _geocode_national)
    for item in _extrait():
        evt = await ingestor._process_item(dict(item))
        assert evt is not None, f"rejeté par l'ingesteur : {item['titre']}"
        assert evt["lieu_niveau"] == "national" and evt["geom"] is None and evt["lieu_code_insee"] is None
        assert evt["gravite"] in (0, 1) and evt["categorie"] == "transport"
        assert evt["source_url"] == item["source_url"] and evt["resume_ia"] == item["resume_ia"]
        assert evt["date_publication"].tzinfo is not None
