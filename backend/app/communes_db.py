"""Base locale de geolocalisation des communes francaises (hors-ligne).

Charge `app/data/communes_geo.csv` (~35 000 communes enrichies de leurs
coordonnees GPS, code INSEE, population) dans un index en memoire et resout un
nom de commune en coordonnees SANS appel reseau. Sert de source prioritaire au
geocodeur ; l'API BAN externe ne reste qu'un repli pour les noms absents.

Le fichier CSV est genere par `backend/scripts/build_communes_db.py`.
"""
from __future__ import annotations

import csv
import math
import re
import logging
import os
import unicodedata
from collections.abc import Iterable
from typing import Any, Optional

logger = logging.getLogger(__name__)

_DATA_PATH = os.path.join(os.path.dirname(__file__), "data", "communes_geo.csv")
# Communes fusionnées depuis 2015, sous leur ancien nom (voir _load_anciennes).
_ANCIENNES_PATH = os.path.join(os.path.dirname(__file__), "data", "communes_anciennes_geo.csv")

# nom normalise -> meilleur enregistrement (commune la plus peuplee en cas
# d'homonymie, p.ex. plusieurs "Sainte-Croix").
_INDEX: dict[str, dict[str, Any]] = {}
# code INSEE -> enregistrement (clé UNIQUE : une commune = un INSEE). Permet une
# résolution exacte sans ambiguïté d'homonyme (URL actu.fr « commune_INSEE »).
_BY_INSEE: dict[str, dict[str, Any]] = {}
# code postal -> liste d'enregistrements (un CP peut couvrir plusieurs communes).
_BY_POSTAL: dict[str, list[dict[str, Any]]] = {}
# (nom normalisé, département) -> enregistrement. Permet de résoudre une commune
# par son nom SANS ambiguïté d'homonyme quand on connaît le département (ex.
# extraction depuis le slug d'une URL leparisien.fr « essonne-91/morsang-… »).
_BY_NAME_DEPT: dict[tuple[str, str], dict[str, Any]] = {}
_loaded = False

# Le fichier source donne 0 habitant à Paris, Lyon et Marseille : il les décrit
# par arrondissement (une ligne par code postal, population nulle). Les trois
# plus grandes villes de France tombaient donc sous tous les seuils de
# population — commune_from_text ne les reconnaissait pas dans un titre.
# Populations municipales INSEE 2021.
_POPULATION_PLM = {"75056": 2_133_111, "13055": 873_076, "69123": 522_250}


def normalize(name: str) -> str:
    """Identique a la normalisation du script de build : indispensable pour que
    les cles d'index et les requetes coincident.
    UPPERCASE, sans accents/ligatures, ST/STE -> SAINT/SAINTE, separateurs -> espace."""
    s = name.replace("œ", "oe").replace("Œ", "OE").replace("æ", "ae").replace("Æ", "AE")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).upper()
    s = "".join(ch if ch.isalnum() else " " for ch in s)
    toks = ["SAINT" if t == "ST" else "SAINTE" if t == "STE" else t for t in s.split()]
    return " ".join(toks)


def _load() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True  # on ne retente pas en boucle si le fichier manque
    if not os.path.exists(_DATA_PATH):
        logger.warning("communes_geo.csv introuvable (%s) : geocodage local desactive", _DATA_PATH)
        return
    n = 0
    with open(_DATA_PATH, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            try:
                rec = {
                    "lat": float(r["lat"]),
                    "lon": float(r["lon"]),
                    "code_insee": r["code_insee"],
                    "population": int(r["population"] or 0)
                    or _POPULATION_PLM.get(r["code_insee"], 0),
                    "dept": r["dept"],
                    "nom": r.get("nom") or r["nom_norm"].title(),
                }
            except (KeyError, ValueError):
                continue
            key = r["nom_norm"]
            prev = _INDEX.get(key)
            # En cas d'homonymie, on garde la commune la plus peuplee.
            if prev is None or rec["population"] > prev["population"]:
                _INDEX[key] = rec
            _BY_INSEE[rec["code_insee"]] = rec
            _BY_POSTAL.setdefault(r["code_postal"], []).append(rec)
            dk = (key, rec["dept"])
            prevd = _BY_NAME_DEPT.get(dk)
            if prevd is None or rec["population"] > prevd["population"]:
                _BY_NAME_DEPT[dk] = rec
            n += 1
    _load_anciennes()
    logger.info(
        "Base communes locale chargee : %d lignes, %d noms, %d INSEE, %d CP",
        n, len(_INDEX), len(_BY_INSEE), len(_BY_POSTAL),
    )


def _load_anciennes() -> None:
    """Ajoute les communes fusionnées, sous le nom qu'emploie encore la presse.

    Environ 2 500 communes ont fusionné depuis 2015 et ne figurent plus dans la
    table des communes actuelles. La presse locale continue pourtant de les
    nommer : « Cran-Gevrier » pour un quartier d'Annecy (relevé du 11/08/2026).
    Le garde-fou anti-lieu-inventé les prenait pour des inventions du modèle et
    l'article sortait de la carte.

    Elles n'alimentent QUE l'index par nom. Surtout pas _BY_INSEE : leur code
    INSEE est celui de la commune de rattachement, et les y inscrire ferait
    répondre « Cran-Gevrier » à une recherche sur le code d'Annecy. Ni
    _BY_POSTAL, qui y gagnerait des doublons sans rien résoudre de plus.
    """
    if not os.path.exists(_ANCIENNES_PATH):
        return
    ajoutees = 0
    with open(_ANCIENNES_PATH, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            key = r["nom_norm"]
            # Une commune actuelle n'est jamais masquée : le fichier est déjà
            # filtré à la construction, ce test est la seconde barrière.
            if key in _INDEX:
                continue
            try:
                _INDEX[key] = {
                    "lat": float(r["lat"]),
                    "lon": float(r["lon"]),
                    "code_insee": r["code_insee"],
                    "population": 0,
                    "dept": r["dept"],
                    "nom": r["nom"],
                }
            except (KeyError, ValueError):
                continue
            ajoutees += 1
    logger.info("Communes fusionnées ajoutees a l'index par nom : %d", ajoutees)


def _as_result(rec: dict[str, Any]) -> dict[str, Any]:
    return {
        "lat": rec["lat"],
        "lon": rec["lon"],
        "code_insee": rec["code_insee"],
        "nom": rec["nom"],
        "dept": rec["dept"],
        "niveau": "commune",
        "confiance_geo": 0.9,
    }


def lookup_in_dept(name: Optional[str], dept: Optional[str]) -> Optional[dict[str, Any]]:
    """Résout un nom de commune DANS un département donné (désambiguïse les
    homonymes : « Saint-Denis » en 93 ≠ à la Réunion). None si absent."""
    if not name or not dept:
        return None
    _load()
    rec = _BY_NAME_DEPT.get((normalize(name), dept))
    return _as_result(rec) if rec else None


def lookup_by_insee(code: Optional[str]) -> Optional[dict[str, Any]]:
    """Résout un code INSEE exact en commune (sans ambiguïté). None si inconnu."""
    if not code:
        return None
    _load()
    rec = _BY_INSEE.get(code.upper())
    return _as_result(rec) if rec else None


def lookup_by_postal(cp: Optional[str], name_hint: Optional[str] = None) -> Optional[dict[str, Any]]:
    """Résout un code postal en commune. Si plusieurs communes partagent le CP,
    on privilégie celle dont le nom normalisé apparaît dans name_hint, sinon la
    plus peuplée. None si CP inconnu."""
    if not cp:
        return None
    _load()
    recs = _BY_POSTAL.get(cp)
    if not recs:
        return None
    if name_hint and len(recs) > 1:
        hint = normalize(name_hint)
        for rec in recs:
            nn = normalize(rec["nom"])
            if nn and nn in hint:
                return _as_result(rec)
    return _as_result(max(recs, key=lambda r: r["population"]))


def _dans_les_departements(
    key: str, departements: Iterable[str]
) -> Optional[dict[str, Any]]:
    """L'homonyme le plus peuplé parmi ces départements, ou None."""
    trouvees = [r for d in departements if (r := _BY_NAME_DEPT.get((key, d)))]
    return max(trouvees, key=lambda r: r["population"]) if trouvees else None


def lookup_commune(
    name: Optional[str], departements: Iterable[str] = ()
) -> Optional[dict[str, Any]]:
    """Resout un nom de commune en GeoResult hors-ligne, ou None si absent.

    Renvoie un dict {lat, lon, code_insee, niveau:"commune", confiance_geo}.
    confiance_geo = 0.9 (centroide officiel d'une commune existante).

    Sans autre indice, un homonyme désigne la commune la plus peuplée : un
    « Saint-Denis » du « Parisien : Seine-Saint-Denis » partait à La Réunion.
    ``departements`` (ceux de la région d'un flux régional) donne cet indice :
    l'homonyme qui s'y trouve l'emporte."""
    if not name:
        return None
    _load()
    if not _INDEX:
        return None
    key = normalize(name)
    rec = _dans_les_departements(key, departements) or _INDEX.get(key)
    return _as_result(rec) if rec else None


# ── Reconnaissance d'une commune dans un texte libre ─────────────────────────
# Un tiers des articles restaient « national » alors que leur titre nomme une
# commune. La table locale en compte 35 000 : chercher n'importe laquelle
# produirait surtout du bruit (« Bar », « Sec », « Nice » dans « Nice-Matin »),
# d'où trois garde-fous : population minimale, liste noire de noms ambigus, et
# exigence d'une majuscule initiale dans le texte d'origine (un toponyme est un
# nom propre).

# Population minimale pour qu'un nom de commune trouvé dans un texte soit
# retenu. En dessous, le risque d'homonymie avec un mot courant dépasse le
# gain : ces communes restent atteignables par les autres chemins (INSEE ou
# code postal dans l'URL, extraction LLM).
_TEXT_MATCH_MIN_POPULATION = 3000

# Noms de communes qui sont AUSSI des mots courants, des prénoms ou des
# éléments de nom propre fréquents dans la presse. Exclus de la détection en
# texte libre (ils restent résolus par INSEE/CP/nom exact).
_AMBIGUOUS_NAMES = frozenset({
    "BAR", "SEC", "SAINT AMOUR", "MER", "VILLE", "PORT", "LE PORT", "MONTS",
    "USSEL", "CHAMPAGNE", "BEAUNE", "MEDIS", "COGNAC", "MARTIN", "LAURENT",
    "VINCENT", "JULIEN", "MAURICE", "DENIS", "FLORENT", "GERMAIN", "REMY",
    "ORANGE", "AVORD", "CONDOM", "MARANS", "SAINT LOUIS", "LOUIS", "PIERRE",
    "LUC", "PAUL", "CLAUDE", "ANDRE", "MICHEL", "THOMAS", "SIMON", "NOEL",
    "BRIE", "CHABLIS", "SANCERRE", "GRAVE", "LOUPE", "CAMPAGNE", "LA MOTTE",
    "MONACO", "LA GARDE", "LA CHAPELLE", "LES ESSARTS", "MOTTE", "GARDE",
})

# Index texte : nom normalisé -> record, restreint aux communes éligibles.
_TEXT_INDEX: dict[str, dict[str, Any]] = {}
_TEXT_INDEX_BUILT = False
# Nombre maximal de mots d'un nom de commune (« Saint-Étienne-du-Rouvray »),
# borne les n-grammes testés.
_MAX_NAME_WORDS = 5


def _build_text_index() -> None:
    global _TEXT_INDEX_BUILT
    if _TEXT_INDEX_BUILT:
        return
    _load()
    _TEXT_INDEX_BUILT = True
    for key, rec in _INDEX.items():
        if rec["population"] < _TEXT_MATCH_MIN_POPULATION:
            continue
        if key in _AMBIGUOUS_NAMES:
            continue
        if len(key) < 4:
            continue
        _TEXT_INDEX[key] = rec


def _candidat_texte(
    key: str, departements: tuple[str, ...], seulement_ces_departements: bool
) -> Optional[dict[str, Any]]:
    if not seulement_ces_departements:
        general = _TEXT_INDEX.get(key)
        # Nom retenu sur le critère habituel ; homonyme de la région si connu.
        return (_dans_les_departements(key, departements) or general) if general else None
    if key in _AMBIGUOUS_NAMES or len(key) < 4:
        return None
    local = _dans_les_departements(key, departements)
    if local and local["population"] >= _TEXT_MATCH_MIN_POPULATION:
        return local
    return None


def commune_from_text(
    text: Optional[str],
    departements: Iterable[str] = (),
    seulement_ces_departements: bool = False,
) -> Optional[dict[str, Any]]:
    """Cherche un nom de commune dans un texte libre (titre, chapô).

    Ne retient que les communes d'au moins 3 000 habitants, hors liste noire,
    et dont l'occurrence commence par une majuscule dans le texte d'origine.
    En cas de plusieurs candidats, le nom le plus long l'emporte (« Saint-Denis
    de la Réunion » plutôt que « Saint-Denis »). None si rien de sûr.

    ``departements`` : ceux de la région du flux, pour lever les homonymes
    (voir lookup_commune). Avec ``seulement_ces_departements``, seule une
    commune de ces départements est retenue — et le seuil de population porte
    sur elle : c'est le garde-fou d'un texte plus long et plus bruité que le
    titre, le chapô.
    """
    departements = tuple(departements)
    if seulement_ces_departements and not departements:
        return None
    if not text:
        return None
    _build_text_index()
    if not _TEXT_INDEX:
        return None

    # Les mots du texte d'origine, pour vérifier la majuscule initiale.
    raw_words = [w for w in re.split(r"[^\w'’-]+", text) if w]
    norm_words = [normalize(w) for w in raw_words]

    best: Optional[tuple[int, dict[str, Any]]] = None
    for i, raw in enumerate(raw_words):
        # Un toponyme est un nom propre : première lettre en majuscule.
        # (Écarte « la mer », « le port » en minuscules.)
        if not raw[:1].isupper():
            continue
        for span in range(_MAX_NAME_WORDS, 0, -1):
            if i + span > len(norm_words):
                continue
            candidate = " ".join(w for w in norm_words[i:i + span] if w)
            if not candidate:
                continue
            rec = _candidat_texte(candidate, departements, seulement_ces_departements)
            if rec and (best is None or span > best[0]):
                best = (span, rec)
                break
    return _as_result(best[1]) if best else None


# ── Communes proches d'un point ──────────────────────────────────────────────
# Une source qui donne des COORDONNÉES (état du réseau routier, par exemple) mais
# pas le code INSEE : sans lui, l'événement n'apparaît dans aucune vue
# départementale (filtre sur lieu_code_insee, cf. departements.py). Chercher par
# NOM de commune serait ambigu (« Saint-Vallier » existe dans trois départements).
#
# Grille de 0,2° (~22 km de côté) : une requête ne compare que les communes des
# cases voisines, quelques centaines au plus, au lieu des 35 000.
_GRILLE_PAS = 0.2
_GRILLE: dict[tuple[int, int], list[dict[str, Any]]] = {}
_GRILLE_CONSTRUITE = False
_KM_PAR_DEGRE_LAT = 111.2


def _case(lat: float, lon: float) -> tuple[int, int]:
    return math.floor(lat / _GRILLE_PAS), math.floor(lon / _GRILLE_PAS)


def _distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distance approchée (projection équirectangulaire), exacte à mieux que 1 %
    sur les quelques dizaines de kilomètres qui nous intéressent."""
    dy = (lat2 - lat1) * _KM_PAR_DEGRE_LAT
    dx = (lon2 - lon1) * _KM_PAR_DEGRE_LAT * math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot(dx, dy)


def _construire_grille() -> None:
    global _GRILLE_CONSTRUITE
    if _GRILLE_CONSTRUITE:
        return
    _load()
    _GRILLE_CONSTRUITE = True
    for rec in _BY_INSEE.values():
        _GRILLE.setdefault(_case(rec["lat"], rec["lon"]), []).append(rec)


def communes_proches(lat: float, lon: float, rayon_km: float = 15.0) -> list[dict[str, Any]]:
    """Communes dont le centre est à moins de ``rayon_km`` du point, de la plus
    proche à la plus lointaine.

    Chaque résultat est le dict habituel (lat, lon, code_insee, nom, dept,
    niveau, confiance_geo) plus ``distance_km``. Liste vide hors de France, hors
    rayon, ou si la base locale est absente. Ne considère que les communes
    actuelles (jamais les anciennes communes fusionnées).
    """
    _construire_grille()
    if not _GRILLE:
        return []
    # Largeur d'une case en longitude, à cette latitude, pour borner la recherche.
    km_case_lon = max(_GRILLE_PAS * _KM_PAR_DEGRE_LAT * math.cos(math.radians(lat)), 1.0)
    km_case_lat = _GRILLE_PAS * _KM_PAR_DEGRE_LAT
    r_lat = math.ceil(rayon_km / km_case_lat)
    r_lon = math.ceil(rayon_km / km_case_lon)
    ci, cj = _case(lat, lon)
    trouvees: list[tuple[float, dict[str, Any]]] = []
    for i in range(ci - r_lat, ci + r_lat + 1):
        for j in range(cj - r_lon, cj + r_lon + 1):
            for rec in _GRILLE.get((i, j), ()):
                d = _distance_km(lat, lon, rec["lat"], rec["lon"])
                if d <= rayon_km:
                    trouvees.append((d, rec))
    trouvees.sort(key=lambda t: t[0])
    return [{**_as_result(rec), "distance_km": round(d, 2)} for d, rec in trouvees]
