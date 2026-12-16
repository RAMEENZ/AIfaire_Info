"""Outils communs aux connecteurs qui lisent du XML open data (SIRI, DATEX II).

Les garde-fous de lecture sont ici, une seule fois : un flux XML est une entrée
externe, et chaque connecteur en replace_on_ingest doit distinguer « source en
panne » (SourceUnavailable : les événements en cours sont conservés) de « rien à
signaler » (liste vide : ils sont effacés).
"""
import html
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any

from app.connectors.base import SourceUnavailable

# Les flux open data pèsent 3 Mo environ. Au-delà, ce n'est plus le flux attendu
# (page d'erreur, redirection, réponse piégée).
TAILLE_MAX_XML = 25 * 1024 * 1024

_BALISES = re.compile(r"<[^>]*>")
# Pictogrammes (⚠️ 🚧 🔴 📍) que certains émetteurs glissent dans leurs textes.
_PICTOGRAMMES = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\ufe0f\u200d\u20e3]")


def lire_xml(contenu: bytes, source: str, taille_max: int = TAILLE_MAX_XML) -> ET.Element:
    """Racine d'un document XML reçu d'une source externe.

    Lève SourceUnavailable (message préfixé par ``source``) si le document est
    trop gros, déclare un DOCTYPE ou une ENTITY, ou n'est pas du XML. Aucun
    flux open data de ce projet n'a de DOCTYPE : le refuser écarte d'emblée les
    attaques par entités (expansion exponentielle, entités externes).
    """
    if len(contenu) > taille_max:
        raise SourceUnavailable(f"{source} : réponse de {len(contenu) // 1_000_000} Mo, trop volumineuse")
    if b"<!DOCTYPE" in contenu or b"<!ENTITY" in contenu:
        raise SourceUnavailable(f"{source} : flux XML refusé (déclaration DOCTYPE ou ENTITY)")
    try:
        return ET.fromstring(contenu)
    except ET.ParseError as exc:
        raise SourceUnavailable(f"{source} : flux XML illisible ({exc})") from exc


def date_utc(value: Any) -> datetime | None:
    """Date ISO 8601 → datetime en UTC ; sans fuseau, supposée en UTC.

    None si la valeur est vide ou illisible. Le décalage est CONVERTI, pas
    tronqué : « 10:00+01:00 » vaut 09:00 UTC.
    """
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def texte_brut(brut: str | None) -> str:
    """Texte d'un champ XML : balises HTML retirées, entités décodées,
    pictogrammes et espaces superflus supprimés."""
    if not brut:
        return ""
    # Les balises sont retirées avant ET après le décodage des entités : un
    # « &lt;b&gt; » doublement encodé ne doit pas ressortir en balise.
    texte = _BALISES.sub(" ", html.unescape(_BALISES.sub(" ", brut)))
    return " ".join(_PICTOGRAMMES.sub("", texte).split())


def couper(texte: str, limite: int, **options: Any) -> str:
    """Tronque sans couper un mot (voir pipeline.sanitize.truncate_clean)."""
    # Import local : app.pipeline importe les connecteurs (cycle sinon), comme
    # presse_rss le fait pour is_commercial.
    from app.pipeline.sanitize import truncate_clean
    return truncate_clean(texte, limite, **options)
