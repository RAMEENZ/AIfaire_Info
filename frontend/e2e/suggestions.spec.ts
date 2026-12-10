import { expect, test } from "@playwright/test";
import { mockApi } from "./fixtures";

/**
 * Autocomplétion de la recherche (combobox ARIA) : utilisable au clavier,
 * ne se rouvre pas après un choix, et Échap ferme la liste avant d'effacer.
 */
test.beforeEach(async ({ page }) => {
  await mockApi(page, { total: 20 });
  // Déclarée après mockApi : Playwright essaie d'abord la route la plus récente.
  await page.route("**/api/search/suggestions**", (route) => {
    const q = new URL(route.request().url()).searchParams.get("q") ?? "";
    const tous = [
      { type: "lieu", label: "Lyon", count: 12 },
      { type: "lieu", label: "Lys-lez-Lannoy", count: 2 },
    ];
    route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        suggestions: tous.filter((s) => s.label.toLowerCase().startsWith(q.toLowerCase())),
      }),
    });
  });
  await page.goto("/");
  await expect(page.locator("article").first()).toBeVisible();
});

test("au clavier : flèche, Entrée, puis la liste reste fermée", async ({ page }) => {
  const champ = page.getByRole("combobox", { name: "Rechercher dans les événements" });
  await champ.fill("Ly");
  const liste = page.getByRole("listbox", { name: "Lieux suggérés" });
  await expect(liste.getByRole("option")).toHaveCount(2);
  await expect(champ).toHaveAttribute("aria-expanded", "true");

  await champ.press("ArrowDown");
  await expect(liste.getByRole("option", { name: /Lyon/ })).toHaveAttribute("aria-selected", "true");
  await expect(champ).toHaveAttribute("aria-activedescendant", "suggestion-0");

  await champ.press("Enter");
  await expect(champ).toHaveValue("Lyon");
  await expect(liste).toBeHidden();
  // Le choix change la recherche : la liste ne doit pas revenir proposer
  // « Lyon » (ni rien d'autre) une fois le délai d'autocomplétion écoulé.
  await page.waitForTimeout(600);
  await expect(liste).toBeHidden();
  await expect(champ).toBeFocused();
});

test("Échap ferme la liste sans effacer, puis efface", async ({ page }) => {
  const champ = page.getByRole("combobox", { name: "Rechercher dans les événements" });
  await champ.fill("Ly");
  const liste = page.getByRole("listbox", { name: "Lieux suggérés" });
  await expect(liste).toBeVisible();

  await champ.press("Escape");
  await expect(liste).toBeHidden();
  await expect(champ).toHaveValue("Ly");

  await champ.press("Escape");
  await expect(champ).toHaveValue("");
});

test("à la souris : un clic sur une suggestion la choisit", async ({ page }) => {
  const champ = page.getByRole("combobox", { name: "Rechercher dans les événements" });
  await champ.fill("Lys");
  const option = page.getByRole("option", { name: /Lys-lez-Lannoy/ });
  await option.click();
  await expect(champ).toHaveValue("Lys-lez-Lannoy");
  await expect(page.getByRole("listbox", { name: "Lieux suggérés" })).toBeHidden();
});
