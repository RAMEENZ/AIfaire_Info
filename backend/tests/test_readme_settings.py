"""Le tableau « Variables d'environnement backend » du README suit config.py.

Le README a annoncé `mistral-small-latest` comme modèle par défaut pendant
près de deux mois après la bascule du code sur `open-mistral-nemo` (commit du
17/10/2026) — alors même que ce modèle était sorti du palier gratuit et que
c'était la cause de la panne du 03/09. Le tableau omettait aussi dix réglages
que `Settings` expose. Même remède que pour `.env.example` (test_config.py) :
une dérive fait échouer la CI au lieu d'attendre qu'un lecteur la découvre.
"""
import re
from pathlib import Path

import pytest

from app.config import Settings

_README = Path(__file__).resolve().parents[2] / "README.md"

# Lignes du tableau : | `NOM` | défaut | description |
_ROW = re.compile(r"^\| `([A-Z][A-Z0-9_]*)` \| (.+?) \| .*\|$", re.M)

# Documentées dans le tableau sans être des réglages de Settings, ou dont le
# défaut est volontairement abrégé dans le README.
_NOT_SETTINGS = {"GIT_SHA"}          # lue par main.py dans l'environnement
_ABBREVIATED = {"DATABASE_URL"}       # `postgresql+asyncpg://...` : pas de mot de passe dans la doc


def _readme_rows() -> dict[str, str]:
    if not _README.exists():
        pytest.skip("README.md absent (contexte de build sans la racine du dépôt)")
    section = _README.read_text(encoding="utf-8").split("### Variables d'environnement backend", 1)
    assert len(section) == 2, "section « Variables d'environnement backend » introuvable"
    body = section[1].split("\n## ", 1)[0]
    return dict(_ROW.findall(body))


def _as_readme(value: object) -> str:
    """Rend une valeur par défaut comme le README l'écrit."""
    if value == "":
        return "_(vide)_"
    if isinstance(value, bool):
        return f"`{str(value).lower()}`"
    return f"`{value}`"


def test_chaque_ligne_du_readme_est_un_reglage():
    inconnues = set(_readme_rows()) - set(Settings.model_fields) - _NOT_SETTINGS
    assert not inconnues, f"variables documentées qui ne sont pas des réglages : {sorted(inconnues)}"


def test_chaque_reglage_est_documente():
    absents = set(Settings.model_fields) - set(_readme_rows())
    assert not absents, f"réglages absents du tableau du README : {sorted(absents)}"


def test_les_defauts_du_readme_sont_ceux_du_code():
    rows = _readme_rows()
    ecarts = {
        name: (rows[name], _as_readme(field.default))
        for name, field in Settings.model_fields.items()
        if name in rows and name not in _ABBREVIATED
        and rows[name] != _as_readme(field.default)
    }
    assert not ecarts, f"défauts divergents (README, code) : {ecarts}"
