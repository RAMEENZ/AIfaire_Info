"""Lieux extraits des articles : commune précise, homonymes, chapô.

Règle de fond : un point sur la carte vient d'un lieu que l'ARTICLE nomme
(titre, chapô, contenu lu par le modèle, URL). Le flux qui publie l'article sert
seulement à choisir entre des communes homonymes ; il ne fournit jamais un lieu
à lui seul.
"""
import pytest

from app import communes_db
from app.connectors.presse_feeds import RSS_FEEDS
from app.pipeline import extractor
from app.pipeline.extractor import maybe_extract
from app.pipeline.lieu_flux import departements_du_flux

FLUX_93 = "Le Parisien : Seine-Saint-Denis"
FLUX_BRETON = next(f["name"] for f in RSS_FEEDS if f.get("region") == "Bretagne")
FLUX_OCCITAN = next(f["name"] for f in RSS_FEEDS if f.get("region") == "Occitanie")
FLUX_NATIONAL = next(f["name"] for f in RSS_FEEDS if not f.get("region"))


# ── Départements d'un flux ──────────────────────────────────────────────────

def test_un_flux_regional_donne_les_departements_de_sa_region():
    assert "93" in departements_du_flux(FLUX_93)
    assert set(departements_du_flux(FLUX_BRETON)) == {"22", "29", "35", "56"}


def test_un_flux_national_ou_inconnu_ne_donne_rien():
    assert departements_du_flux(FLUX_NATIONAL) == ()
    assert departements_du_flux("Flux inexistant") == ()
    assert departements_du_flux(None) == ()


@pytest.mark.parametrize("region", sorted({f["region"] for f in RSS_FEEDS if f.get("region")}))
def test_chaque_region_des_flux_est_reconnue(region):
    """Une région mal orthographiée dans la liste des flux priverait tous ses
    articles de la levée d'homonymie, sans erreur visible."""
    nom = next(f["name"] for f in RSS_FEEDS if f.get("region") == region)
    assert departements_du_flux(nom)


# ── Paris, Lyon, Marseille ──────────────────────────────────────────────────

@pytest.mark.parametrize("titre,insee", [
    ("Grève des éboueurs à Lyon : les poubelles s'entassent", "69123"),
    ("Marseille : un immeuble évacué en urgence", "13055"),
    ("Paris : la Seine en crue, les quais fermés", "75056"),
])
def test_les_villes_a_arrondissements_sont_reconnues_dans_un_titre(titre, insee):
    """La table leur donnait 0 habitant (une ligne par arrondissement) : elles
    tombaient sous le seuil de 3 000 et commune_from_text les ignorait."""
    assert communes_db.commune_from_text(titre)["code_insee"] == insee


# ── Homonymes ───────────────────────────────────────────────────────────────

def test_sans_indice_l_homonyme_le_plus_peuple_reste_la_regle():
    assert communes_db.lookup_commune("Saint-Denis")["code_insee"] == "97411"


def test_le_flux_regional_designe_l_homonyme_de_sa_region():
    depts = departements_du_flux(FLUX_93)
    assert communes_db.lookup_commune("Saint-Denis", depts)["code_insee"] == "93066"
    assert communes_db.commune_from_text(
        "Saint-Denis : la piscine olympique rouvre", depts
    )["code_insee"] == "93066"


def test_un_nom_absent_de_la_region_garde_sa_resolution_habituelle():
    """L'indice du flux départage des homonymes ; il n'interdit pas à un
    journal régional de parler d'une ville d'ailleurs."""
    depts = departements_du_flux(FLUX_BRETON)
    assert communes_db.lookup_commune("Lyon", depts)["code_insee"] == "69123"


# ── Chapô limité à la région du flux ────────────────────────────────────────

def test_le_chapo_ne_retient_qu_une_commune_de_la_region():
    chapo = "À Lannion, les élus ont adopté le budget lundi soir."
    bretagne = departements_du_flux(FLUX_BRETON)
    occitanie = departements_du_flux(FLUX_OCCITAN)
    assert communes_db.commune_from_text(
        chapo, bretagne, seulement_ces_departements=True
    )["code_insee"] == "22113"
    assert communes_db.commune_from_text(chapo, occitanie, seulement_ces_departements=True) is None
    assert communes_db.commune_from_text(chapo, (), seulement_ces_departements=True) is None


def test_le_chapo_garde_le_seuil_de_population_et_la_liste_noire():
    bretagne = departements_du_flux(FLUX_BRETON)
    # Locquirec (29), environ 1 500 habitants : sous le seuil de 3 000, comme
    # dans un titre — la région du flux ne relâche pas ce garde-fou.
    assert communes_db.lookup_commune("Locquirec", bretagne)
    assert communes_db.commune_from_text(
        "Sortie en mer au large de Locquirec ce week-end.", bretagne, seulement_ces_departements=True
    ) is None
    assert communes_db.commune_from_text(
        "Le Port de commerce rouvre.", bretagne, seulement_ces_departements=True
    ) is None


# ── Bout en bout : maybe_extract ────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _hors_reseau(monkeypatch):
    async def fake_geocode(lieu):
        return {"lat": None, "lon": None, "code_insee": None,
                "niveau": "national", "confiance_geo": 0.0}
    monkeypatch.setattr(extractor, "geocode", fake_geocode)
    monkeypatch.setattr(extractor.settings, "OLLAMA_BASE_URL", "")
    monkeypatch.setattr(extractor.settings, "MISTRAL_API_KEY", "")
    extractor._extract_cache.clear()
    yield
    extractor._extract_cache.clear()


async def _extraire(monkeypatch, *, lieu_nom, lieu_type, auteur, titre="Un fait local",
                    description=""):
    async def fake_extract(titre, description=None, full_text=None):
        return {"categorie": "politique", "gravite": 0, "lieu_nom": lieu_nom,
                "lieu_type": lieu_type, "resume_ia": "Un résumé.", "tags": []}
    monkeypatch.setattr(extractor, "extract_article", fake_extract)
    return await maybe_extract({
        "source": "presse_rss", "titre": titre, "description": description,
        "auteur": auteur, "source_url": "https://exemple.fr/article",
    })


async def test_la_commune_du_modele_est_prise_dans_la_region_du_flux(monkeypatch):
    out = await _extraire(monkeypatch, lieu_nom="Saint-Denis", lieu_type="commune", auteur=FLUX_93)
    assert out["lieu_code_insee"] == "93066"
    assert out["lieu_niveau"] == "commune"


async def test_la_commune_nommee_dans_le_chapo_est_retenue(monkeypatch):
    """Titre muet, chapô explicite, modèle qui a raté le lieu (nom inconnu) :
    la commune du chapô, dans la région du flux, place l'article."""
    out = await _extraire(
        monkeypatch, lieu_nom="Locodole", lieu_type="commune", auteur=FLUX_BRETON,
        titre="Le conseil municipal vote le budget",
        description="<p>À Lannion, les élus ont adopté le budget lundi soir.</p>",
    )
    assert out["lieu_code_insee"] == "22113"
    assert out["lieu_confiance_geo"] == 0.7


async def test_un_flux_national_ne_tire_rien_du_chapo(monkeypatch):
    out = await _extraire(
        monkeypatch, lieu_nom="Locodole", lieu_type="commune", auteur=FLUX_NATIONAL,
        titre="Le conseil municipal vote le budget",
        description="À Lannion, les élus ont adopté le budget lundi soir.",
    )
    assert out["lieu_nom"] == "national"


async def test_le_verdict_national_du_modele_n_est_pas_contredit_par_le_chapo(monkeypatch):
    out = await _extraire(
        monkeypatch, lieu_nom="national", lieu_type="national", auteur=FLUX_BRETON,
        description="À Lannion, une manifestation contre la réforme nationale.",
    )
    assert out["lieu_nom"] == "national"


async def test_sans_lieu_nomme_l_article_reste_hors_carte(monkeypatch):
    """Le flux ne fournit jamais un lieu que l'article ne nomme pas : pas de
    point sur la ville ou la région du journal."""
    flux_de_ville = next(f["name"] for f in RSS_FEEDS if f["name"] == "Actu.fr : Dijon")
    out = await _extraire(
        monkeypatch, lieu_nom="national", lieu_type="", auteur=flux_de_ville,
        titre="Le conseil municipal vote le budget",
        description="Les élus ont adopté le budget lundi soir.",
    )
    assert out["lieu_nom"] == "national"
    assert not out.get("lieu_lat")
