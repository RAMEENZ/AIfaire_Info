import { describe, expect, it } from "vitest";
import {
  concerneLeDepartement,
  DEPT_CODE_TO_NAME,
  deptCodeFromInsee,
  deptDeLEvenement,
  REGION_DU_DEPARTEMENT,
} from "./departments";

describe("deptCodeFromInsee", () => {
  it("extrait un département métropolitain", () => {
    expect(deptCodeFromInsee("75056")).toBe("75"); // Paris
    expect(deptCodeFromInsee("13055")).toBe("13"); // Marseille
  });

  it("gère la Corse (2A / 2B)", () => {
    expect(deptCodeFromInsee("2A004")).toBe("2A");
    expect(deptCodeFromInsee("2B033")).toBe("2B");
  });

  it("gère les DOM sur 3 chiffres (97x)", () => {
    expect(deptCodeFromInsee("97124")).toBe("971"); // Guadeloupe
    expect(deptCodeFromInsee("97411")).toBe("974"); // La Réunion
  });

  it("gère les COM du Pacifique sur 3 chiffres (98x)", () => {
    expect(deptCodeFromInsee("98818")).toBe("988"); // Nouvelle-Calédonie
    expect(deptCodeFromInsee("98735")).toBe("987"); // Polynésie
  });

  it("retourne null pour une entrée absente/invalide", () => {
    expect(deptCodeFromInsee(null)).toBeNull();
    expect(deptCodeFromInsee("")).toBeNull();
    expect(deptCodeFromInsee("X")).toBeNull();
  });
});


describe("rattachement à un département", () => {
  const occitanie = { lieu_code_insee: "76", lieu_niveau: "region" };
  const rouen = { lieu_code_insee: "76540", lieu_niveau: "commune" };

  it("chaque département connaît sa région", () => {
    expect(Object.keys(DEPT_CODE_TO_NAME).filter((d) => !REGION_DU_DEPARTEMENT[d])).toEqual([]);
  });

  it("un régional suit sa région, pas le département de même numéro", () => {
    // Occitanie porte le code région « 76 » : la Haute-Garonne, pas la Seine-Maritime.
    expect(concerneLeDepartement(occitanie, "31")).toBe(true);
    expect(concerneLeDepartement(occitanie, "76")).toBe(false);
    expect(concerneLeDepartement(rouen, "76")).toBe(true);
    expect(concerneLeDepartement({ lieu_code_insee: "94", lieu_niveau: "region" }, "2a")).toBe(true);
    expect(concerneLeDepartement({ lieu_code_insee: "971", lieu_niveau: "region" }, "971")).toBe(true);
    expect(concerneLeDepartement({ lieu_code_insee: null, lieu_niveau: "national" }, "31")).toBe(false);
  });

  it("un régional métropolitain ne colore aucun département", () => {
    expect(deptDeLEvenement(occitanie)).toBeNull();
    expect(deptDeLEvenement(rouen)).toBe("76");
    expect(deptDeLEvenement({ lieu_code_insee: "974", lieu_niveau: "region" })).toBe("974");
  });
});
