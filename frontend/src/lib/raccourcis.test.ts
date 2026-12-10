import { afterEach, describe, expect, it } from "vitest";

import { definirRaccourcisActifs, frappeDansUnChamp, raccourcisActifs } from "./raccourcis";

describe("raccourcis à une touche", () => {
  afterEach(() => {
    window.localStorage.clear();
    document.body.innerHTML = "";
  });

  it("sont actifs par défaut", () => {
    expect(raccourcisActifs()).toBe(true);
  });

  it("peuvent être coupés puis rétablis, et le choix est mémorisé", () => {
    definirRaccourcisActifs(false);
    expect(raccourcisActifs()).toBe(false);
    expect(window.localStorage.getItem("faire-info-raccourcis")).toBe("0");
    definirRaccourcisActifs(true);
    expect(raccourcisActifs()).toBe(true);
  });

  it("ne s'appliquent pas pendant la saisie dans un champ", () => {
    expect(frappeDansUnChamp()).toBe(false);
    for (const tag of ["input", "textarea", "select"]) {
      const el = document.createElement(tag);
      document.body.appendChild(el);
      el.focus();
      expect(frappeDansUnChamp()).toBe(true);
      el.remove();
    }
  });
});
