"""Événements routiers Bison Futé : flux DATEX II du réseau routier national.

Source : « Circulation en temps réel – Réseau routier non concédé », Point
d'Accès National aux données de mobilité (transport.data.gouv.fr), Licence
Ouverte 2.0. Le flux agrège les événements des directions interdépartementales
des routes (DIR) au format XML DATEX II ; il est mis à jour toutes les heures.
Il couvre les routes nationales et les autoroutes NON concédées.

Pourquoi ce flux : l'ancien connecteur lisait des flux RSS de
www.bison-fute.gouv.fr, tous en 404 au 16/12/2026 (30 échecs par jour), avec la
page d'accueil pour repli : sans balisage exploitable depuis la refonte du site.

Ce qu'il contient : l'outil d'exploitation des DIR, pas un fil éditorial (485
enregistrements le 16/12/2026). Les trois quarts sont des travaux planifiés, des
limitations de vitesse et des consignes de gestion, sans texte pour la plupart.
On ne garde que ce qui compte pour un lecteur : accidents, obstacles sur la
chaussée, routes fermées ou barrées, fermetures hivernales. Le tri repose sur les
champs STRUCTURÉS du flux (type d'enregistrement, ``roadClosed``,
``carriagewayBlocked``, ``lanesBlocked``…), pas sur le texte libre.

Lieu : chaque enregistrement porte ses coordonnées. Le code INSEE, indispensable
pour apparaître dans une vue départementale, s'en déduit par la base locale des
communes (communes_db.communes_proches), sans appel réseau.

Gravité : jamais plus de 1. Le niveau 2 ouvre le brief d'alertes et les
notifications push (pipeline/push.py), réservé aux alertes officielles (météo,
crues, séismes) : un accident ou une route barrée n'en est pas une.
"""
import hashlib
import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any

import httpx

from app import communes_db
from app.connectors.base import BaseConnector, SourceUnavailable
from app.connectors.xml_utils import couper, date_utc, lire_xml, texte_brut

logger = logging.getLogger("connector.bison_fute")

_URL = "https://tipi.bison-fute.gouv.fr/bison-fute-ouvert/publicationsDIR/Evenementiel-DIR/grt/RRN/content.xml"
# Page publique de Bison Futé : les enregistrements n'ont pas d'URL propre, source_url
# (clé d'unicité des événements) en dérive par un fragment stable.
_HOMEPAGE = "https://www.bison-fute.gouv.fr/"

UA = "faire-info/1.0"

# La carte du jour compte ~50 événements retenus ; ce plafond n'est qu'un garde-fou.
_MAX_EVENEMENTS = 150
# Commune d'un point : à défaut de nom dans le flux, centre de commune le plus proche
# dans ce rayon ; et rayon où chercher la commune que le flux nomme (une grande ville
# comme Marseille s'étend bien au-delà de 15 km de son centre).
_RAYON_COMMUNE_KM = 15.0
_RAYON_NOM_KM = 25.0
# Un flux de cette taille sans AUCUN type d'enregistrement connu a changé de schéma.
_SEUIL_SCHEMA = 20

_XSI = "{http://www.w3.org/2001/XMLSchema-instance}type"
_LANG = "{http://www.w3.org/XML/1998/namespace}lang"

# Tous les types d'enregistrement du flux au 16/12/2026, retenus ou non : sert à
# reconnaître un flux dont le schéma a changé (voir _verifier_schema).
_TYPES_CONNUS = frozenset({
    "Accident", "AnimalPresenceObstruction", "ConstructionWorks", "EnvironmentalObstruction",
    "GeneralInstructionOrMessageToRoadUsers", "GeneralNetworkManagement", "GeneralObstruction",
    "InfrastructureDamageObstruction", "MaintenanceWorks", "ReroutingManagement",
    "RoadOrCarriagewayOrLaneManagement", "RoadsideServiceDisruption", "SpeedManagement",
    "VehicleObstruction", "WeatherRelatedRoadConditions",
})

_LIBELLES_ENVIRONNEMENT = {
    "subsidence": "Effondrement de la chaussée",
    "landslip": "Glissement de terrain",
    "rockfalls": "Chute de pierres",
    "fallenTrees": "Arbre sur la chaussée",
    "flooding": "Inondation de la chaussée",
    "snowDrifts": "Congères sur la chaussée",
    "avalanches": "Avalanche",
}

# Hors de la voie de circulation : un obstacle sur la bande d'arrêt d'urgence ou
# dans un refuge ne gêne pas la circulation.
_HORS_VOIE = re.compile(r"hors\s+(?:de\s+la\s+)?(?:voie|chauss[ée]e)|bande d['’]arr[êe]t|\bBAU\b|\brefuge\b", re.I)
_FERMETURE = re.compile(r"\bferm", re.I)
# Précision d'organisation interne, sans intérêt pour le lecteur.
_ORGANISATION = re.compile(r"^DIR\b", re.I)
# Remplissage des commentaires du flux (« La mesure est obligatoire », « Sur 0 m »).
_REMPLISSAGE = re.compile(r"^(?:la mesure est obligatoire|sur \d+ ?m)\.?$", re.I)
_BRETELLE = re.compile(r"\bbretelle", re.I)
# Routes nationales, départementales et autoroutes (« A6B »). Le flux donne aussi des codes
# de voirie urbaine (« 75000C02 ») qui ne disent rien au lecteur.
_ROUTE = re.compile(r"^(A|N|D|E|M|RN|RD)0*(\d+)([A-Za-z]?)$")


def _type(enregistrement: ET.Element) -> str:
    return (enregistrement.get(_XSI) or "").rsplit(":", 1)[-1]


def _valeur(element: ET.Element, balise: str) -> str:
    """Texte de la première balise ``balise`` sous ``element`` (espace de noms ignoré)."""
    return (element.findtext(f".//{{*}}{balise}") or "").strip()


def _en_francais(element: ET.Element) -> str:
    """Texte des ``value`` multilingues d'un élément DATEX, en français si possible.

    DATEX II porte la langue dans un attribut ``lang`` NON qualifié
    (``<value lang="fr">``), pas dans ``xml:lang`` ; les deux sont lus. À défaut de
    français, la première valeur non vide.
    """
    valeurs = [v for v in element.findall(".//{*}value") if (v.text or "").strip()]
    francais = [v for v in valeurs if (v.get("lang") or v.get(_LANG) or "").lower().startswith("fr")]
    choisi = (francais or valeurs or [None])[0]
    return texte_brut(choisi.text) if choisi is not None else ""


def _commentaires(enregistrement: ET.Element) -> dict[str, list[str]]:
    """Commentaires publics de l'enregistrement, par genre (``description``,
    ``locationDescriptor``, ``internalNote``…), en français."""
    par_genre: dict[str, list[str]] = {}
    for commentaire in enregistrement.findall("{*}generalPublicComment"):
        texte = _en_francais(commentaire)
        if texte:
            par_genre.setdefault((commentaire.findtext("{*}commentType") or "").strip(), []).append(texte)
    return par_genre


def _coordonnees(enregistrement: ET.Element) -> tuple[float, float] | None:
    """Centre de la localisation : le point, ou le milieu d'un tronçon."""
    groupe = enregistrement.find("{*}groupOfLocations")
    if groupe is None:
        return None
    latitudes = groupe.findall(".//{*}latitude")
    longitudes = groupe.findall(".//{*}longitude")
    points: list[tuple[float, float]] = []
    for la, lo in zip(latitudes, longitudes):
        try:
            lat, lon = float(la.text or ""), float(lo.text or "")
        except ValueError:
            continue
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            points.append((lat, lon))
    if not points:
        return None
    return sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points)


def _noms(enregistrement: ET.Element, genre: str) -> list[str]:
    """Noms TPEG de la localisation d'un genre donné (``townName``, ``linkName``), sans doublon."""
    groupe = enregistrement.find("{*}groupOfLocations")
    trouves: list[str] = []
    if groupe is None:
        return trouves
    for nom in groupe.findall(".//{*}name"):
        if (nom.findtext("{*}tpegOtherPointDescriptorType") or "").strip() != genre:
            continue
        valeur = _en_francais(nom)
        if valeur and valeur not in trouves:
            trouves.append(valeur)
    return trouves


def _route(enregistrement: ET.Element) -> str:
    """Numéro de route lisible : « N0020 » devient « N20 », « A0006 » devient « A6 »."""
    for brut in (_valeur(enregistrement, "roadNumber"), *_noms(enregistrement, "linkName")):
        m = _ROUTE.match(brut.strip().upper())
        if m:
            return f"{m[1]}{m[2]}{m[3]}"
    return ""


def _qualifier(type_: str, enregistrement: ET.Element, description: str, lieu: str) -> tuple[str, int] | None:
    """(libellé, gravité) d'un enregistrement qui mérite d'être publié, sinon None.

    Le tri s'appuie sur les champs structurés. Les travaux, limitations de
    vitesse, déviations de bretelles et consignes n'en sont pas, sauf lorsqu'ils
    barrent la chaussée.
    """
    contrainte = _valeur(enregistrement, "trafficConstrictionType")
    gestion = _valeur(enregistrement, "roadOrCarriagewayOrLaneManagementType")

    if type_ == "Accident":
        return "Accident", 1
    if type_ == "EnvironmentalObstruction":
        return _LIBELLES_ENVIRONNEMENT.get(_valeur(enregistrement, "environmentalObstructionType"), "Obstacle sur la route"), 1
    if type_ == "InfrastructureDamageObstruction":
        return "Dégradation de la chaussée", 1
    if type_ == "AnimalPresenceObstruction":
        return "Animal", 0
    if type_ == "GeneralObstruction":
        return None if _HORS_VOIE.search(f"{description} {lieu}") else ("Obstacle", 1)
    if type_ == "VehicleObstruction":
        # Un véhicule en panne n'est un événement que s'il bloque la circulation.
        return ("Véhicule immobilisé", 0) if contrainte in ("lanesBlocked", "carriagewayBlocked") else None
    if type_ == "WeatherRelatedRoadConditions":
        return ("Fermeture hivernale", 0) if _FERMETURE.search(description) else ("Conditions hivernales difficiles", 1)
    if gestion == "closedPermanentlyForTheWinter":
        return "Fermeture hivernale", 0
    if gestion == "roadClosed" or contrainte == "carriagewayBlocked":
        # Une bretelle fermée n'est pas une route fermée ; et la même fermeture est
        # publiée sous deux types (gestion de voie et travaux) : un seul libellé.
        if _BRETELLE.search(f"{description} {lieu}"):
            return "Bretelle fermée", 1
        return ("Route fermée", 1) if gestion == "roadClosed" else ("Chaussée barrée", 1)
    return None


def _a_la_ville(ville: str) -> str:
    """« à Méreau », mais « au Mans » et « aux Angles »."""
    if ville.startswith("Le "):
        return f"au {ville[3:]}"
    if ville.startswith("Les "):
        return f"aux {ville[4:]}"
    return f"à {ville}"


def _titre(libelle: str, route: str, villes: list[str]) -> str:
    lieu = ""
    if route:
        lieu += f" sur {'l’' if route.startswith('A') else 'la '}{route}"
    if len(villes) == 1:
        lieu += f" {_a_la_ville(villes[0])}"
    elif len(villes) >= 2:
        lieu += f" entre {villes[0]} et {villes[1]}"
    return libelle + lieu


def _phrase(texte: str) -> str:
    texte = texte.strip()
    texte = texte[:1].upper() + texte[1:]
    return texte if texte.endswith((".", "!", "?")) else texte + "."


def _commune(lat: float, lon: float, villes: list[str]) -> dict[str, Any] | None:
    """Commune du point : celle que nomme le flux si elle est dans les environs,
    sinon la plus proche.

    Le nom seul serait ambigu (« Saint-Vallier » existe dans plusieurs
    départements) : on ne le cherche que parmi les communes voisines du point.
    La base ne donne qu'UN centre par commune, ce qui trompe la « plus proche »
    pour les grandes villes : un point du 16e arrondissement est plus près du
    centre de Boulogne-Billancourt que de celui de Paris. D'où la priorité au nom.
    """
    voisines = [(communes_db.normalize(c["nom"]), c)
                for c in communes_db.communes_proches(lat, lon, _RAYON_NOM_KM)]
    for ville in villes:
        # « Paris - 16ème arrondissement », « Marseille - Les Goudes » : la commune est avant le tiret.
        for nom in dict.fromkeys((ville, re.split(r"\s+-\s+", ville)[0])):
            cle = communes_db.normalize(nom)
            exacte = next((c for n, c in voisines if n == cle), None)
            # Communes fusionnées : « Le Chesnay » est devenue « Le Chesnay-Rocquencourt ».
            fusionnee = next((c for n, c in voisines if n.startswith(cle + " ")), None)
            if exacte or fusionnee:
                return exacte or fusionnee
    return next((c for _n, c in voisines if c["distance_km"] <= _RAYON_COMMUNE_KM), None)


def _evenement(enregistrement: ET.Element, maintenant: datetime) -> tuple[int, datetime, str, dict[str, Any]] | None:
    """(gravité, date, clé de dédoublonnage, événement), ou None si l'enregistrement
    n'est ni en cours ni digne d'être publié."""
    identifiant = (enregistrement.get("id") or "").strip()
    if not identifiant:
        return None
    if _valeur(enregistrement, "validityStatus") == "suspended":
        return None
    if _valeur(enregistrement, "probabilityOfOccurrence") == "riskOf":
        return None
    periode = enregistrement.find(".//{*}validityTimeSpecification")
    debut = date_utc(periode.findtext("{*}overallStartTime")) if periode is not None else None
    fin = date_utc(periode.findtext("{*}overallEndTime")) if periode is not None else None
    if (debut and debut > maintenant) or (fin and fin < maintenant):
        return None  # à venir, ou échu

    commentaires = _commentaires(enregistrement)
    description = " ".join(t for t in commentaires.get("description", []) if not _REMPLISSAGE.match(t))
    precisions = [t for t in commentaires.get("locationDescriptor", [])
                  if not _ORGANISATION.match(t) and not _REMPLISSAGE.match(t)]
    qualification = _qualifier(_type(enregistrement), enregistrement, description, " ".join(precisions))
    if qualification is None:
        return None
    libelle, gravite = qualification

    route, villes = _route(enregistrement), _noms(enregistrement, "townName")
    titre = _titre(libelle, route, villes)
    resume = couper(" ".join(_phrase(t) for t in [description, *precisions] if t), 400, prefer_sentence=True)

    item: dict[str, Any] = {
        "source": "bison_fute",
        "source_url": f"{_HOMEPAGE}#{hashlib.sha1(identifiant.encode('utf-8')).hexdigest()[:16]}",
        "titre": titre,
        "auteur": "Bison Futé",
        "date_publication": (debut or date_utc(_valeur(enregistrement, "situationRecordCreationTime")) or maintenant).isoformat(),
        "date_evenement": None,
        "categorie": "transport",
        "gravite": gravite,
        "lieu_nom": villes[0] if villes else None,
        "lieu_code_insee": None,
        "lieu_niveau": "national",
        "resume_ia": resume or None,
        "skip_extraction": True,
    }
    point = _coordonnees(enregistrement)
    if point:
        commune = _commune(point[0], point[1], villes)
        item.update({
            "lieu_lat": point[0],
            "lieu_lon": point[1],
            "lieu_confiance_geo": 0.95,
            "lieu_niveau": "commune",
            "lieu_code_insee": commune["code_insee"] if commune else None,
            "lieu_nom": item["lieu_nom"] or (commune["nom"] if commune else None),
            # Les coordonnées sont celles de la source : inutile de géocoder le nom.
            "skip_geocoding": True,
        })
    cle = "|".join([libelle, route, *villes]).lower()
    return gravite, date_utc(item["date_publication"]) or maintenant, cle, item


def _verifier_schema(racine: ET.Element, enregistrements: list[ET.Element]) -> None:
    """Lève SourceUnavailable si le document n'a pas la forme d'une publication DATEX II.

    Deux dérives silencieuses effaceraient les événements en cours (le
    connecteur est en replace_on_ingest, où « aucun événement » signifie
    « retour au calme ») : un document qui n'est pas du DATEX II, et un flux dont
    les types d'enregistrement ont changé de nom.
    """
    if racine.find(".//{*}payloadPublication") is None:
        raise SourceUnavailable("Bison Futé : le document reçu n'est pas une publication DATEX II")
    if len(enregistrements) >= _SEUIL_SCHEMA and not any(_type(e) in _TYPES_CONNUS for e in enregistrements):
        raise SourceUnavailable(
            f"Bison Futé : aucun des {len(enregistrements)} enregistrements n'a un type connu (schéma modifié ?)"
        )


def parse_evenements(contenu: bytes, maintenant: datetime | None = None) -> list[dict[str, Any]]:
    """Événements routiers en cours d'un flux DATEX II du réseau routier national.

    Lève SourceUnavailable si ``contenu`` n'est pas un flux exploitable. Une
    liste vide signifie « flux valide, rien à signaler » : un vrai calme.
    """
    maintenant = maintenant or datetime.now(timezone.utc)
    racine = lire_xml(contenu, "Bison Futé")
    enregistrements = racine.findall(".//{*}situationRecord")
    _verifier_schema(racine, enregistrements)

    candidats: list[tuple[int, datetime, str, dict[str, Any]]] = []
    for enregistrement in enregistrements:
        try:
            trouve = _evenement(enregistrement, maintenant)
        except Exception as exc:  # un enregistrement illisible ne doit pas coûter les autres
            logger.warning("Enregistrement Bison Futé ignoré (%s) : %s", enregistrement.get("id", "?"), exc)
            continue
        if trouve:
            candidats.append(trouve)

    # Gravité décroissante, puis plus récent d'abord. Deux enregistrements du même
    # libellé, sur la même route, dans les mêmes communes, sont un seul événement
    # (une fermeture hivernale est publiée sous deux types) : le premier est gardé.
    candidats.sort(key=lambda c: (c[0], c[1]), reverse=True)
    vus: set[str] = set()
    evenements: list[dict[str, Any]] = []
    for _gravite, _date, cle, evt in candidats:
        if cle in vus:
            continue
        vus.add(cle)
        evenements.append(evt)
    return evenements[:_MAX_EVENEMENTS]


class BisonFuteConnector(BaseConnector):
    @property
    def name(self) -> str:
        return "bison_fute"

    @property
    def replace_on_ingest(self) -> bool:
        return True

    async def fetch(self) -> list[dict[str, Any]]:
        try:
            async with httpx.AsyncClient(
                timeout=60.0, headers={"User-Agent": UA, "Accept": "application/xml"}, follow_redirects=True
            ) as client:
                resp = await client.get(_URL)
        except Exception as exc:
            raise SourceUnavailable(f"Bison Futé : flux DATEX II injoignable ({type(exc).__name__}: {exc})") from exc
        if resp.status_code != 200:
            raise SourceUnavailable(f"Bison Futé : flux DATEX II en erreur HTTP {resp.status_code}")

        # Lever plutôt que renvoyer [] : en replace_on_ingest, le vide effacerait
        # les événements en cours (cf. base.SourceUnavailable).
        evenements = parse_evenements(resp.content)
        self._logger.info("Bison Futé : %d événement(s) routier(s) en cours", len(evenements))
        return evenements
