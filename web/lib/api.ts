import type {
  CuisineTile,
  DebugOut,
  Dish,
  HardPref,
  Problem,
  Profile,
  Restaurant,
  SessionOut,
  SuggestionsOut,
} from "./types";

export class ApiError extends Error {
  status: number;
  code: string;
  problem: Problem | null;

  constructor(status: number, code: string, message: string, problem: Problem | null = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.problem = problem;
  }
}

export function isUnavailable(e: unknown): boolean {
  return e instanceof ApiError && (e.status === 503 || e.code === "UNAVAILABLE");
}

export function isNotFound(e: unknown): boolean {
  return e instanceof ApiError && (e.status === 404 || e.code === "NOT_FOUND");
}

export function toProblem(e: unknown): Problem {
  if (e instanceof ApiError) {
    return (
      e.problem ?? {
        type: "about:blank",
        title: "Something went wrong",
        status: e.status,
        detail: e.message,
        instance: "",
        code: e.code,
      }
    );
  }
  return {
    type: "about:blank",
    title: "Something went wrong",
    status: 500,
    detail: "Try again.",
    instance: "",
    code: "UNKNOWN",
  };
}

type Service = "catalog" | "profile" | "recommender";

export function createApi(fetchImpl?: typeof fetch) {
  const doFetch: typeof fetch = fetchImpl ?? ((...a) => fetch(...a));

  async function request<T>(
    service: Service,
    path: string,
    method = "GET",
    body?: unknown,
  ): Promise<T> {
    const init: RequestInit = { method };
    if (body !== undefined) {
      init.headers = { "content-type": "application/json" };
      init.body = JSON.stringify(body);
    }
    let res: Response;
    try {
      res = await doFetch(`/api/${service}${path}`, init);
    } catch {
      throw new ApiError(503, "UNAVAILABLE", "Service unreachable");
    }
    if (!res.ok) {
      const ct = res.headers.get("content-type") ?? "";
      if (ct.includes("json")) {
        try {
          const p = (await res.json()) as Problem;
          throw new ApiError(
            res.status,
            p.code ?? "UNKNOWN",
            p.detail || p.title || `HTTP ${res.status}`,
            p,
          );
        } catch (e) {
          if (e instanceof ApiError) throw e;
        }
      }
      throw new ApiError(503, "UNAVAILABLE", `Unexpected response (HTTP ${res.status})`);
    }
    if (res.status === 204) return undefined as T;
    return (await res.json()) as T;
  }

  const sid = (id: string) => `/sessions/${encodeURIComponent(id)}`;

  return {
    catalog: {
      dishes: (limit?: number, offset?: number) => {
        const q = new URLSearchParams();
        if (limit !== undefined) q.set("limit", String(limit));
        if (offset !== undefined) q.set("offset", String(offset));
        const qs = q.toString();
        return request<Dish[]>("catalog", `/dishes${qs ? `?${qs}` : ""}`);
      },
      dish: (id: number) => request<Dish>("catalog", `/dishes/${id}`),
      restaurant: (id: number) => request<Restaurant>("catalog", `/restaurants/${id}`),
      cuisines: () => request<CuisineTile[]>("catalog", "/cuisines"),
    },
    profile: {
      get: () => request<Profile>("profile", "/profile"),
      putFavorites: (ids: number[]) =>
        request<Profile>("profile", "/profile/favorites", "PUT", { dish_ids: ids }),
      putFavoriteCuisines: (cuisines: string[]) =>
        request<Profile>("profile", "/profile/favorite-cuisines", "PUT", { cuisines }),
      addHardPref: (
        type: "banned_restaurant" | "banned_dish" | "hated_ingredient",
        value: string,
        source: "onboarding" | "settings",
      ) => request<HardPref>("profile", "/profile/hard-prefs", "POST", { type, value, source }),
      deleteHardPref: (id: number) =>
        request<void>("profile", `/profile/hard-prefs/${id}`, "DELETE"),
      reset: () => request<void>("profile", "/profile/reset", "POST"),
    },
    recommender: {
      createSession: () => request<SessionOut>("recommender", "/sessions", "POST", {}),
      suggestions: (id: string, body: { free_text?: string; ask?: boolean } = {}) =>
        request<SuggestionsOut>("recommender", `${sid(id)}/suggestions`, "POST", body),
      answer: (id: string, tag: string, answer: "yes" | "no" | "skip") =>
        request<SuggestionsOut>("recommender", `${sid(id)}/answers`, "POST", { tag, answer }),
      feedback: (id: string, dishId: number, rating: "up" | "down") =>
        request<SuggestionsOut>("recommender", `${sid(id)}/feedback`, "POST", {
          dish_id: dishId,
          rating,
        }),
      neverShow: (
        id: string,
        dishId: number,
        scope: "restaurant" | "dish" | "ingredient",
        ingredient?: string,
      ) =>
        request<SuggestionsOut>("recommender", `${sid(id)}/never-show`, "POST", {
          dish_id: dishId,
          scope,
          ...(scope === "ingredient" && ingredient !== undefined ? { ingredient } : {}),
        }),
      order: (id: string, dishId: number) =>
        request<{ order_id: number; dish_id: number }>(
          "recommender",
          `${sid(id)}/orders`,
          "POST",
          { dish_id: dishId },
        ),
      relax: (id: string) => request<SessionOut>("recommender", `${sid(id)}/relax`, "POST"),
      debug: (id: string) => request<DebugOut>("recommender", `${sid(id)}/debug`),
    },
  };
}

export const api = createApi();
