"""Rattachement d'un événement à un département (app.departements).

Un événement de niveau région porte le code de la RÉGION dans
``lieu_code_insee`` (« 76 » = Occitanie). Le filtre par préfixe le rangeait
dans le département de même numéro (la Seine-Maritime) et l'absentait des
siens.
"""
import pytest

from app.departements import (
    REGION_DU_DEPARTEMENT,
    concerne_le_departement,
    region_du_departement,
)
from app.geo_data import DEPT_CODE_TO_NAME


def test_tous_les_departements_ont_une_region():
    manquants = sorted(set(DEPT_CODE_TO_NAME) - set(REGION_DU_DEPARTEMENT))
    assert manquants == []


def test_codes_region_du_geocodeur():
    """Les codes que le géocodeur attribue aux régions sont ceux de la table."""
    from app.pipeline import geocoder

    tables = (geocoder.REGION_COORDS, geocoder.DOM_TOM_COORDS)
    regions = {
        v["code_insee"] for t in tables for v in t.values() if v.get("niveau") == "region"
    }
    assert len(regions) >= 13 + 5
    assert regions <= set(REGION_DU_DEPARTEMENT.values())


@pytest.mark.parametrize("dept,region", [
    ("31", "76"), ("76", "28"), ("75", "11"), ("33", "75"), ("2A", "94"), ("2b", "94"),
    ("971", "971"), ("988", "988"),
])
def test_region_du_departement(dept, region):
    assert region_du_departement(dept) == region


@pytest.mark.parametrize("code,niveau,dept,attendu", [
    ("31555", "commune", "31", True),       # Toulouse
    ("76540", "commune", "76", True),       # Rouen
    ("31", "departement", "31", True),
    ("76", "region", "31", True),           # Occitanie, vue de Haute-Garonne
    ("76", "region", "76", False),          # Occitanie n'est pas la Seine-Maritime
    ("75", "region", "75", False),          # Nouvelle-Aquitaine n'est pas Paris
    ("75", "region", "33", True),
    ("971", "region", "971", True),         # Guadeloupe
    (None, "national", "31", False),
])
def test_concerne_le_departement(code, niveau, dept, attendu):
    assert concerne_le_departement(code, niveau, dept) is attendu
