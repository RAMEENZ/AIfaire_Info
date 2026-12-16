"""Connecteur Bison Futé : flux DATEX II du réseau routier national.

Le connecteur lisait des flux RSS de www.bison-fute.gouv.fr, tous en 404 au
16/12/2026 (30 échecs par jour). Il lit maintenant le flux DATEX II événementiel
publié sur tipi.bison-fute.gouv.fr (Licence Ouverte 2.0).

Deux familles de tests :
- ``tests/fixtures/datex_rrn_extrait.xml`` : 18 enregistrements RÉELS du flux du
  16/12/2026 (seuls les blocs Alert-C et les extensions, non lus, en sont retirés).
  Le flux est un outil d'exploitation des routiers : travaux, limitations de
  vitesse et consignes y dominent largement les événements qui comptent.
- un petit constructeur de XML pour les cas limites.
"""
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

from app.connectors import bison_fute
from app.connectors.base import SourceUnavailable
from tests.test_realtime_connectors import _FakeResponse, _fake_client, _raise_network

EXTRAIT = Path(__file__).parent / "fixtures" / "datex_rrn_extrait.xml"
# Instant du relevé : les enregistrements « en cours » le sont par rapport à lui.
MAINTENANT = datetime(2026, 12, 16, 13, 30, tzinfo=timezone.utc)


def _extrait() -> list[dict]:
    return bison_fute.parse_evenements(EXTRAIT.read_bytes(), MAINTENANT)


def _enreg(type_: str, ident: str, *, debut: str = "2026-12-16T09:00:00.000+01:00", fin: str | None = None,
           statut: str = "definedByValidityTimeSpec", proba: str = "certain", route: str = "N0020",
           villes: tuple[str, ...] = ("Tarascon-sur-Ariège",), points: tuple = ((42.844486, 1.601671),),
           description: str = "", precisions: tuple[str, ...] = (), extra: str = "") -> str:
    def commentaire(genre: str, texte: str) -> str:
        return ('<ns2:generalPublicComment><ns2:comment><ns2:values>'
                f'<ns2:value lang="fr">{escape(texte)}</ns2:value></ns2:values></ns2:comment>'
                f'<ns2:commentType>{genre}</ns2:commentType></ns2:generalPublicComment>')

    noms = "".join(
        '<ns2:name><ns2:descriptor><ns2:values>'
        f'<ns2:value lang="fr">{escape(v)}</ns2:value></ns2:values></ns2:descriptor>'
        '<ns2:tpegOtherPointDescriptorType>townName</ns2:tpegOtherPointDescriptorType></ns2:name>'
        for v in villes
    )
    coordonnees = "".join(
        f"<ns2:pointCoordinates><ns2:latitude>{lat}</ns2:latitude><ns2:longitude>{lon}</ns2:longitude></ns2:pointCoordinates>"
        for lat, lon in points
    )
    fin_xml = f"<ns2:overallEndTime>{fin}</ns2:overallEndTime>" if fin else ""
    return (
        f'<ns2:situationRecord xsi:type="ns2:{type_}" id="{ident}" version="1">'
        "<ns2:situationRecordCreationTime>2026-12-16T08:55:00.000+01:00</ns2:situationRecordCreationTime>"
        f"<ns2:probabilityOfOccurrence>{proba}</ns2:probabilityOfOccurrence>"
        f"<ns2:validity><ns2:validityStatus>{statut}</ns2:validityStatus><ns2:validityTimeSpecification>"
        f"<ns2:overallStartTime>{debut}</ns2:overallStartTime>{fin_xml}</ns2:validityTimeSpecification></ns2:validity>"
        + (commentaire("description", description) if description else "")
        + "".join(commentaire("locationDescriptor", p) for p in precisions)
        + '<ns2:groupOfLocations xsi:type="ns2:Point"><ns2:tpegPointLocation xsi:type="ns2:TpegSimplePoint">'
        f'<ns2:point xsi:type="ns2:TpegNonJunctionPoint">{coordonnees}{noms}</ns2:point></ns2:tpegPointLocation>'
        f"<ns2:pointAlongLinearElement><ns2:linearElement><ns2:roadNumber>{route}</ns2:roadNumber></ns2:linearElement>"
        "</ns2:pointAlongLinearElement></ns2:groupOfLocations>"
        f"{extra}</ns2:situationRecord>"
    )


def _publication(*enregistrements: str) -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<soap:Envelope xmlns:soap="http://www.w3.org/2003/05/soap-envelope" xmlns:ns2="http://datex2.eu/schema/2/2_0" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><soap:Body><ns2:d2LogicalModel>'
        '<ns2:payloadPublication xsi:type="ns2:SituationPublication" lang="fr">'
        + "".join(f'<ns2:situation id="S{i}" version="1">{e}</ns2:situation>' for i, e in enumerate(enregistrements))
        + "</ns2:payloadPublication></ns2:d2LogicalModel></soap:Body></soap:Envelope>"
    ).encode()


def _accident(ident: str = "A1", **kw) -> str:
    return _enreg("Accident", ident, extra="<ns2:accidentType>accident</ns2:accidentType>", **kw)


def _fermeture(ident: str, type_gestion: str = "roadClosed", **kw) -> str:
    return _enreg("RoadOrCarriagewayOrLaneManagement", ident,
                  extra=f"<ns2:roadOrCarriagewayOrLaneManagementType>{type_gestion}</ns2:roadOrCarriagewayOrLaneManagementType>", **kw)


def _evenements(*enregistrements: str) -> list[dict]:
    return bison_fute.parse_evenements(_publication(*enregistrements), MAINTENANT)


# ── L'extrait réel ──────────────────────────────────────────────────────────

def test_extrait_reel_ne_garde_que_les_evenements_qui_comptent():
    assert {e["titre"] for e in _extrait()} == {
        "Obstacle sur l’A86 à Nanterre",
        "Bretelle fermée sur l’A4 à Charenton-le-Pont",
        "Route fermée sur l’A72 à La Fouillouse",
        "Accident sur la D1006 à Sollières-Sardières",
        "Accident sur l’A20 à Méreau",
        "Route fermée sur l’A13 entre Le Chesnay et Paris - 16ème arrondissement",
        "Route fermée à Paris - 16ème arrondissement",
        "Chute de pierres sur la N20 à Mérens-les-Vals",
        "Véhicule immobilisé sur l’A16 à Craywick",
        "Animal sur l’A50 à Marseille",
        "Fermeture hivernale sur la D1006 à Lanslebourg-Mont-Cenis",
    }


def test_les_travaux_les_limitations_et_les_deviations_sont_ecartes():
    """18 enregistrements dans l'extrait, 11 événements : un obstacle hors voie, un
    véhicule en panne qui ne gêne pas, des travaux, une limitation de vitesse, une
    déviation de bretelle et deux doublons n'en sont pas."""
    texte = " ".join(e["titre"] for e in _extrait())
    for ecarte in ("Baraqueville", "Chaleix", "Travaux", "Limitation", "Déviation"):
        assert ecarte not in texte
    assert len(_extrait()) == 11


def test_une_meme_fermeture_publiee_sous_deux_types_donne_un_seul_evenement():
    brut = EXTRAIT.read_text(encoding="utf-8")
    titres = [e["titre"] for e in _extrait()]
    # La bretelle de l'A4 : fermeture (gestion de voie) ET chaussée barrée (travaux).
    assert brut.count("Charenton-le-Pont") >= 2 and sum("Charenton" in t for t in titres) == 1
    # Le col du Mont-Cenis : « conditions météo » ET « fermé pour l'hiver » (gestion de voie).
    assert brut.count("Mont-Cenis") >= 2 and sum("Lanslebourg" in t for t in titres) == 1


def test_la_gravite_ne_depasse_jamais_1():
    """Le niveau 2 déclenche les notifications push (pipeline/push.py) : un accident ou
    une route barrée ne doit pas réveiller les abonnés."""
    assert {e["gravite"] for e in _extrait()} == {0, 1}


def test_gravite_decroissante_puis_plus_recent_d_abord():
    cles = [(e["gravite"], datetime.fromisoformat(e["date_publication"])) for e in _extrait()]
    assert cles == sorted(cles, reverse=True)


def test_le_code_insee_est_deduit_des_coordonnees():
    """Sans code INSEE, l'événement n'apparaît dans aucune vue départementale
    (filtre sur lieu_code_insee, voir departements.py)."""
    par_titre = {e["titre"]: e for e in _extrait()}
    assert par_titre["Obstacle sur l’A86 à Nanterre"]["lieu_code_insee"] == "92050"
    assert par_titre["Accident sur la D1006 à Sollières-Sardières"]["lieu_code_insee"] == "73023"
    assert par_titre["Accident sur l’A20 à Méreau"]["lieu_code_insee"] == "18148"
    assert par_titre["Animal sur l’A50 à Marseille"]["lieu_code_insee"] == "13055"
    for e in _extrait():
        assert e["lieu_code_insee"] and len(e["lieu_code_insee"]) == 5, e["titre"]


def test_paris_n_est_pas_confondu_avec_boulogne_billancourt():
    """La base n'a qu'UN centre pour Paris : un point du 16e est plus près de Boulogne.
    Le nom donné par la source (« Paris - 16ème arrondissement ») doit l'emporter."""
    par_titre = {e["titre"]: e for e in _extrait()}
    assert par_titre["Route fermée à Paris - 16ème arrondissement"]["lieu_code_insee"] == "75056"


def test_une_commune_fusionnee_garde_son_departement():
    """« Le Chesnay » s'appelle « Le Chesnay-Rocquencourt » depuis 2023."""
    (evt,) = [e for e in _extrait() if "Le Chesnay" in e["titre"]]
    assert evt["lieu_code_insee"] == "78158"


def test_chaque_evenement_porte_les_coordonnees_de_la_source():
    for e in _extrait():
        assert -90 < e["lieu_lat"] < 90 and -180 < e["lieu_lon"] < 180
        assert e["skip_geocoding"] is True, "les coordonnées sont celles de la source : inutile de géocoder le nom"
        assert e["lieu_niveau"] == "commune" and e["lieu_confiance_geo"] >= 0.9
        assert 41 < e["lieu_lat"] < 51.5 and -5.5 < e["lieu_lon"] < 10, "tous les points de l'extrait sont en métropole"


def test_les_champs_attendus_par_l_ingesteur():
    for e in _extrait():
        assert e["source"] == "bison_fute" and e["auteur"] == "Bison Futé" and e["categorie"] == "transport"
        assert e["skip_extraction"] is True and e["titre"] and len(e["titre"]) <= 100
        assert e["resume_ia"] is None or 0 < len(e["resume_ia"]) <= 401
        dt = datetime.fromisoformat(e["date_publication"])
        assert dt.utcoffset().total_seconds() == 0 and dt <= MAINTENANT


def test_le_remplissage_du_flux_n_atteint_pas_les_resumes():
    for e in _extrait():
        resume = e["resume_ia"] or ""
        assert "La mesure est obligatoire" not in resume and "Sur 0 m" not in resume and "DIR " not in resume, resume


def test_le_resume_reprend_la_description_publique_de_la_source():
    (evt,) = [e for e in _extrait() if "Sollières" in e["titre"]]
    assert evt["resume_ia"].startswith("Accident impliquant un véhicule léger sur le toit")


def test_source_url_est_unique_stable_et_non_vide():
    premier = [e["source_url"] for e in _extrait()]
    assert all(premier) and len(set(premier)) == len(premier)
    assert all(u.startswith(bison_fute._HOMEPAGE + "#") for u in premier)
    assert [e["source_url"] for e in _extrait()] == premier


def test_source_url_derive_de_l_identifiant_de_l_enregistrement():
    (evt,) = [e for e in _extrait() if "Sollières" in e["titre"]]
    attendu = hashlib.sha1(b"261216-001051-1").hexdigest()[:16]
    assert evt["source_url"] == f"{bison_fute._HOMEPAGE}#{attendu}"


# ── Tri par type et champs structurés ───────────────────────────────────────

def test_route_et_article():
    titres = [e["titre"] for e in _evenements(
        _accident("A1", route="A0020", villes=("Méreau",), points=((47.2, 2.03),)),
        _accident("A2", route="N0070", villes=("Saint-Vallier",), points=((46.6457, 4.3569),)),
        _accident("A3", route="D0912", villes=("Bron",), points=((45.727, 4.915),)),
        _accident("A4", route="A0006B", villes=("Arcueil",), points=((48.798, 2.344),)),
    )]
    assert sorted(titres) == [
        "Accident sur la D912 à Bron", "Accident sur la N70 à Saint-Vallier",
        "Accident sur l’A20 à Méreau", "Accident sur l’A6B à Arcueil",
    ]


@pytest.mark.parametrize("route", ["75000C02", "", "VC12", "XYZ"])
def test_un_code_de_voirie_urbaine_n_est_pas_une_route(route):
    (evt,) = _evenements(_accident(route=route, villes=("Méreau",), points=((47.2, 2.03),)))
    assert evt["titre"] == "Accident à Méreau"


def test_preposition_au_et_aux_pour_les_communes_a_article():
    evts = _evenements(
        _accident("A1", route="A0011", villes=("Le Mans",), points=((47.9819, 0.1957),)),
        _accident("A2", route="N0100", villes=("Les Angles",), points=((43.9414, 4.7563),)),
    )
    par_insee = {e["lieu_code_insee"]: e["titre"] for e in evts}
    assert par_insee == {"72181": "Accident sur l’A11 au Mans", "30011": "Accident sur la N100 aux Angles"}


@pytest.mark.parametrize("lat,lon,insee", [
    (46.6457, 4.3569, "71486"),   # Saône-et-Loire
    (45.1794, 4.8201, "26333"),   # Drôme
    (45.2833, -0.0731, "16357"),  # Charente
    (48.2796, 6.3198, "88437"),   # Vosges
])
def test_les_homonymes_se_departagent_par_la_position(lat, lon, insee):
    """Quatre « Saint-Vallier » en France : le nom seul est ambigu."""
    (evt,) = _evenements(_accident(villes=("Saint-Vallier",), points=((lat, lon),)))
    assert evt["lieu_code_insee"] == insee


def test_sans_nom_de_ville_la_commune_la_plus_proche_est_retenue():
    (evt,) = _evenements(_accident(villes=(), points=((47.9819, 0.1957),)))
    assert evt["lieu_code_insee"] == "72181" and evt["lieu_nom"] == "Le Mans"
    assert evt["titre"] == "Accident sur la N20"


def test_un_troncon_est_place_a_mi_chemin_et_decrit_entre_deux_communes():
    (evt,) = _evenements(_fermeture("F1", route="N0051", villes=("Bazancourt", "Chatelet-sur-Retourne"),
                                    points=((49.0, 4.0), (49.2, 4.4))))
    assert evt["titre"] == "Route fermée sur la N51 entre Bazancourt et Chatelet-sur-Retourne"
    assert evt["lieu_lat"] == pytest.approx(49.1) and evt["lieu_lon"] == pytest.approx(4.2)


def test_sans_coordonnees_l_evenement_reste_national():
    (evt,) = _evenements(_accident(points=()))
    assert evt["lieu_niveau"] == "national" and "lieu_lat" not in evt and "skip_geocoding" not in evt
    assert evt["lieu_code_insee"] is None


def test_hors_de_la_base_des_communes_les_coordonnees_restent_sans_code_insee():
    (evt,) = _evenements(_accident(villes=("Quelque part",), points=((45.0, -10.0),)))
    assert evt["lieu_lat"] == 45.0 and evt["lieu_code_insee"] is None and evt["lieu_nom"] == "Quelque part"


@pytest.mark.parametrize("points", [((95.0, 2.0),), ((45.0, 200.0),), (("x", "y"),)])
def test_des_coordonnees_absurdes_sont_ignorees(points):
    (evt,) = _evenements(_accident(points=points))
    assert "lieu_lat" not in evt and evt["lieu_niveau"] == "national"


def test_une_bretelle_fermee_n_est_pas_une_route_fermee():
    evts = _evenements(
        _fermeture("F1", route="A0004", villes=("Charenton-le-Pont",), points=((48.82, 2.404),)),
        _fermeture("F2", route="A0006", villes=("Arcueil",), points=((48.798, 2.344),), precisions=("Sur bretelle d'entrée",)),
    )
    assert sorted(e["titre"] for e in evts) == [
        "Bretelle fermée sur l’A6 à Arcueil", "Route fermée sur l’A4 à Charenton-le-Pont",
    ]


def test_des_travaux_ne_sont_publies_que_s_ils_barrent_la_chaussee():
    libres = _enreg("MaintenanceWorks", "W1", extra="<ns2:trafficConstrictionType>lanesBlocked</ns2:trafficConstrictionType>")
    barres = _enreg("MaintenanceWorks", "W2", extra="<ns2:trafficConstrictionType>carriagewayBlocked</ns2:trafficConstrictionType>")
    assert [e["titre"] for e in _evenements(libres)] == []
    (evt,) = _evenements(barres)
    assert evt["titre"].startswith("Chaussée barrée") and evt["gravite"] == 1


def test_un_vehicule_en_panne_n_est_un_evenement_que_s_il_bloque_la_voie():
    gene = _enreg("VehicleObstruction", "V1", extra="<ns2:vehicleObstructionType>brokenDownVehicle</ns2:vehicleObstructionType>")
    bloque = _enreg("VehicleObstruction", "V2", villes=("Bron",), points=((45.727, 4.915),),
                    extra="<ns2:trafficConstrictionType>lanesBlocked</ns2:trafficConstrictionType>")
    evts = _evenements(gene, bloque)
    assert [e["titre"] for e in evts] == ["Véhicule immobilisé sur la N20 à Bron"] and evts[0]["gravite"] == 0


def test_un_obstacle_hors_de_la_voie_de_circulation_ne_gene_personne():
    sur_voie = _enreg("GeneralObstruction", "O1", villes=("Bron",), points=((45.727, 4.915),), precisions=("Situé 478 m à l'est de A86",))
    hors_voie = _enreg("GeneralObstruction", "O2", precisions=("Hors voie de circulation",))
    refuge = _enreg("GeneralObstruction", "O3", precisions=("Dans le refuge",))
    assert [e["titre"] for e in _evenements(sur_voie, hors_voie, refuge)] == ["Obstacle sur la N20 à Bron"]


@pytest.mark.parametrize("type_,extra,libelle,gravite", [
    ("Accident", "", "Accident", 1),
    ("InfrastructureDamageObstruction", "", "Dégradation de la chaussée", 1),
    ("AnimalPresenceObstruction", "", "Animal", 0),
    ("EnvironmentalObstruction", "<ns2:environmentalObstructionType>rockfalls</ns2:environmentalObstructionType>", "Chute de pierres", 1),
    ("EnvironmentalObstruction", "<ns2:environmentalObstructionType>subsidence</ns2:environmentalObstructionType>", "Effondrement de la chaussée", 1),
    ("EnvironmentalObstruction", "<ns2:environmentalObstructionType>inconnu</ns2:environmentalObstructionType>", "Obstacle sur la route", 1),
])
def test_libelle_et_gravite_par_type(type_, extra, libelle, gravite):
    (evt,) = _evenements(_enreg(type_, "X1", extra=extra))
    assert evt["titre"].startswith(libelle) and evt["gravite"] == gravite


def test_une_fermeture_hivernale_publiee_sous_deux_types_donne_un_evenement():
    commun = dict(route="D1006", villes=("Lanslebourg-Mont-Cenis",), points=((45.26, 6.90),))
    meteo = _enreg("WeatherRelatedRoadConditions", "M1", description="Fermeture hivernale du col du Mont-Cenis.", **commun)
    gestion = _fermeture("M2", "closedPermanentlyForTheWinter", **commun)
    (evt,) = _evenements(meteo, gestion)
    assert evt["titre"] == "Fermeture hivernale sur la D1006 à Lanslebourg-Mont-Cenis" and evt["gravite"] == 0


def test_des_conditions_hivernales_difficiles_ne_sont_pas_une_fermeture():
    (evt,) = _evenements(_enreg("WeatherRelatedRoadConditions", "M1", description="Neige sur la chaussée, chaînes obligatoires."))
    assert evt["titre"].startswith("Conditions hivernales difficiles") and evt["gravite"] == 1


def test_deux_accidents_distincts_ne_sont_pas_fusionnes():
    evts = _evenements(_accident("A1", villes=("Bron",), points=((45.727, 4.915),)),
                       _accident("A2", villes=("Genas",), points=((45.734, 4.981),)))
    assert len(evts) == 2


# ── Validité et filtres ─────────────────────────────────────────────────────

def test_un_enregistrement_a_venir_ou_echu_est_ignore():
    evts = _evenements(
        _accident("A1"),
        _accident("A2", debut="2026-12-17T08:00:00+01:00"),                                  # demain
        _accident("A3", debut="2026-12-10T08:00:00+01:00", fin="2026-12-15T08:00:00+01:00"),  # hier
    )
    assert len(evts) == 1


def test_un_enregistrement_en_cours_avec_fin_future_est_publie():
    assert len(_evenements(_accident(debut="2026-12-16T08:00:00+01:00", fin="2026-12-20T08:00:00+01:00"))) == 1


def test_un_enregistrement_suspendu_ou_simplement_possible_est_ignore():
    assert _evenements(_accident("A1", statut="suspended")) == []
    assert _evenements(_accident("A2", proba="riskOf")) == []
    assert len(_evenements(_accident("A3", proba="probable"))) == 1


def test_un_enregistrement_sans_identifiant_est_ignore():
    """Sans identifiant, source_url (clé d'unicité des événements) serait indéterminé."""
    avec_id = _accident("A1")
    sans_id = avec_id.replace(' id="A1"', "")
    assert 'id="A1"' in avec_id and 'id="A1"' not in sans_id
    assert len(_evenements(avec_id)) == 1
    assert _evenements(sans_id) == []


def test_les_dates_sont_ramenees_en_utc():
    (evt,) = _evenements(_accident(debut="2026-12-16T09:00:00.000+01:00"))
    assert evt["date_publication"] == "2026-12-16T08:00:00+00:00"


def test_sans_date_de_debut_la_creation_fait_foi():
    brut = _accident().replace("<ns2:overallStartTime>2026-12-16T09:00:00.000+01:00</ns2:overallStartTime>", "")
    (evt,) = bison_fute.parse_evenements(_publication(brut), MAINTENANT)
    assert evt["date_publication"] == "2026-12-16T07:55:00+00:00"


def test_la_description_francaise_est_preferee():
    brut = _accident().replace(
        "<ns2:groupOfLocations",
        '<ns2:generalPublicComment><ns2:comment><ns2:values><ns2:value lang="en">Accident on the road</ns2:value>'
        '<ns2:value lang="fr">Accident sur la route</ns2:value></ns2:values></ns2:comment>'
        '<ns2:commentType>description</ns2:commentType></ns2:generalPublicComment><ns2:groupOfLocations', 1)
    (evt,) = bison_fute.parse_evenements(_publication(brut), MAINTENANT)
    assert evt["resume_ia"].startswith("Accident sur la route")


def test_un_balisage_dans_les_commentaires_est_neutralise():
    (evt,) = _evenements(_accident(description="<b>Accident</b> &lt;script&gt;x&lt;/script&gt; grave"))
    assert "<" not in evt["resume_ia"] and "grave" in evt["resume_ia"]


def test_le_plafond_est_de_150_evenements():
    accidents = [_accident(f"A{i}", route="N0020", villes=(f"Ville{i}",), points=((46.0 + i / 1000, 2.0),)) for i in range(200)]
    assert len(_evenements(*accidents)) == 150


def test_un_type_inconnu_est_ignore_sans_erreur():
    evts = _evenements(_enreg("NouveauTypeDuFlux", "N1"), _accident("A1"))
    assert len(evts) == 1


def test_un_enregistrement_illisible_n_empeche_pas_les_autres(monkeypatch, caplog):
    reel = bison_fute._evenement
    appels = []

    def _piege(enregistrement, maintenant):
        appels.append(1)
        if len(appels) == 1:
            raise ValueError("enregistrement corrompu")
        return reel(enregistrement, maintenant)

    monkeypatch.setattr(bison_fute, "_evenement", _piege)
    assert len(_evenements(_accident("A1"), _accident("A2", villes=("Bron",)), _accident("A3", villes=("Genas",)))) == 2
    assert "enregistrement corrompu" in caplog.text


# ── Flux inexploitable : une panne, pas un retour au calme ──────────────────

def test_aucun_evenement_n_est_pas_une_erreur():
    """Publication valide, rien que des travaux : un vrai retour au calme."""
    travaux = [_enreg("MaintenanceWorks", f"W{i}") for i in range(30)]
    assert _evenements(*travaux) == []
    assert _evenements() == []


@pytest.mark.parametrize("contenu,motif", [
    (b"", "illisible"),
    (b"<html><body>503 Service Unavailable</body>", "illisible"),
    (b"<?xml version='1.0'?><erreur>acces refuse</erreur>", "DATEX"),
    (b"<soap:Envelope xmlns:soap='http://www.w3.org/2003/05/soap-envelope'><soap:Body/></soap:Envelope>", "DATEX"),
])
def test_un_document_qui_n_est_pas_une_publication_datex_leve(contenu, motif):
    with pytest.raises(SourceUnavailable, match=motif):
        bison_fute.parse_evenements(contenu, MAINTENANT)


def test_un_flux_dont_les_types_ont_change_de_nom_est_une_erreur():
    """Vingt enregistrements, aucun type connu : le schéma a changé. Renvoyer « rien à
    signaler » effacerait les événements en cours."""
    inconnus = [_enreg(f"TypeRenomme{i}", f"R{i}") for i in range(bison_fute._SEUIL_SCHEMA)]
    with pytest.raises(SourceUnavailable, match="schéma"):
        bison_fute.parse_evenements(_publication(*inconnus), MAINTENANT)


def test_un_petit_flux_de_types_inconnus_n_est_pas_un_changement_de_schema():
    assert _evenements(*[_enreg(f"TypeRenomme{i}", f"R{i}") for i in range(3)]) == []


def test_un_flux_piege_est_refuse():
    piege = (b'<?xml version="1.0"?><!DOCTYPE d [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;">]>'
             b'<d2LogicalModel><payloadPublication>&b;</payloadPublication></d2LogicalModel>')
    with pytest.raises(SourceUnavailable, match="DOCTYPE"):
        bison_fute.parse_evenements(piege, MAINTENANT)


# ── Le connecteur, de bout en bout (réseau simulé) ──────────────────────────

async def test_le_connecteur_lit_le_flux_datex_du_reseau_routier_national(monkeypatch):
    demandees = []

    def handler(url):
        demandees.append(url)
        return _FakeResponse(200, content=EXTRAIT.read_bytes())

    monkeypatch.setattr(bison_fute.httpx, "AsyncClient", _fake_client(handler))
    connecteur = bison_fute.BisonFuteConnector()
    evts = await connecteur.run()
    assert demandees == [bison_fute._URL]
    assert bison_fute._URL.startswith("https://tipi.bison-fute.gouv.fr/bison-fute-ouvert/")
    assert connecteur.last_error is None and len(evts) > 0
    assert connecteur.replace_on_ingest is True and connecteur.name == "bison_fute"


@pytest.mark.parametrize("handler", [
    lambda url: _FakeResponse(403),
    lambda url: _FakeResponse(404),
    lambda url: _FakeResponse(429),
    lambda url: _FakeResponse(503),
    _raise_network,
    lambda url: _FakeResponse(200, content=b"<html>maintenance</html>"),
    lambda url: _FakeResponse(200, content=b""),
])
async def test_une_panne_de_la_source_est_signalee_et_ne_vide_pas_la_carte(monkeypatch, handler):
    monkeypatch.setattr(bison_fute.httpx, "AsyncClient", _fake_client(handler))
    connecteur = bison_fute.BisonFuteConnector()
    assert await connecteur.run() == []
    assert connecteur.last_error and "Bison Futé" in connecteur.last_error


async def test_un_flux_valide_sans_evenement_est_un_vrai_calme(monkeypatch):
    monkeypatch.setattr(bison_fute.httpx, "AsyncClient", _fake_client(lambda url: _FakeResponse(200, content=_publication())))
    connecteur = bison_fute.BisonFuteConnector()
    assert await connecteur.run() == []
    assert connecteur.last_error is None


# ── Contrat avec l'ingesteur ────────────────────────────────────────────────

async def test_les_evenements_traversent_l_ingesteur_avec_leur_position(monkeypatch):
    """Le contrat entre le connecteur et pipeline.ingestor : la position et le code INSEE de la
    source sont conservés tels quels, sans géocodage par le nom (ambigu : « Saint-Vallier »)."""
    from app.pipeline import ingestor

    async def _geocode_interdit(nom):
        raise AssertionError(f"géocodage inutile, la source donne les coordonnées : {nom}")

    monkeypatch.setattr(ingestor, "geocode", _geocode_interdit)
    for item in _extrait():
        evt = await ingestor._process_item(dict(item))
        assert evt is not None, f"rejeté par l'ingesteur : {item['titre']}"
        assert evt["geom"] == f"SRID=4326;POINT({item['lieu_lon']} {item['lieu_lat']})"
        assert evt["lieu_code_insee"] == item["lieu_code_insee"] and evt["lieu_niveau"] == "commune"
        assert evt["gravite"] in (0, 1) and evt["date_publication"].tzinfo is not None
