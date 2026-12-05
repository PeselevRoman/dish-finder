import { describe, expect, it, vi } from "vitest";
import { proxyRequest, timeoutFor } from "./proxy";

const env = {
  CATALOG_URL: "http://catalog:8000",
  PROFILE_URL: "http://profile:8000",
  RECOMMENDER_URL: "http://recommender:8000",
};

function okFetch() {
  return vi.fn(async (_url: string | URL | Request, _init?: RequestInit) =>
    new Response(JSON.stringify({ ok: true }), {
      status: 200,
      headers: { "content-type": "application/json" },
    }),
  );
}

describe("timeoutFor", () => {
  it("gives the recommender 10 s and the other services 3 s", () => {
    expect(timeoutFor("recommender")).toBe(10000);
    expect(timeoutFor("catalog")).toBe(3000);
    expect(timeoutFor("profile")).toBe(3000);
  });

  it("uses the per-service timeout for the fetch signal and lets deps.timeoutMs win", async () => {
    const spy = vi.spyOn(AbortSignal, "timeout");
    try {
      await proxyRequest(new Request("http://x/api/recommender/h"), "recommender", ["h"], {
        fetch: okFetch(),
        env,
      });
      expect(spy).toHaveBeenLastCalledWith(10000);
      await proxyRequest(new Request("http://x/api/catalog/h"), "catalog", ["h"], {
        fetch: okFetch(),
        env,
      });
      expect(spy).toHaveBeenLastCalledWith(3000);
      await proxyRequest(new Request("http://x/api/recommender/h"), "recommender", ["h"], {
        fetch: okFetch(),
        env,
        timeoutMs: 42,
      });
      expect(spy).toHaveBeenLastCalledWith(42);
    } finally {
      spy.mockRestore();
    }
  });
});

describe("proxyRequest", () => {
  it("rejects unknown service names with 404 NOT_FOUND problem+json", async () => {
    const fetchMock = okFetch();
    const res = await proxyRequest(new Request("http://x/api/admin/x"), "admin", ["x"], {
      fetch: fetchMock,
      env,
    });
    expect(res.status).toBe(404);
    expect(res.headers.get("content-type")).toMatch(/application\/problem\+json/);
    expect((await res.json()).code).toBe("NOT_FOUND");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("rejects dot segments in the path with 404 and never calls fetch", async () => {
    const fetchMock = okFetch();
    const res = await proxyRequest(
      new Request("http://x/api/catalog/../profile/x"),
      "catalog",
      ["..", "profile", "x"],
      { fetch: fetchMock, env },
    );
    expect(res.status).toBe(404);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("returns 503 UNAVAILABLE when the upstream is unreachable", async () => {
    const fetchMock = vi.fn(async () => {
      throw new TypeError("fetch failed");
    });
    const res = await proxyRequest(new Request("http://x/api/catalog/health"), "catalog", ["health"], {
      fetch: fetchMock as unknown as typeof fetch,
      env,
    });
    expect(res.status).toBe(503);
    expect((await res.json()).code).toBe("UNAVAILABLE");
  });

  it("returns 503 UNAVAILABLE when the upstream times out", async () => {
    const fetchMock = vi.fn(
      (_url: string | URL | Request, init?: RequestInit) =>
        new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
        }),
    );
    const res = await proxyRequest(new Request("http://x/api/catalog/health"), "catalog", ["health"], {
      fetch: fetchMock as unknown as typeof fetch,
      env,
      timeoutMs: 10,
    });
    expect(res.status).toBe(503);
    expect((await res.json()).code).toBe("UNAVAILABLE");
  });

  it("forwards method, query string and JSON body", async () => {
    const fetchMock = okFetch();
    const req = new Request("http://x/api/catalog/dishes?a=1&b=2", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ name: "ramen" }),
    });
    await proxyRequest(req, "catalog", ["dishes"], { fetch: fetchMock, env });
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toBe("http://catalog:8000/dishes?a=1&b=2");
    expect(init?.method).toBe("POST");
    expect(init?.body).toBe('{"name":"ramen"}');
  });

  it("does not forward Host, Connection, Content-Length or Transfer-Encoding", async () => {
    const fetchMock = okFetch();
    const req = new Request("http://x/api/catalog/health", {
      headers: {
        host: "evil.example",
        connection: "keep-alive",
        "content-length": "99",
        "transfer-encoding": "chunked",
        "x-trace": "keep",
      },
    });
    await proxyRequest(req, "catalog", ["health"], { fetch: fetchMock, env });
    const headers = new Headers(fetchMock.mock.calls[0][1]?.headers);
    expect(headers.has("host")).toBe(false);
    expect(headers.has("connection")).toBe(false);
    expect(headers.has("content-length")).toBe(false);
    expect(headers.has("transfer-encoding")).toBe(false);
    expect(headers.get("x-trace")).toBe("keep");
  });

  it("passes upstream error status and body through unchanged", async () => {
    const body = JSON.stringify({ code: "VALIDATION", status: 422 });
    const fetchMock = vi.fn(
      async () =>
        new Response(body, { status: 422, headers: { "content-type": "application/problem+json" } }),
    );
    const res = await proxyRequest(new Request("http://x/api/profile/prefs"), "profile", ["prefs"], {
      fetch: fetchMock as unknown as typeof fetch,
      env,
    });
    expect(res.status).toBe(422);
    expect(await res.text()).toBe(body);
  });
});
