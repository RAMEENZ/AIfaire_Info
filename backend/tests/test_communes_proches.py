"""Communes proches d'un point (base locale hors-ligne).

Sert aux sources qui donnent des COORDONNÉES sans code INSEE (état du réseau
routier) : sans lui, l'événement n'apparaît dans aucune vue départementale.
"""
import pytest

from app import communes_db
from app.communes_db import communes_proches


def test_le_mans_est_la_commune_la_plus_proche_de_son_centre():
    (le_mans, *_) = communes_proches(47.9819, 0.1957, 5)
    assert le_mans["code_insee"] == "72181"
    assert le_mans["nom"] == "Le Mans"
    assert le_mans["distance_km"] < 0.5


def test_les_resultats_sont_tries_et_dans_le_rayon():
    proches = communes_proches(47.9819, 0.1957, 12)
    distances = [c["distance_km"] for c in proches]
    assert distances == sorted(distances)
    assert distances and max(distances) <= 12
    assert len({c["code_insee"] for c in proches}) == len(proches), "une commune ne peut apparaître qu'une fois"


def test_un_rayon_plus_petit_donne_moins_de_communes():
    assert len(communes_proches(47.9819, 0.1957, 3)) < len(communes_proches(47.9819, 0.1957, 15))


def test_chaque_resultat_a_les_champs_du_geocodeur():
    for c in communes_proches(45.7, 4.8, 8):
        assert set(c) >= {"lat", "lon", "code_insee", "nom", "dept", "niveau", "confiance_geo", "distance_km"}
        assert c["niveau"] == "commune"


@pytest.mark.parametrize("lat,lon", [
    (45.0, -10.0),    # Atlantique
    (0.0, 0.0),       # golfe de Guinée
    (60.0, 10.0),     # Norvège
])
def test_hors_de_france_aucune_commune(lat, lon):
    assert communes_proches(lat, lon, 15) == []


def test_corse():
    (ajaccio, *_) = communes_proches(41.9192, 8.7386, 5)
    assert ajaccio["code_insee"] == "2A004"


def test_les_homonymes_se_departagent_par_la_position():
    """Quatre « Saint-Vallier » en France : seule la proximité les distingue."""
    saone_et_loire = communes_proches(46.6457, 4.3569, 5)[0]
    drome = communes_proches(45.1794, 4.8201, 5)[0]
    assert (saone_et_loire["nom"], saone_et_loire["dept"]) == ("Saint-Vallier", "71")
    assert (drome["nom"], drome["dept"]) == ("Saint-Vallier", "26")


def test_paris_n_a_qu_un_centre_et_le_filtre_par_nom_reste_necessaire():
    """La base décrit Paris par un seul point (l'hôtel de ville) : un point du 16e
    arrondissement est plus près du centre de Boulogne-Billancourt. Le connecteur
    routier en tient compte en préférant le nom de commune donné par la source."""
    (paris, *_) = communes_proches(48.8566, 2.3522, 3)
    assert paris["code_insee"] == "75056"
    ordre = [c["nom"] for c in communes_proches(48.848, 2.249, 25)]
    assert "Paris" in ordre and ordre.index("Boulogne-Billancourt") < ordre.index("Paris")


def test_les_anciennes_communes_fusionnees_ne_sont_jamais_renvoyees():
    """Elles n'alimentent que l'index par nom (voir _load_anciennes) : leur code INSEE
    est celui de la commune de rattachement."""
    noms = {c["nom"] for c in communes_proches(45.9024, 6.1264, 10)}
    assert "Annecy" in noms
    assert "Cran-Gevrier" not in noms


def test_la_grille_est_construite_une_seule_fois():
    communes_proches(48.0, 2.0, 5)
    taille = sum(len(v) for v in communes_db._GRILLE.values())
    communes_proches(43.0, 5.0, 5)
    assert sum(len(v) for v in communes_db._GRILLE.values()) == taille
    assert taille == len(communes_db._BY_INSEE)


def test_distance_km_est_exacte_a_un_pour_cent():
    # Paris - Lyon à vol d'oiseau : ~392 km
    assert communes_db._distance_km(48.8566, 2.3522, 45.7578, 4.8320) == pytest.approx(392, rel=0.01)
    # Un degré de latitude : ~111 km
    assert communes_db._distance_km(46.0, 3.0, 47.0, 3.0) == pytest.approx(111.2, rel=0.01)
