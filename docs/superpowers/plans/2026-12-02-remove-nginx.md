# Remove nginx Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove nginx from the stack. The Next.js web container becomes the only public container: it serves the UI, forwards `/api/<service>/...` to the three services, and answers the ALB health check.

**Architecture:** A catch-all route handler in Next.js (`web/app/api/[service]/[...path]/route.ts`) allow-lists the three service names, reads each service's base URL from an environment variable at runtime, and forwards the request with a 3-second timeout. Upstream failures become RFC 9457 `UNAVAILABLE` responses. HTTPS is terminated by an AWS ALB (manual AWS setup, not in this plan).

**Tech Stack:** Next.js 15 (App Router, route handlers, Node runtime), TypeScript, Vitest (new dev dependency for web), Docker Compose.

**Spec:** `docs/superpowers/specs/2026-12-01-remove-nginx-design.md`, with `docs/spec.md` §9 and `docs/decisions.md` D27/D37.

## Global Constraints

- Upstream timeout: 3000 ms.
- Allowed service names and env vars: `catalog` → `CATALOG_URL`, `profile` → `PROFILE_URL`, `recommender` → `RECOMMENDER_URL`.
- Errors use `application/problem+json` with codes from the spec: `NOT_FOUND` (404), `UNAVAILABLE` (503).
- Only the `web` container publishes a host port (3000). Postgres and the services publish nothing.
- The route handler runs on the Node runtime (`export const runtime = "nodejs"`), not the edge runtime.
- No change to Python services, `deploy.sh` or `cd.yml`.

## Review Focus

1. **Unknown or traversal service names** (`/api/admin/x`, `/api/catalog/../profile/x`): return 404 `NOT_FOUND`, never forward. Covered by Task 1 tests.
2. **Upstream down or slow:** connection refused or timeout after 3 s returns 503 `UNAVAILABLE` problem+json, not a hung request or an HTML error page. Covered by Task 1 tests.
3. **POST bodies and query strings** are forwarded intact (method, body, `?a=1&b=2`). Covered by Task 1 tests.
4. **Hop-by-hop and host headers** (`Host`, `Connection`, `Content-Length`, `Transfer-Encoding`) are not copied from the client request. Covered by Task 1 tests.
5. **Upstream error responses pass through unchanged** (a 422 `VALIDATION` problem body from a service keeps its status and body). Covered by Task 1 tests.

## Task 1: API proxy route handler

**Files:**
- Create: `web/app/api/[service]/[...path]/route.ts`
- Create: `web/lib/proxy.ts`
- Create: `web/lib/proxy.test.ts`
- Create: `web/vitest.config.ts`
- Modify: `web/package.json` (add `vitest` dev dependency and `"test": "vitest run"` script)

**Interfaces:**
- Produces, in `web/lib/proxy.ts`:
  - `SERVICE_ENV: Record<"catalog" | "profile" | "recommender", string>`: service name to env var name.
  - `proxyRequest(request: Request, service: string, path: string[], deps?: { fetch?: typeof fetch; env?: Record<string, string | undefined>; timeoutMs?: number }): Promise<Response>`. `deps` exists only so tests can inject a fake `fetch` and env. Production calls pass no `deps`.
- Produces, in the route file: `export const runtime = "nodejs"` and the exported handlers `GET`, `POST`, `PUT`, `PATCH`, `DELETE`. Each calls `proxyRequest`. Next 15 passes `params` as a Promise: `{ params }: { params: Promise<{ service: string; path: string[] }> }`.

- [ ] **Step 1: Add Vitest**

Run: `cd web && npm install --save-dev vitest@3`
Expected: `package.json` lists `vitest` under `devDependencies`, and `npm test` is added to `scripts` as `"test": "vitest run"`.

- [ ] **Step 2: Write the failing tests in `web/lib/proxy.test.ts`**

Use a fake `fetch` (a `vi.fn` that records its arguments and returns a `Response`) and an env object `{ CATALOG_URL: "http://catalog:8000", PROFILE_URL: "http://profile:8000", RECOMMENDER_URL: "http://recommender:8000" }`. One test per Review Focus item:

```ts
it("rejects unknown service names with 404 NOT_FOUND problem+json", async () => {
  const res = await proxyRequest(new Request("http://x/api/admin/x"), "admin", ["x"], { fetch: fakeFetch, env });
  expect(res.status).toBe(404);
  expect(res.headers.get("content-type")).toMatch(/application\/problem\+json/);
  expect((await res.json()).code).toBe("NOT_FOUND");
  expect(fakeFetch).not.toHaveBeenCalled();
});
it("rejects dot segments in the path with 404 and never calls fetch", async () => {
  const res = await proxyRequest(new Request("http://x/api/catalog/../profile/x"), "catalog", ["..", "profile", "x"], { fetch: fakeFetch, env });
  expect(res.status).toBe(404);
  expect(fakeFetch).not.toHaveBeenCalled();
});
it("returns 503 UNAVAILABLE when the upstream is unreachable", ...); // fakeFetch rejects with TypeError
it("returns 503 UNAVAILABLE when the upstream times out after timeoutMs", ...); // fakeFetch never resolves; call with timeoutMs: 10; expect 503 and code UNAVAILABLE
it("forwards method, query string and JSON body", ...); // POST "/api/catalog/dishes?x=1" with body {"a":1}; expect fakeFetch called with "http://catalog:8000/dishes?x=1", method POST, body text '{"a":1}'
it("does not forward Host, Connection, Content-Length or Transfer-Encoding", ...); // request with those headers plus X-Trace: keep; assert the forwarded headers lack the first four and include x-trace
it("passes upstream error status and body through unchanged", ...); // fakeFetch returns 422 with problem JSON body; expect same status and identical body text
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `cd web && npm test`
Expected: FAIL, "Cannot find module './proxy'".

- [ ] **Step 4: Implement `web/lib/proxy.ts` and the route file**

Implementation notes (the tests fix the behaviour; write the body yourself):
- Validate `service` against `SERVICE_ENV` keys first, then reject any path segment that is `""`, `"."` or `".."` with 404.
- Build the target URL as `${env[SERVICE_ENV[service]]}/${path.join("/")}${search}`. If the env var is missing, return 503 `UNAVAILABLE`.
- Copy request headers except `host`, `connection`, `content-length`, `transfer-encoding`. Read the body with `await request.text()` for methods other than GET and HEAD.
- Use `AbortSignal.timeout(timeoutMs ?? 3000)`. Map a thrown error (network or abort) to 503 `UNAVAILABLE`.
- Return the upstream `Response` status, headers (content-type only) and body as-is.
- Problem responses: `{ type: "urn:dishfinder:problem:<code lowercased>", title, status, detail, instance: pathname, code }` with `content-type: application/problem+json`. Write a small `problem(status, code, title, detail, instance)` helper in `proxy.ts`.
- The route file only wires the five method exports to `proxyRequest` and sets `runtime`.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `cd web && npm test && npm run typecheck`
Expected: all tests PASS, typecheck exits 0.

- [ ] **Step 6: Commit**

```bash
git add web/app/api web/lib web/vitest.config.ts web/package.json web/package-lock.json
git commit -m "feat(web): add runtime API proxy to the services

Co-Authored-By: Claude Haiku 5.5 <noreply@anthropic.com>"
```

## Task 2: Health endpoint for the ALB

**Files:**
- Create: `web/app/healthz/route.ts`
- Test: `web/app/healthz/route.test.ts`

**Interfaces:**
- Produces: `export function GET(): Response` returning status 200 with body `{"status":"ok","service":"web"}`, content-type `application/json`.

- [ ] **Step 1: Write the failing test**

```ts
it("returns 200 ok for the ALB health check", async () => {
  const res = GET();
  expect(res.status).toBe(200);
  expect(await res.json()).toEqual({ status: "ok", service: "web" });
});
```

- [ ] **Step 2: Run it to verify it fails**

Run: `cd web && npm test -- healthz`
Expected: FAIL, "Cannot find module './route'".

- [ ] **Step 3: Implement `web/app/healthz/route.ts`** with the exported `GET` above.

- [ ] **Step 4: Run it to verify it passes**

Run: `cd web && npm test && npm run build`
Expected: tests PASS; build lists `/healthz` as a route.

- [ ] **Step 5: Commit**

```bash
git add web/app/healthz
git commit -m "feat(web): add /healthz for the ALB health check

Co-Authored-By: Claude Haiku 5.5 <noreply@anthropic.com>"
```

## Task 3: Compose stack without nginx

**Files:**
- Modify: `infra/docker-compose.yml`
- Delete: `infra/nginx/default.conf` (and the `infra/nginx/` directory)

**Interfaces:**
- Consumes: the service names `catalog`, `profile`, `recommender`, `web` on the `backend` network. Produces: the `web` service is the only one with `ports`, and it exposes `3000:3000`.

- [ ] **Step 1: Write the check**

Add to the repo a script `infra/check-compose.py` that parses `docker-compose.yml` with PyYAML and asserts: no service named `nginx`; the `web` service has `ports == ["3000:3000"]`; no other service has a `ports` key; `web` has `environment` values `CATALOG_URL=http://catalog:8000`, `PROFILE_URL=http://profile:8000`, `RECOMMENDER_URL=http://recommender:8000`.

Run: `python3 infra/check-compose.py`
Expected: FAIL (the current file still has `nginx`).

- [ ] **Step 2: Edit `infra/docker-compose.yml`**
- Remove the `nginx` service block.
- Add to the `web` service: `ports: ["3000:3000"]` and `environment` with the three `*_URL` values above.
- Remove the `expose` line from `web` (replaced by `ports`). Keep `expose` on the three Python services.
- Update the header comment: only `web` publishes a port.

- [ ] **Step 3: Delete nginx config**

Run: `git rm -r infra/nginx`

- [ ] **Step 4: Run the check**

Run: `python3 infra/check-compose.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add infra/docker-compose.yml infra/check-compose.py
git commit -m "infra: remove nginx; web is the only public container

Co-Authored-By: Claude Haiku 5.5 <noreply@anthropic.com>"
```

## Task 4: Docs

**Files:**
- Modify: `docs/spec.md` (§9 AWS deployment)
- Modify: `docs/decisions.md` (add D37; mark D27 superseded)
- Modify: `README.md` (stack list, repo layout)
- Modify: `docs/plan.md` (M0 done-when note)

**Interfaces:** none. Documentation only.

- [ ] **Step 1: `docs/spec.md` §9.** Replace the sentence about nginx being the only public entry with the ALB + web design from the spec. Keep the diagram consistent: `Browser → ALB (HTTPS) → EC2 web:3000 → Catalog, Profile, Recommender`.

- [ ] **Step 2: `docs/decisions.md`.** Change D27's "Decision" cell to "Superseded by D37". Append under the architecture section:

```
| D37 | Remove nginx. Next.js route handler proxies `/api/<service>/…` with an allow-list; an AWS ALB terminates TLS | nginx is one more proxy to run; the web container is already the only public process | nginx in front of the stack; Caddy on the host; Next.js rewrites (destinations fixed at build time) |
```

- [ ] **Step 3: `README.md`.** Remove nginx from the stack list and from the repo layout if listed. Add a line: "Web is the only public container; `/api/<service>/…` is proxied by the Next.js route handler; TLS by the ALB."

- [ ] **Step 4: `docs/plan.md`.** In M0, change the `cd.yml`/done-when wording to say the public entry is the ALB → web container. Keep the checkbox state as is.

- [ ] **Step 5: Verify.** Run: `grep -rn "nginx" docs README.md infra .github`
Expected: only matches inside `docs/superpowers/` and the D27/D37 rows.

- [ ] **Step 6: Commit**

```bash
git add docs README.md
git commit -m "docs: remove nginx from the design (D37), ALB terminates TLS

Co-Authored-By: Claude Haiku 5.5 <noreply@anthropic.com>"
```

## Self-review notes

- Spec coverage: route handler (Task 1), `/healthz` (Task 2), compose and nginx removal (Task 3), spec §9 / D37 / README / plan (Task 4). Ports and security groups are AWS manual steps and are out of scope here.
- Names: `proxyRequest`, `SERVICE_ENV`, `CATALOG_URL` / `PROFILE_URL` / `RECOMMENDER_URL` are used identically in Tasks 1 and 3.
- Process: `infra/check-compose.py` is a throwaway verification script; it stays in the repo to keep the check runnable in CI later. Delete it if you prefer.
