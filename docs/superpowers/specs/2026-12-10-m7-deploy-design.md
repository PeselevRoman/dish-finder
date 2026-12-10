# M7: Deploy to AWS (design)

Status: draft for the owner's approval (2026-12-10). Branch `feat/m7-deploy`. Part of D38 (deployment comes last); the plan items are in `docs/plan.md`, M7.

## Intent

Put the working local app on the internet at `https://<name>.oz-ai.click`, so it can be shown in interviews and used in the course review (Part 2 is due 12-12). Merging to `main` deploys it. The owner is a beginner in backend and cloud work and wants to learn AWS by doing the console and GitHub steps personally, so the deliverable is the running site **and** a set of runbooks that explain each step.

The site is used only for tests and demos, for about two months while the project continues. It is not a 24/7 service.

## Goals

- `https://<host>/api/{catalog,profile,recommender}/health` returns OK, and the demo flow (onboarding → suggestions → thumbs, question, free text → Never show → mock order) works on the deployed site (the existing `scripts/e2e_smoke.py` run against it).
- A merge to `main` deploys automatically (`cd.yml`), verified once for real.
- The stack can be **parked** (cheap) and **woken** (working again) with a short, written routine.
- Every AWS and GitHub step has a runbook: what to do, why, how to check it worked, what it costs, how to undo it.
- The spec's deployment design is kept (spec §9, D27, D28, D37).

## Non-goals

- CloudWatch alarms, SQS, OpenAPI contract tests (M8 stretch). A budget alarm is optional (the lecturer said none is required); runbook 01 describes it and recommends it as a free safety net.
- Auto scaling, multiple instances, multiple environments, blue/green deploys, Terraform or CloudFormation (the owner does the console steps by hand to learn them; infrastructure as code can come later).
- Authentication. The app has one demo user (D3).
- ECR (images are built on the host, as `deploy.sh` already does).

## Anti-goals (failure even if it technically works)

- A surprise AWS bill: a resource left running after a demo with nobody looking at it.
- A beginner-unfriendly setup: steps with no explanation, or that only work if you already know AWS.
- A deploy that works only once: the second deploy, a wake after parking and a rerun of the smoke test must work too.
- A secret in the repo, in a log or in chat.

## Constraints

- Region: one region for everything. The Haiku model ID in use is a US inference profile (`us.anthropic…`), so the region must be a US one. **My call: `us-east-1`** (it is the example in `.env.example`; the owner confirms the region where Bedrock model access is enabled).
- Domain: `oz-ai.click`, owned by the owner. ACM validates it with a DNS record, so the owner must be able to add DNS records for it (where its DNS lives is still to be confirmed).
- Secrets live in SSM Parameter Store, never in the repo (NFR7). On EC2 the AWS credentials come from the instance role, not from keys in a file (the local keys in `.env` are for the developer machine only).
- The services have no authentication and the Profile reset and `/debug` routes are open. Anyone with the URL can use the site and spend Bedrock tokens (about $0.003 per agent call).
- Public notes: this repository and the instance must never contain `.env` values.

## Approaches considered

| | What | Verdict |
|---|---|---|
| **A. ALB + ACM + EC2 (Compose) + RDS, with a park routine** | The spec's design | **Chosen by the owner (2026-12-10).** Best interview story; the ALB is the one part that bills while parked (about $16 to $20 a month, to be checked in the AWS calculator) |
| B. Caddy on EC2 with Let's Encrypt and an Elastic IP, no ALB | Cheapest when parked | Rejected: reverses D37 and loses the ALB/ACM story |
| C. Postgres in a container on the EC2 disk, no RDS | Cheaper still | Rejected: a stopped disk with the database on it is a data-loss risk; breaks D28; teaches less AWS |

## Design

```
Browser ──HTTPS 443──> ALB (ACM cert for the host name; HTTP 80 redirects to 443)
                         │ HTTP 3000, health check /healthz (D37)
                         v
EC2 (public subnet, no SSH, SSM Session Manager only)
   docker compose: web:3000 (published) ─> catalog, profile, recommender (backend network, no published ports)
                         │ 5432
                         v
RDS PostgreSQL 16 (private subnet, only the EC2 security group may connect), schemas catalog / profile / recommender
EC2 role: SSM read (/dish-finder/*), SSM Run Command, CloudWatch Logs write, Bedrock InvokeModel (Titan V2 + the Haiku profile)
GitHub Actions (OIDC role) ──SSM Run Command──> deploy.sh on EC2
```

Network: one VPC, two AZs (an ALB needs two subnets in different zones; RDS needs a subnet group with two zones), one public subnet per zone for the ALB, EC2 in a public subnet, RDS in two private subnets. Security groups: ALB (443 and 80 from the internet) → EC2 (3000 from the ALB group only) → RDS (5432 from the EC2 group only). EC2 gets a public IP so it can reach Bedrock, Langfuse, Unsplash and GitHub without a NAT gateway (a NAT gateway bills about as much as the ALB). Instance size: **my call, `t3.small` plus a 2 GB swap file**, because `deploy.sh` builds the Next.js image on the host and 2 GB of RAM may not be enough; if the first build fails, use `t3.medium` (the builder confirms with a real build).

Database: RDS instance class `db.t4g.micro` or `db.t3.micro` (whichever the account's free tier or the price list favors), 20 GB storage, one database `dishfinder` with the three schemas created by `infra/postgres/init.sql`. The `postgres` container is removed from the compose file for the deployed stack (a local override file or a compose profile keeps it usable for anyone running the stack on a machine with Docker).

Application changes (code, mine):
1. `infra/docker-compose.yml`: pass `DATABASE_URL` to the three services; `CATALOG_URL`, `PROFILE_URL` to the recommender; `AWS_REGION`, `BEDROCK_LLM_MODEL_ID`, the optional `LANGFUSE_*` and the timeout overrides (the list in the plan); drop the postgres service from the deployed stack.
2. `infra/deploy/deploy.sh`: read every secret from SSM (database URL, Langfuse keys), run `alembic upgrade head` for each service from its image before starting (Alembic is a runtime dependency of all three services), fail the deploy if a migration fails, wait for `/healthz` before reporting success.
3. Database outage → 503 `UNAVAILABLE` instead of 500 `INTERNAL` (all three services). Refresh backoff in `IndexProvider` when Catalog is down.
4. Grounding-guard count (deferred minor, D63): log how many reasons the guard replaced, so it can be watched in production.
5. `scripts/e2e_smoke.py` and `web/e2e/helpers.ts`: a `--yes-reset` flag or a refusal on a non-localhost URL (deferred minor); the smoke script waits for the stack after a wake.
6. Log driver: `awslogs` on the containers, to a CloudWatch log group with a short retention (7 days), so logs cost almost nothing.

Catalog data: **my call: restore, not reseed.** Dump the local `catalog` schema (1,000 dishes, tags, Titan V2 vectors, photos, cuisine photos) and restore it to RDS through the EC2 instance (SSM Session Manager). Reseeding on RDS would repeat the Bedrock and Unsplash calls and could give different results. Titan V2 is already the embedding model everywhere, so nothing is re-embedded. After the restore, check that `/snapshot` returns 1,000 dishes with `embedding_model = amazon.titan-embed-text-v2:0`. Profile and Recommender start empty; the demo profile is created on first use.

Park and wake (the cost routine, written as a runbook with the exact console steps):
- **Park:** stop the EC2 instance and stop the RDS instance. Billing continues only for disks, RDS storage and the ALB.
- **Wake:** start RDS (wait for "Available"), start EC2 (Compose services use `restart: unless-stopped`, so they come back by themselves), run the smoke test. AWS starts a stopped RDS again after 7 days, so a long park needs the RDS stop repeated (the runbook says how to notice) or the RDS snapshot-and-delete route.
- **Long park (weeks):** also delete the ALB (keep the ACM certificate and the target group's settings in the runbook so it can be recreated in minutes).
- **Tear-down** (end of project): a checklist that removes every resource and its leftover costs (ALB, target group, EC2 and EBS volume, RDS and its snapshots, log groups, Elastic IPs if any, ACM certificate, SSM parameters, IAM roles).

Cost control: a monthly **AWS Budget** with email alerts is runbook 01, optional (the lecturer said none is required) but recommended before any resource exists. The runbooks state each resource's monthly price (checked against the AWS price calculator at the time).

Public exposure: **my call: open to the internet while the site is awake**, with the budget alarm, the park routine and the per-call cost (a few tenths of a cent) as the controls. The runbook explains the option of limiting the ALB security group to the owner's IP between demos.

## Who does what

- **Owner (console, GitHub, DNS):** the budget alarm, the VPC and subnets, security groups, IAM roles (instance role and GitHub OIDC role), RDS, EC2, the ACM certificate and its DNS record, the ALB and target group, the DNS record pointing the host name at the ALB, SSM parameters, the GitHub `production` environment and secrets, the one-time restore of the catalog data, parking and waking. The owner can ask Claude to do any step instead.
- **Claude (repo):** the code and file changes above, one runbook per step (`docs/runbooks/`), the park/wake/tear-down runbooks, updates to `docs/plan.md`, `docs/decisions.md` (a D64 for M7) and the README. Claude asks before building, installing or starting anything, and does not create AWS resources.

Order of work: (1) budget alarm; (2) repo changes and runbooks written and tested locally as far as possible; (3) network, IAM, RDS, EC2; (4) first manual deploy and catalog restore, check by `curl` to the instance; (5) ACM, ALB, DNS, HTTPS; (6) GitHub secrets and the first automatic deploy through `cd.yml`; (7) smoke test on the live site, park and wake once to prove the routine; (8) docs and the PR.

## Testing

- The existing CI jobs stay as they are (the `images` job already builds all images and validates the compose file). `infra/check-compose.py` is extended for the new variables.
- The new error mapping (503 on database outage) and the backoff get unit tests with a failing engine or fake client, like the existing `UNAVAILABLE` tests.
- Deployed checks: `/healthz` and `/api/*/health` through HTTPS, then `scripts/e2e_smoke.py` against the live URL, then the same after a park and wake.

## Open and left to the builder

- Where the DNS for `oz-ai.click` lives (Route 53 or the registrar): the runbook for the certificate and the host-name record differs. **The owner decides or checks.**
- Host name: `dishfinder.oz-ai.click` (the owner's choice, 2026-12-10).
- Whether `t3.small` can build the web image; swap size; whether to use the RDS free tier if the account is eligible.
- Whether the first-time catalog restore uses `pg_dump`/`pg_restore` from the developer machine through an SSM port-forward, or a dump file copied to the instance; the builder picks the simpler one and documents it.
- The exact IAM policies (least privilege), written in the runbooks.
- The M6 deferred minors that touch M7 (grounding-guard count, smoke-script guard) are included above; the others stay deferred in `docs/plan.md`.
