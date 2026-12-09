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

  // A thumb up gives a new set of dishes: wait for the request, then the first card must change.
  const [thumb] = await Promise.all([
    page.waitForResponse((r) => /\/sessions\/[^/]+\/feedback$/.test(r.url()) && r.request().method() === "POST"),
    cards.first().getByRole("button", { name: `Like ${firstName}`, exact: true }).click(),
  ]);
  expect(thumb.status()).toBe(200);
  await expect(cards.first().getByRole("heading")).not.toHaveText(firstName);

  // Free text: dishes come back and the box clears, or the helper asks for other words.
  const box = page.getByRole("textbox", { name: "Describe what you want" });
  await box.fill("something light");
  const [text] = await Promise.all([
    page.waitForResponse((r) => /\/sessions\/[^/]+\/suggestions$/.test(r.url()) && r.request().method() === "POST"),
    page.getByRole("button", { name: "Send" }).click(),
  ]);
  expect(text.status()).toBe(200);
  const hint = page.getByRole("heading", { name: "Try other words" });
  await expect(cards.first().or(hint)).toBeVisible();
  if (await hint.isVisible()) {
    await page.getByRole("button", { name: "Show me other dishes" }).click();
  } else {
    await expect(box).toHaveValue("");
  }

  // Order the first dish shown now: the confirmation page names the order.
  const after = await reachDishes(page);
  await after.first().getByRole("button", { name: "Order" }).click();
  await expect(page).toHaveURL(/\/order\/\d+/);
  await expect(page.getByRole("heading", { name: /Order \d+ placed/ })).toBeVisible();
  await expect(page.getByText("This is a demo order")).toBeVisible();
});
