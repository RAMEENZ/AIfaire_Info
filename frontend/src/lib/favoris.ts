"use client";

import { ecrireStockage, lireStockage } from "./stockage";
import type { Event } from "./types";

const CLE = "faire-info-favoris";
const MAX_FAVORIS = 100;

export interface Favori {
  id: string;
  titre: string;
  categorie: string;
  gravite: number;
  lieu_nom: string | null;
  source_url: string;
  date_publication: string;
  added_at: string;
}

function fromEvent(e: Event): Favori {
  return {
    id: e.id,
    titre: e.titre,
    categorie: e.categorie,
    gravite: e.gravite,
    lieu_nom: e.lieu_nom,
    source_url: e.source_url,
    date_publication: e.date_publication,
    added_at: new Date().toISOString(),
  };
}

export function lireFavoris(): Favori[] {
  const brut = lireStockage(CLE);
  if (!brut) return [];
  try {
    const parsed = JSON.parse(brut) as Favori[];
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export function estFavori(id: string): boolean {
  return lireFavoris().some((f) => f.id === id);
}

export function ajouterFavori(e: Event): boolean {
  const favoris = lireFavoris();
  if (favoris.some((f) => f.id === e.id)) return false;
  favoris.unshift(fromEvent(e));
  if (favoris.length > MAX_FAVORIS) favoris.length = MAX_FAVORIS;
  ecrireStockage(CLE, JSON.stringify(favoris));
  return true;
}

export function retirerFavori(id: string): void {
  const favoris = lireFavoris().filter((f) => f.id !== id);
  ecrireStockage(CLE, JSON.stringify(favoris));
}

export function basculerFavori(e: Event): boolean {
  if (estFavori(e.id)) {
    retirerFavori(e.id);
    return false;
  }
  return ajouterFavori(e);
}
