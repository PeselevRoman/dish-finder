import { expect, test, type Page } from "@playwright/test";
import { reachDishes, resetProfile, seedCuisines } from "./helpers";

test.beforeEach(async ({ request }) => {
  await resetProfile(request);
});

type Stop = { label: string; ring: boolean };

/** Press Tab `max` times (or until focus leaves the page) and describe each element reached. */
async function tabThrough(page: Page, max: number): Promise<Stop[]> {
  const stops: Stop[] = [];
  for (let i = 0; i < max; i++) {
    await page.keyboard.press("Tab");
    const stop = await page.evaluate(() => {
      const el = document.activeElement as HTMLElement | null;
      if (!el || el === document.body) return null;
      // The Next.js dev overlay is not part of the app.
      if (el.tagName === "NEXTJS-PORTAL") return { label: "dev overlay", ring: true };
      const style = getComputedStyle(el);
      const label =
        el.getAttribute("aria-label") || el.innerText?.trim().split("\n")[0] || el.tagName;
      const outline = style.outlineStyle !== "none" && parseFloat(style.outlineWidth) > 0;
      // A focus ring is a shadow that appears on focus: compare the shadow with and without focus.
      // A transparent ring-* shadow is there either way, so it does not count.
      const focusedShadow = style.boxShadow;
      el.blur();
      const unfocusedShadow = getComputedStyle(el).boxShadow;
      el.focus({ preventScroll: true });
      const ring = outline || focusedShadow !== unfocusedShadow;
      return { label, ring };
    });
    if (stop === null) break;
    stops.push(stop);
  }
  return stops;
}

test("onboarding: Tab reaches Skip for now within the first few stops and every stop shows a focus ring", async ({ page }) => {
  await page.goto("/onboarding");
  await expect(page.getByRole("button", { name: "Skip for now" })).toBeVisible();
  await expect(page.getByText("Loading cuisines")).toHaveCount(0);
  const stops = await tabThrough(page, 90);
  expect(stops.slice(0, 3).map((s) => s.label)).toContain("Skip for now");
  expect(stops.map((s) => s.label)).toContain("Skip for now");
  expect(stops.filter((s) => !s.ring).map((s) => s.label)).toEqual([]);
});

for (const [layout, url] of [
  ["desktop", "/"],
  ["phone", "/?phone=1"],
] as const) {
  test(`helper (${layout}): Tab reaches the thumbs, Never show, Order and the free text box`, async ({
    page,
    request,
  }) => {
    await seedCuisines(request);
    await page.goto(url);
    const cards = await reachDishes(page);
    const name = await cards.first().getByRole("heading").innerText();

    const stops = await tabThrough(page, 60);
    const labels = stops.map((s) => s.label);
    for (const wanted of [
      `Like ${name}`,
      `Dislike ${name}`,
      "Never show…",
      "Order",
      "Ask me a question",
      "Describe what you want",
    ]) {
      expect(labels, `Tab never reached "${wanted}"`).toContain(wanted);
    }
    // Order of one card: Like, Dislike, Never show, Order.
    const at = (l: string) => labels.indexOf(l);
    expect(at(`Like ${name}`)).toBeLessThan(at(`Dislike ${name}`));
    expect(at(`Dislike ${name}`)).toBeLessThan(at("Never show…"));
    expect(at("Never show…")).toBeLessThan(at("Order"));
    expect(stops.filter((s) => !s.ring).map((s) => s.label)).toEqual([]);
  });
}

test("the focus-ring check can fail: a button with its outline removed is reported", async ({
  page,
}) => {
  await page.setContent(
    '<button style="outline:none">bare</button><button>plain</button>' +
      '<button style="outline:none;box-shadow:0 0 0 2px transparent">ringless</button>',
  );
  const stops = await tabThrough(page, 3);
  expect(stops.map((s) => [s.label, s.ring])).toEqual([
    ["bare", false],
    ["plain", true],
    ["ringless", false],
  ]);
});

test("helper: the Never show menu opens with Enter and closes with Escape back on its button", async ({
  page,
  request,
}) => {
  await seedCuisines(request);
  await page.goto("/");
  await reachDishes(page);
  const trigger = page.getByRole("button", { name: "Never show…" }).first();
  await trigger.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Never show this dish" }).first()).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "Never show this dish" })).toHaveCount(0);
  await expect(trigger).toBeFocused();
});

test("helper: when the agent asks a question, Tab reaches Yes, No and Skip with a focus ring", async ({
  page,
}) => {
  // An empty profile makes the agent ask first (not guaranteed: skip the check if it does not).
  await page.goto("/onboarding");
  await page.getByRole("button", { name: "Skip for now" }).click();
  const skip = page.getByRole("button", { name: "Skip", exact: true });
  await expect(page.locator("article").first().or(skip)).toBeVisible();
  test.skip(!(await skip.isVisible()), "the agent did not ask a question this time");
  const stops = await tabThrough(page, 12);
  const labels = stops.map((s) => s.label);
  for (const wanted of ["Yes", "No", "Skip"]) expect(labels).toContain(wanted);
  expect(stops.filter((s) => !s.ring).map((s) => s.label)).toEqual([]);
});
