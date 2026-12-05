/**
 * Forwards /api/<service>/... from the browser to the internal service containers.
 * Only allow-listed services are reachable; upstream failures become RFC 9457 problems.
 */

export const SERVICE_ENV = {
  catalog: "CATALOG_URL",
  profile: "PROFILE_URL",
  recommender: "RECOMMENDER_URL",
} as const;

export type ServiceName = keyof typeof SERVICE_ENV;

const DEFAULT_TIMEOUT_MS = 3000;

/** Free text makes two LLM calls (up to 2.5 s each), so the recommender needs longer. */
export const SERVICE_TIMEOUT_MS: Partial<Record<ServiceName, number>> = {
  recommender: 10000,
};

export function timeoutFor(service: string): number {
  return Object.hasOwn(SERVICE_TIMEOUT_MS, service)
    ? SERVICE_TIMEOUT_MS[service as ServiceName]!
    : DEFAULT_TIMEOUT_MS;
}

const DROPPED_REQUEST_HEADERS = new Set([
  "host",
  "connection",
  "content-length",
  "transfer-encoding",
]);

export interface ProxyDeps {
  fetch?: typeof fetch;
  env?: Record<string, string | undefined>;
  timeoutMs?: number;
}

function problem(
  status: number,
  code: "NOT_FOUND" | "UNAVAILABLE",
  title: string,
  detail: string,
  instance: string,
): Response {
  const body = {
    type: `urn:dishfinder:problem:${code.toLowerCase()}`,
    title,
    status,
    detail,
    instance,
    code,
  };
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/problem+json" },
  });
}

export async function proxyRequest(
  request: Request,
  service: string,
  path: string[],
  deps: ProxyDeps = {},
): Promise<Response> {
  const incoming = new URL(request.url);
  const instance = incoming.pathname;
  const env = deps.env ?? process.env;
  const doFetch = deps.fetch ?? fetch;

  if (!Object.hasOwn(SERVICE_ENV, service)) {
    return problem(404, "NOT_FOUND", "Not found", `unknown service: ${service}`, instance);
  }
  if (path.some((segment) => segment === "" || segment === "." || segment === "..")) {
    return problem(404, "NOT_FOUND", "Not found", "invalid path", instance);
  }

  const base = env[SERVICE_ENV[service as ServiceName]];
  if (!base) {
    return problem(503, "UNAVAILABLE", "Service unavailable", `${service} is not configured`, instance);
  }

  const target = `${base.replace(/\/$/, "")}/${path.map(encodeURIComponent).join("/")}${incoming.search}`;

  const headers = new Headers();
  request.headers.forEach((value, key) => {
    if (!DROPPED_REQUEST_HEADERS.has(key)) headers.set(key, value);
  });

  const hasBody = request.method !== "GET" && request.method !== "HEAD";
  const body = hasBody ? await request.text() : undefined;

  try {
    const upstream = await doFetch(target, {
      method: request.method,
      headers,
      body,
      signal: AbortSignal.timeout(deps.timeoutMs ?? timeoutFor(service)),
    });
    const noBody = upstream.status === 204 || upstream.status === 304;
    return new Response(noBody ? null : upstream.body, {
      status: upstream.status,
      headers: {
        "content-type": upstream.headers.get("content-type") ?? "application/octet-stream",
      },
    });
  } catch {
    return problem(
      503,
      "UNAVAILABLE",
      "Service unavailable",
      `${service} is unreachable or timed out`,
      instance,
    );
  }
}
