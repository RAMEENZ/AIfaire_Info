import { describe, expect, it } from "vitest";
import { evenementsEnCSV } from "./exportCsv";
import { Event } from "./types";

const base = {
  id: "1",
  titre: "Crue de la Loire",
  source: "vigicrues",
  auteur: null,
  categorie: "crue",
  gravite: 2,
  lieu_nom: "Orléans",
  lieu_niveau: "commune",
  lieu_lat: 47.9,
  lieu_lon: 1.9,
  date_publication: "2026-12-09T10:00:00Z",
  source_url: "https://example.com/a",
  resume_ia: null,
} as unknown as Event;

describe("evenementsEnCSV", () => {
  it("en-tête puis une ligne par événement", () => {
    const lignes = evenementsEnCSV([base]).split("\n");
    expect(lignes[0]).toBe(
      "id,titre,source,auteur,categorie,gravite,lieu_nom,lieu_niveau,lieu_lat,lieu_lon,date_publication,source_url,resume_ia"
    );
    expect(lignes[1]).toBe(
      '1,"Crue de la Loire","vigicrues","","crue",2,"Orléans","commune",47.9,1.9,2026-12-09T10:00:00Z,"https://example.com/a",""'
    );
  });

  it("double les guillemets d'un titre", () => {
    const csv = evenementsEnCSV([{ ...base, titre: 'Le « plan "grand froid" » activé' }]);
    expect(csv).toContain('"Le « plan ""grand froid"" » activé"');
  });

  it("neutralise une formule de tableur en tête de champ", () => {
    const csv = evenementsEnCSV([{ ...base, titre: "=HYPERLINK(\"http://x\")" }]);
    expect(csv).toContain(`"'=HYPERLINK(""http://x"")"`);
  });

  it("coordonnées absentes : champs vides, pas « null »", () => {
    const csv = evenementsEnCSV([{ ...base, lieu_lat: null, lieu_lon: null } as unknown as Event]);
    expect(csv.split("\n")[1]).toContain('"commune",,,2026');
  });
});
