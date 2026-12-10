import { describe, expect, it, beforeEach } from "vitest";
import { ajouterFavori, estFavori, lireFavoris, retirerFavori, basculerFavori } from "./favoris";
import type { Event } from "./types";

function ev(id: string): Event {
  return {
    id,
    source: "presse_rss",
    source_url: `https://example.fr/${id}`,
    titre: `Titre ${id}`,
    auteur: null,
    date_publication: "2026-12-09T10:00:00Z",
    date_evenement: null,
    categorie: "actualite",
    gravite: 1,
    lieu_nom: "Paris",
    lieu_code_insee: "75056",
    lieu_lat: 48.85,
    lieu_lon: 2.35,
    lieu_niveau: "commune",
    lieu_confiance_geo: 0.9,
    resume_ia: null,
    tags: [],
    cluster_id: null,
    score_confiance: 1,
    created_at: "2026-12-09T10:00:00Z",
  } as Event;
}

describe("favoris", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it("ajoute et retrouve un favori", () => {
    expect(estFavori("a")).toBe(false);
    expect(ajouterFavori(ev("a"))).toBe(true);
    expect(estFavori("a")).toBe(true);
    const f = lireFavoris();
    expect(f).toHaveLength(1);
    expect(f[0].titre).toBe("Titre a");
  });

  it("ne duplique pas un favori existant", () => {
    ajouterFavori(ev("a"));
    expect(ajouterFavori(ev("a"))).toBe(false);
    expect(lireFavoris()).toHaveLength(1);
  });

  it("retire un favori", () => {
    ajouterFavori(ev("a"));
    retirerFavori("a");
    expect(estFavori("a")).toBe(false);
  });

  it("bascule : ajoute puis retire", () => {
    expect(basculerFavori(ev("a"))).toBe(true);
    expect(estFavori("a")).toBe(true);
    expect(basculerFavori(ev("a"))).toBe(false);
    expect(estFavori("a")).toBe(false);
  });

  it("garde les plus récents en tête", () => {
    ajouterFavori(ev("a"));
    ajouterFavori(ev("b"));
    expect(lireFavoris().map((f) => f.id)).toEqual(["b", "a"]);
  });
});
