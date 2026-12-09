"""Rattacher un événement à un département.

``lieu_code_insee`` ne porte pas le même genre de code selon ``lieu_niveau`` :
code commune (« 31555 ») ou département (« 31 ») — qui commencent bien par le
code du département — mais code de RÉGION pour un événement régional
(« 76 » = Occitanie). Le filtre historique, ``lieu_code_insee LIKE '<dept>%'``,
rangeait donc l'actualité d'Occitanie en Seine-Maritime (76), celle de
Nouvelle-Aquitaine à Paris (75), de PACA en Seine-Saint-Denis (93)… et ne la
montrait jamais en Haute-Garonne.

Règle unique, appliquée par l'API, les notifications et les statistiques : un
événement concerne un département s'il s'y trouve, ou s'il est de niveau
région et porte la région de ce département. Outre-mer, région et département
partagent leur code à trois chiffres (971…988) : la règle reste la même.
"""
from sqlalchemy import and_, case, func, or_
from sqlalchemy.sql.elements import ColumnElement

from app.models import Event

# Code région INSEE (découpage 2016) de chaque département métropolitain.
_DEPARTEMENTS_PAR_REGION: dict[str, tuple[str, ...]] = {
    "11": ("75", "77", "78", "91", "92", "93", "94", "95"),                       # Île-de-France
    "24": ("18", "28", "36", "37", "41", "45"),                                   # Centre-Val de Loire
    "27": ("21", "25", "39", "58", "70", "71", "89", "90"),                       # Bourgogne-Franche-Comté
    "28": ("14", "27", "50", "61", "76"),                                         # Normandie
    "32": ("02", "59", "60", "62", "80"),                                         # Hauts-de-France
    "44": ("08", "10", "51", "52", "54", "55", "57", "67", "68", "88"),           # Grand Est
    "52": ("44", "49", "53", "72", "85"),                                         # Pays de la Loire
    "53": ("22", "29", "35", "56"),                                               # Bretagne
    "75": ("16", "17", "19", "23", "24", "33", "40", "47", "64", "79", "86", "87"),  # Nouvelle-Aquitaine
    "76": ("09", "11", "12", "30", "31", "32", "34", "46", "48", "65", "66", "81", "82"),  # Occitanie
    "84": ("01", "03", "07", "15", "26", "38", "42", "43", "63", "69", "73", "74"),  # Auvergne-Rhône-Alpes
    "93": ("04", "05", "06", "13", "83", "84"),                                   # Provence-Alpes-Côte d'Azur
    "94": ("2A", "2B"),                                                           # Corse
}

# Outre-mer : la région (ou collectivité) porte le code du département.
_OUTRE_MER = ("971", "972", "973", "974", "975", "976", "977", "978", "986", "987", "988")

REGION_DU_DEPARTEMENT: dict[str, str] = {
    **{d: r for r, depts in _DEPARTEMENTS_PAR_REGION.items() for d in depts},
    **{c: c for c in _OUTRE_MER},
}


def region_du_departement(dept: str) -> str | None:
    return REGION_DU_DEPARTEMENT.get(dept.strip().upper())


def concerne_le_departement(code_insee: str | None, niveau: str | None, dept: str) -> bool:
    """Version Python de :func:`filtre_departement` (notifications push)."""
    if not code_insee or not dept:
        return False
    if niveau == "region":
        return code_insee == region_du_departement(dept)
    return code_insee.startswith(dept)


def filtre_departement(dept: str) -> ColumnElement[bool]:
    """Clause SQL : événements du département, et régionaux de sa région."""
    clause = and_(Event.lieu_niveau != "region", Event.lieu_code_insee.like(f"{dept}%"))
    region = region_du_departement(dept)
    if region:
        clause = or_(clause, and_(Event.lieu_niveau == "region", Event.lieu_code_insee == region))
    return clause


def colonne_departement():
    """Code département d'un événement, pour les agrégats ; « » s'il n'en a pas.

    Outre-mer sur trois chiffres, Corse « 2A »/« 2B ». Un événement régional
    métropolitain n'a pas de département : son code (« 76 » = Occitanie) en
    aurait désigné un autre (la Seine-Maritime).
    """
    code = Event.lieu_code_insee
    return case(
        (code.is_(None), ""),
        (code.like("97%"), func.left(code, 3)),
        (code.like("98%"), func.left(code, 3)),
        (Event.lieu_niveau == "region", ""),
        else_=func.left(code, 2),
    )
