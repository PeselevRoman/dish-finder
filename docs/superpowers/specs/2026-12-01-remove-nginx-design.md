# Remove nginx: Next.js routes API calls, ALB terminates TLS

Status: proposed, awaiting approval. Size: small change.

## Intent and why

nginx is one more proxy to build, configure and debug, and the team has decided to use only
PostgreSQL as the stateful service. The stack should have one public container (the web app)
and one TLS terminator (an AWS Application Load Balancer). Nothing else is reachable from the
internet.

## Goals

- Remove the nginx container and its config from the compose stack.
- The web container is the only public container. It serves the UI and forwards `/api/<service>/...`
  to the three services over the internal Docker network.
- HTTPS comes from an ALB with an ACM certificate. Port 80 redirects to 443.
- The M0 done-when check still passes: `https://<host>/api/{catalog,profile,recommender}/health` returns OK.

## Non-goals

- No change to service APIs or to the Python code.
- No auth, no new services, no change to CD (`deploy.sh` and `cd.yml` stay as they are).
- Postgres stays a compose service in M0. Moving to RDS in a private subnet (spec §9) is a separate
  decision and is not part of this change.

## Constraints

- Only the web container publishes a host port. Postgres and the services publish nothing.
- Security groups: the EC2 instance accepts 3000 only from the ALB security group, and no inbound
  SSH (deploys use SSM).

## Approach (chosen)

Next.js rewrites in `next.config.mjs` cannot read environment variables at runtime, because their
destinations are fixed at build time. So the proxy is a catch-all **route handler** at
`web/app/api/[service]/[...path]/route.ts`. It allow-lists the three service names (anything else
returns 404 `NOT_FOUND`), reads each service's base URL from an environment variable at runtime,
and forwards the method, path, query and body. Responses are passed through with their status
and content type.

Alternative considered: Caddy on the host for TLS, with Next.js rewrites. Rejected because Caddy
is still a proxy in front of the stack, and the rewrite destinations would have to be baked into
the build.

## Changes

| Area | Change |
|---|---|
| `infra/docker-compose.yml` | Remove `nginx`. `web` publishes `3000:3000`. Services keep `expose` only. |
| `infra/nginx/` | Delete. |
| `web/app/api/[service]/[...path]/route.ts` | New: allow-listed runtime proxy to the services. |
| `web/app/healthz/route.ts` | New: returns 200 for the ALB health check. |
| `web/Dockerfile`, `docker-compose.yml` | Service base URLs as env vars, for example `CATALOG_URL=http://catalog:8000`. |
| AWS (manual) | ALB (internet-facing), ACM certificate, HTTP→HTTPS redirect, target group on EC2:3000 with health check `/healthz`, security groups as above. |
| `docs/spec.md` §9 | Replace "nginx is the only public entry" with the ALB + web design. |
| `docs/decisions.md` | Add D37 (remove nginx, ALB for TLS). D27 is superseded by D37. |
| `README.md` | Update the stack list and repo layout. |
| `docs/plan.md` | M0 done-when unchanged in substance; note the ALB. |

## Testing

- Route handler unit tests: allow-list rejects unknown services with 404 problem+json; a forwarded
  request reaches a stubbed upstream with the same method, path and body; upstream errors become
  `UNAVAILABLE` (503) problem+json.
- `docker compose config` and `docker compose build` in CI (existing `images` job).
- Manual, once the ALB exists: `https://<host>/api/*/health` for all three services.

## Left to the builder (my calls, marked)

- Upstream timeout for the proxy: 3 s. Matches the spec's 2.5 s LLM budget with headroom for the
  proxy hop. Marked as my call.
- Route handler runs on the Node runtime, not the edge runtime, because the services are on the
  internal network. My call.
