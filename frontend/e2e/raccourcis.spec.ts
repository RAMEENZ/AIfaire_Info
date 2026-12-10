import { expect, test } from "@playwright/test";
import { mockApi } from "./fixtures";

/**
 * Raccourcis à une touche désactivables (WCAG 2.1.4) : une fois coupés dans
 * l'aide, « t » ne navigue plus, et le choix survit au rechargement.
 */
test("les raccourcis à une touche se coupent depuis l'aide", async ({ page }) => {
  await mockApi(page, { total: 5 });
  await page.goto("/");
  await expect(page.locator("article").first()).toBeVisible();

  await page.getByRole("button", { name: "Aide et raccourcis clavier" }).click();
  const dialogue = page.getByRole("dialog", { name: "Raccourcis clavier" });
  await expect(dialogue.getByRole("button", { name: "Fermer" })).toBeFocused();
  const caseACocher = dialogue.getByRole("checkbox", { name: /Raccourcis à une touche/ });
  await expect(caseACocher).toBeChecked();
  await caseACocher.uncheck();
  await page.keyboard.press("Escape");
  await expect(dialogue).toBeHidden();

  await page.reload();
  await expect(page.locator("article").first()).toBeVisible();
  await page.locator("body").press("t");
  await page.locator("body").press("?");
  await page.waitForTimeout(500);
  await expect(page).toHaveURL(/\/$/);
  await expect(dialogue).toBeHidden();
});
