import { expect, type Page, type APIRequestContext } from "@playwright/test";

export const PROFILE = "http://127.0.0.1:8002";

export async function resetProfile(request: APIRequestContext) {
  const res = await request.post(`${PROFILE}/profile/reset`);
  expect(res.status()).toBe(204);
}

/** A profile with cuisines, so onboarding does not redirect and the agent has something to go on. */
export async function seedCuisines(request: APIRequestContext) {
  const res = await request.put(`${PROFILE}/profile/favorite-cuisines`, {
    data: { cuisines: ["thai", "italian"] },
  });
  expect(res.status()).toBe(200);
}

/** Wait until dish cards are shown. The agent may ask a question first: skip it. */
export async function reachDishes(page: Page) {
  const cards = page.locator("article");
  const skip = page.getByRole("button", { name: "Skip", exact: true });
  await expect(cards.first().or(skip)).toBeVisible();
  if (await skip.isVisible()) await skip.click();
  await expect(cards.first()).toBeVisible();
  return cards;
}
