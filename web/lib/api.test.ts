import { describe, expect, it, vi } from "vitest";
import { ApiError, createApi, isNotFound, isUnavailable, toProblem } from "./api";

type Call = { url: string; init: RequestInit | undefined };

function fake(res: () => Response | Promise<Response>) {
  const calls: Call[] = [];
  const f = vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    calls.push({ url: String(url), init });
    return res();
  });
  return { f: f as unknown as typeof fetch, calls };
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });

const problem = (status: number, code: string, detail = "bad") =>
  new Response(
    JSON.stringify({ type: "about:blank", title: "t", status, detail, instance: "/x", code }),
    { status, headers: { "content-type": "application/problem+json" } },
  );

describe("api paths and bodies", () => {
  it("test_paths_and_bodies", async () => {
    const { f, calls } = fake(() => json({}));
    const api = createApi(f);
    await api.catalog.dishes(10, 20);
    await api.catalog.dish(5);
    await api.catalog.restaurant(3);
    await api.catalog.cuisines();
    await api.profile.putFavoriteCuisines(["georgian"]);
    await api.profile.get();
    await api.profile.putFavorites([1, 2]);
    await api.profile.addHardPref("banned_dish", "x", "settings");
    await api.recommender.createSession();
    await api.recommender.suggestions("s1", { free_text: "soup" });
    await api.recommender.suggestions("s1");
    await api.recommender.answer("s1", "spicy", "yes");
    await api.recommender.feedback("s1", 7, "up");
    await api.recommender.neverShow("s1", 7, "dish");
    await api.recommender.neverShow("s1", 7, "ingredient", "nuts");
    await api.recommender.order("s1", 7);
    await api.recommender.relax("s1");
    await api.recommender.debug("s1");

    const sum = calls.map((c) => [
      c.init?.method ?? "GET",
      c.url,
      c.init?.body ? JSON.parse(String(c.init.body)) : undefined,
    ]);
    expect(sum).toEqual([
      ["GET", "/api/catalog/dishes?limit=10&offset=20", undefined],
      ["GET", "/api/catalog/dishes/5", undefined],
      ["GET", "/api/catalog/restaurants/3", undefined],
      ["GET", "/api/catalog/cuisines", undefined],
      ["PUT", "/api/profile/profile/favorite-cuisines", { cuisines: ["georgian"] }],
      ["GET", "/api/profile/profile", undefined],
      ["PUT", "/api/profile/profile/favorites", { dish_ids: [1, 2] }],
      ["POST", "/api/profile/profile/hard-prefs", { type: "banned_dish", value: "x", source: "settings" }],
      ["POST", "/api/recommender/sessions", {}],
      ["POST", "/api/recommender/sessions/s1/suggestions", { free_text: "soup" }],
      ["POST", "/api/recommender/sessions/s1/suggestions", {}],
      ["POST", "/api/recommender/sessions/s1/answers", { tag: "spicy", answer: "yes" }],
      ["POST", "/api/recommender/sessions/s1/feedback", { dish_id: 7, rating: "up" }],
      ["POST", "/api/recommender/sessions/s1/never-show", { dish_id: 7, scope: "dish" }],
      ["POST", "/api/recommender/sessions/s1/never-show", { dish_id: 7, scope: "ingredient", ingredient: "nuts" }],
      ["POST", "/api/recommender/sessions/s1/orders", { dish_id: 7 }],
      ["POST", "/api/recommender/sessions/s1/relax", undefined],
      ["GET", "/api/recommender/sessions/s1/debug", undefined],
    ]);
  });

  it("test_problem_becomes_apierror", async () => {
    const { f } = fake(() => problem(400, "VALIDATION", "nope"));
    const err = await createApi(f).catalog.dish(1).catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(400);
    expect(err.code).toBe("VALIDATION");
    expect(err.problem?.detail).toBe("nope");
    expect(isUnavailable(err)).toBe(false);
  });

  it("test_unavailable_mapping", async () => {
    const rej = fake(() => Promise.reject(new TypeError("fetch failed")));
    const e1 = await createApi(rej.f).profile.get().catch((e) => e);
    expect(e1).toBeInstanceOf(ApiError);
    expect(e1.status).toBe(503);
    expect(e1.code).toBe("UNAVAILABLE");
    expect(isUnavailable(e1)).toBe(true);

    const p503 = fake(() => problem(503, "UNAVAILABLE"));
    expect(isUnavailable(await createApi(p503.f).profile.get().catch((e) => e))).toBe(true);

    const html = fake(() => new Response("<html>", { status: 502, headers: { "content-type": "text/html" } }));
    const e3 = await createApi(html.f).profile.get().catch((e) => e);
    expect(e3.status).toBe(503);
    expect(e3.code).toBe("UNAVAILABLE");

    const nf = await createApi(fake(() => problem(404, "NOT_FOUND")).f).catalog.dish(1).catch((e) => e);
    expect(isNotFound(nf)).toBe(true);
    expect(isUnavailable(new Error("x"))).toBe(false);
  });

  it("test_204_returns_undefined", async () => {
    const { f } = fake(() => new Response(null, { status: 204 }));
    const api = createApi(f);
    expect(await api.profile.deleteHardPref(3)).toBeUndefined();
    expect(await api.profile.reset()).toBeUndefined();
  });
});

describe("toProblem", () => {
  it("test_toproblem_uses_api_problem", () => {
    const p = { type: "about:blank", title: "t", status: 400, detail: "d", instance: "/x", code: "DomainError" };
    expect(toProblem(new ApiError(400, "DomainError", "d", p))).toBe(p);
  });
  it("test_toproblem_builds_from_api_error_without_problem", () => {
    const p = toProblem(new ApiError(503, "UNAVAILABLE", "down"));
    expect(p).toMatchObject({ title: "Something went wrong", status: 503, detail: "down", code: "UNAVAILABLE" });
  });
  it("test_toproblem_unknown_error", () => {
    expect(toProblem(new Error("x"))).toMatchObject({ status: 500, detail: "Try again.", code: "UNKNOWN" });
  });
});
