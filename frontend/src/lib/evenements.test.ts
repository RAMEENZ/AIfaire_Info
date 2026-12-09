import { describe, expect, it } from "vitest";
import {
  avecEvenementsDuDepartement,
  compterParCategorie,
  evenementsDuDepartement,
  evenementsDuFil,
  evenementsNationaux,
  fusionnerDirect,
  marqueursCarte,
  publicationLaPlusRecente,
} from "./evenements";
import { Event } from "./types";

function ev(id: string, o: Partial<Event> = {}): Event {
  return {
    id,
    categorie: "actualite",
    gravite: 0,
    date_publication: "2026-12-09T10:00:00Z",
    lieu_lat: 48.39,
    lieu_lon: -4.49,
    lieu_niveau: "commune",
    lieu_code_insee: "29019",
    ...o,
  } as Event;
}

const brest = ev("brest");
const lyon = ev("lyon", { lieu_code_insee: "69123", lieu_lat: 45.76, lieu_lon: 4.84 });
const national = ev("national", { lieu_niveau: "national", lieu_lat: null, lieu_lon: null, lieu_code_insee: null });

describe("fusionnerDirect", () => {
  it("place les arrivées en direct en tête, sans doublon", () => {
    const direct = [ev("neuf"), brest];
    expect(fusionnerDirect([brest, lyon], direct).map((e) => e.id)).toEqual(["neuf", "brest", "lyon"]);
  });

  it("rend la base telle quelle quand le direct n'apporte rien (même référence : pas de re-rendu)", () => {
    const base = [brest];
    expect(fusionnerDirect(base, [])).toBe(base);
    expect(fusionnerDirect(base, [brest])).toBe(base);
  });
});

describe("marqueursCarte", () => {
  it("préfère la source dédiée de la carte au fil paginé", () => {
    expect(marqueursCarte([lyon], [brest, lyon], []).map((e) => e.id)).toEqual(["lyon"]);
  });

  it("à défaut, ne garde du fil que les événements localisés", () => {
    expect(marqueursCarte(undefined, [brest, national], []).map((e) => e.id)).toEqual(["brest"]);
  });

  it("ajoute les arrivées en direct localisées, pas les nationales", () => {
    const neuf = ev("neuf");
    expect(marqueursCarte([lyon], [], [neuf, national, lyon]).map((e) => e.id)).toEqual(["neuf", "lyon"]);
  });
});

describe("filtres départementaux", () => {
  const tous = [brest, lyon, national];

  it("le fil d'un département garde ses événements ET les nationaux", () => {
    expect(evenementsDuFil(tous, "29").map((e) => e.id)).toEqual(["brest", "national"]);
  });

  it("sans département, le fil est complet", () => {
    expect(evenementsDuFil(tous, null)).toBe(tous);
  });

  it("le bandeau du département ne compte que ses propres événements", () => {
    expect(evenementsDuDepartement(tous, "29").map((e) => e.id)).toEqual(["brest"]);
    expect(evenementsDuDepartement(tous, null)).toEqual([]);
  });

  it("un préfixe de code INSEE, pas une sous-chaîne : 29 ne prend pas 2A029", () => {
    const corse = ev("corse", { lieu_code_insee: "2A029" });
    expect(evenementsDuDepartement([corse], "29")).toEqual([]);
  });
});

describe("évènements nationaux, comptes et fraîcheur", () => {
  it("national = niveau national, ou sans coordonnées", () => {
    const sansCoord = ev("sans", { lieu_lat: null, lieu_lon: null });
    expect(evenementsNationaux([brest, national, sansCoord]).map((e) => e.id)).toEqual(["national", "sans"]);
  });

  it("compte par catégorie", () => {
    const crue = ev("crue", { categorie: "crue" });
    expect(compterParCategorie([brest, lyon, crue])).toEqual({ actualite: 2, crue: 1 });
  });

  it("publication la plus récente, ou null sur une liste vide", () => {
    const recent = ev("recent", { date_publication: "2026-12-09T18:00:00Z" });
    expect(publicationLaPlusRecente([brest, recent, lyon])).toBe("2026-12-09T18:00:00Z");
    expect(publicationLaPlusRecente([])).toBeNull();
  });
});

describe("événements régionaux et fil d'un département", () => {
  // Occitanie porte le code région « 76 » — celui de la Seine-Maritime.
  const occitanie = ev("occitanie", { lieu_niveau: "region", lieu_code_insee: "76", lieu_lat: 43.8, lieu_lon: 2.5 });
  const rouen = ev("rouen", { lieu_code_insee: "76540" });
  const toulouse = ev("toulouse", { lieu_code_insee: "31555" });

  it("rattache un régional aux départements de sa région", () => {
    expect(evenementsDuDepartement([occitanie, rouen, toulouse], "31").map((e) => e.id)).toEqual(["occitanie", "toulouse"]);
    expect(evenementsDuDepartement([occitanie, rouen, toulouse], "76").map((e) => e.id)).toEqual(["rouen"]);
    expect(evenementsDuFil([occitanie, rouen, national], "76").map((e) => e.id)).toEqual(["rouen", "national"]);
  });

  it("complète le fil général par les événements du département chargés à part", () => {
    const general = [national, lyon];
    const fil = avecEvenementsDuDepartement(general, [toulouse, occitanie, lyon]);
    expect(fil.map((e) => e.id)).toEqual(["national", "lyon", "toulouse", "occitanie"]);
    expect(evenementsDuFil(fil, "31").map((e) => e.id)).toEqual(["national", "toulouse", "occitanie"]);
  });

  it("rend le fil tel quel sans département (même référence)", () => {
    const general = [national, lyon];
    expect(avecEvenementsDuDepartement(general, undefined)).toBe(general);
    expect(avecEvenementsDuDepartement(general, [lyon])).toBe(general);
  });
});
