import { test, expect } from "@playwright/test";

test.describe("Page /embed", () => {
  test("affiche la carte et le lien de retour", async ({ page }) => {
    await page.route("**/api/events/map**", (route) =>
      route.fulfill({
        contentType: "application/json",
        body: JSON.stringify({ events: [] }),
      })
    );
    await page.goto("/embed");
    await expect(page.getByRole("link", { name: /\(ai\)Faire Info/ })).toBeVisible();
    // La carte Leaflet doit se monter (conteneur leaflet présent)
    await expect(page.locator(".leaflet-container").first()).toBeVisible({ timeout: 10_000 });
  });

  test("transmet le paramètre dept à l'API", async ({ page }) => {
    let capturedUrl = "";
    await page.route("**/api/events/map**", (route) => {
      capturedUrl = route.request().url();
      return route.fulfill({
        contentType: "application/json",
        body: JSON.stringify({ events: [] }),
      });
    });
    await page.goto("/embed?dept=75");
    await page.waitForTimeout(500);
    expect(capturedUrl).toContain("dept=75");
  });
});
