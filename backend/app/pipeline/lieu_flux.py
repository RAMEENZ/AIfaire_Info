"""Départements couverts par un flux de presse régional.

Sert uniquement à LEVER LES HOMONYMES d'un lieu que l'article nomme lui-même.
« Saint-Denis » désignait toujours la commune la plus peuplée, celle de La
Réunion : un article du « Parisien : Seine-Saint-Denis » atterrissait à
9 000 km. Le flux dit où chercher d'abord.

Le flux ne fournit jamais de lieu à lui seul : un article qui ne nomme aucun
lieu reste hors carte, plutôt que d'être planté sur la ville ou la région de
son journal.
"""
from functools import lru_cache
from typing import Any

from app.departements import REGION_DU_DEPARTEMENT


@lru_cache(maxsize=1)
def _flux_par_nom() -> dict[str, dict[str, Any]]:
    from app.connectors.presse_feeds import RSS_FEEDS
    return {f["name"]: f for f in RSS_FEEDS}


@lru_cache(maxsize=4096)
def departements_du_flux(nom_flux: str | None) -> tuple[str, ...]:
    """Départements de la région d'un flux ; vide pour un flux national ou inconnu."""
    from app.pipeline.geocoder import DOM_TOM_COORDS, REGION_COORDS

    cfg = _flux_par_nom().get(nom_flux or "")
    if not cfg or not cfg.get("region"):
        return ()
    nom_region = cfg["region"].lower()
    rec = REGION_COORDS.get(nom_region) or DOM_TOM_COORDS.get(nom_region)
    if not rec:
        return ()
    return tuple(d for d, r in REGION_DU_DEPARTEMENT.items() if r == rec["code_insee"])
