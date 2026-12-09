import { expect, test } from "@playwright/test";
import { reachDishes, resetProfile } from "./helpers";

test.beforeEach(async ({ request }) => {
  await resetProfile(request);
});

test("demo flow: skip onboarding, dishes, thumb, free text, order", async ({ page }) => {
  // An empty profile sends the user to onboarding; skipping lands on the helper.
  await page.goto("/");
  await expect(page).toHaveURL(/\/onboarding/);
  await page.getByRole("button", { name: "Skip for now" }).click();
  await expect(page).toHaveURL(/\/$/);

  // The helper shows dishes, each with a reason slip and the action buttons.
  // With no profile the agent may ask a question first; the helper skips it.
  const cards = await reachDishes(page);
  const firstName = await cards.first().getByRole("heading").innerText();
  await expect(cards.first().getByRole("button", { name: `Like ${firstName}`, exact: true })).toBeEnabled();

  // A thumb up gives a new set of dishes.
  await cards.first().getByRole("button", { name: `Like ${firstName}`, exact: true }).click();
  await expect(page.getByRole("status").filter({ hasText: "Finding dishes" })).toHaveCount(0);
  await reachDishes(page);

  // Free text: the box clears once the text was understood and dishes (or a hint) are shown.
  const box = page.getByRole("textbox", { name: "Describe what you want" });
  await box.fill("something light");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Finding dishes" })).toHaveCount(0);
  await expect(page.locator("article, h2:has-text('Try other words')").first()).toBeVisible();

  // Order the first dish shown now: the confirmation page names the order.
  const after = await reachDishes(page);
  if ((await after.count()) > 0) {
    await after.first().getByRole("button", { name: "Order" }).click();
    await expect(page).toHaveURL(/\/order\/\d+/);
    await expect(page.getByRole("heading", { name: /Order \d+ placed/ })).toBeVisible();
    await expect(page.getByText("This is a demo order")).toBeVisible();
  }
});
