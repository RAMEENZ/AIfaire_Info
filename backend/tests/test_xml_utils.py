"""Garde-fous communs aux connecteurs qui lisent du XML open data (SIRI, DATEX II).

Un flux XML est une entrée externe. Ces tests figent ce qui protège les
connecteurs en replace_on_ingest : une source en panne ou piégée doit lever
SourceUnavailable (les événements en cours sont conservés), jamais renvoyer un
résultat vide (qui les effacerait).
"""
import pytest

from app.connectors.base import SourceUnavailable
from app.connectors.xml_utils import couper, date_utc, lire_xml, texte_brut


# ── lire_xml ────────────────────────────────────────────────────────────────

def test_lire_xml_renvoie_la_racine():
    racine = lire_xml(b"<?xml version='1.0'?><a><b>1</b></a>", "Source")
    assert racine.tag == "a" and racine.findtext("b") == "1"


@pytest.mark.parametrize("contenu", [
    b"",
    b"pas du xml",
    b"<a><b></a>",
    b"<html><body>502 Bad Gateway</body>",
    b"\xff\xfe\x00",
])
def test_lire_xml_illisible_leve_source_indisponible(contenu):
    with pytest.raises(SourceUnavailable, match="Source"):
        lire_xml(contenu, "Source")


def test_lire_xml_refuse_l_expansion_exponentielle_d_entites():
    bombe = (b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY a "aaaaaaaaaa">'
             b'<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]><lolz>&b;</lolz>')
    with pytest.raises(SourceUnavailable, match="DOCTYPE"):
        lire_xml(bombe, "Source")


def test_lire_xml_refuse_les_entites_externes():
    piege = b'<?xml version="1.0"?><!DOCTYPE d [<!ENTITY x SYSTEM "file:///etc/passwd">]><d>&x;</d>'
    with pytest.raises(SourceUnavailable, match="DOCTYPE"):
        lire_xml(piege, "Source")


def test_lire_xml_refuse_une_entity_sans_doctype_explicite_en_tete():
    """La déclaration peut être précédée de commentaires : on cherche dans tout le document."""
    piege = b"<?xml version='1.0'?>" + b"<!-- " + b"x" * 5000 + b" -->" + b"<!DOCTYPE d [<!ENTITY x 'y'>]><d>&x;</d>"
    with pytest.raises(SourceUnavailable):
        lire_xml(piege, "Source")


def test_lire_xml_refuse_une_reponse_trop_volumineuse():
    with pytest.raises(SourceUnavailable, match="volumineuse"):
        lire_xml(b"<a>" + b"x" * 200 + b"</a>", "Source", taille_max=100)


def test_lire_xml_accepte_un_flux_de_la_taille_attendue():
    contenu = b"<a>" + b"<b/>" * 500_000 + b"</a>"  # 2 Mo : l'ordre de grandeur des flux réels
    assert len(lire_xml(contenu, "Source")) == 500_000


# ── date_utc ────────────────────────────────────────────────────────────────

def test_date_utc_convertit_le_decalage_au_lieu_de_le_tronquer():
    assert date_utc("2026-12-09T10:00:00+01:00").isoformat() == "2026-12-09T09:00:00+00:00"
    assert date_utc("2026-12-09T08:30:00Z").isoformat() == "2026-12-09T08:30:00+00:00"
    assert date_utc("2026-12-09T08:30:00.123+00:00").isoformat() == "2026-12-09T08:30:00.123000+00:00"


def test_date_utc_sans_fuseau_vaut_utc():
    assert date_utc("2026-12-09T08:30:00").isoformat() == "2026-12-09T08:30:00+00:00"


@pytest.mark.parametrize("valeur", [None, "", "pas une date", "2026-13-45T99:00:00"])
def test_date_utc_illisible_vaut_none(valeur):
    assert date_utc(valeur) is None


# ── texte_brut ──────────────────────────────────────────────────────────────

def test_texte_brut_retire_les_balises_et_decode_les_entites():
    assert texte_brut("<p>Le train &amp; le car</p><p>arrivent <a href='x'>ici</a></p>") == "Le train & le car arrivent ici"


def test_texte_brut_ne_laisse_pas_ressortir_un_balisage_doublement_encode():
    assert "<" not in texte_brut("&lt;script&gt;alert(1)&lt;/script&gt;Info")
    assert texte_brut("&lt;b&gt;gras&lt;/b&gt;") == "gras"


def test_texte_brut_retire_pictogrammes_et_espaces():
    assert texte_brut("⚠️ Travaux 🚧  ligne\n 45 \t") == "Travaux ligne 45"


@pytest.mark.parametrize("valeur", [None, "", "   "])
def test_texte_brut_vide(valeur):
    assert texte_brut(valeur) == ""


def test_texte_brut_garde_les_accents_et_les_apostrophes():
    assert texte_brut("L’arrêt « Chadenet » est déporté à l'arrêt liO") == "L’arrêt « Chadenet » est déporté à l'arrêt liO"


# ── couper ──────────────────────────────────────────────────────────────────

def test_couper_ne_coupe_pas_un_mot():
    texte = "Le trafic est interrompu entre Brive et Cahors jusqu'au mardi 22 décembre"
    coupe = couper(texte, 40)
    base = coupe[:-1]
    assert coupe.endswith("…") and len(coupe) <= 41
    assert texte.startswith(base), "le texte tronqué doit être un préfixe de l'original"
    assert texte[len(base)] == " ", "la coupe doit tomber juste avant un espace, jamais au milieu d'un mot"
