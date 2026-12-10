import { expect, test } from "@playwright/test";
import { mockApi } from "./fixtures";

/**
 * Les panneaux ouverts depuis l'en-tête doivent passer AU-DESSUS de la carte.
 * Les calques Leaflet (z-index 400 à 1000) recouvraient le panneau
 * « Alertes » : départements, marqueurs et recherche de ville en captaient
 * les clics. On vérifie, sur une grille couvrant tout le panneau, que
 * l'élément sous le pointeur appartient bien au panneau.
 */
test("le panneau Alertes passe au-dessus de la carte", async ({ page }) => {
  await mockApi(page, { total: 5 });
  await page.goto("/");
  await expect(page.locator("article").first()).toBeVisible();
  await expect(page.locator(".leaflet-container").first()).toBeVisible();

  await page.getByRole("button", { name: "Alertes", exact: true }).click();
  const panneau = page.getByRole("dialog", { name: "Réglages des alertes" });
  await expect(panneau).toBeVisible();

  const recouverts = await panneau.evaluate((el) => {
    const r = el.getBoundingClientRect();
    const fautifs: string[] = [];
    for (let i = 1; i < 6; i++) {
      for (let j = 1; j < 10; j++) {
        const x = r.left + (r.width * i) / 6;
        const y = r.top + (r.height * j) / 10;
        const dessus = document.elementFromPoint(x, y);
        if (dessus && !el.contains(dessus)) {
          fautifs.push(`${Math.round(x)},${Math.round(y)} ${dessus.tagName}.${dessus.getAttribute("class") ?? ""}`);
        }
      }
    }
    return fautifs;
  });
  expect(recouverts).toEqual([]);

  // Et un vrai clic aboutit, y compris sur une case située au-dessus de la carte.
  const calvados = page.getByRole("checkbox", { name: /Calvados/ });
  await calvados.click({ timeout: 3000 });
  await expect(calvados).toBeChecked();
});
