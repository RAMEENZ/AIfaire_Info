import { describe, expect, it } from "vitest";

import { codeIntegration, urlIntegration } from "./integration";

describe("code d'intégration", () => {
  it("pointe vers /embed, avec le département s'il y en a un", () => {
    expect(urlIntegration("https://exemple.fr")).toBe("https://exemple.fr/embed");
    expect(urlIntegration("https://exemple.fr", "2A")).toBe("https://exemple.fr/embed?dept=2A");
  });

  it("produit une iframe complète et nommée", () => {
    const code = codeIntegration("https://exemple.fr", "69");
    expect(code).toMatch(/^<iframe src="https:\/\/exemple\.fr\/embed\?dept=69" /);
    expect(code).toContain('title="Carte d\'actualité (ai)Faire Info"');
    expect(code).toContain('loading="lazy"');
    expect(code.endsWith("></iframe>")).toBe(true);
  });
});
