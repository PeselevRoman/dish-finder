# Dish Finder: AI food helper for a Wolt-like app

## 1. Business

- **Users:** undecided delivery-app users who scroll, reorder or leave; filters can't express "something light, not pizza again."
- **Goal:** turn that intent into one relevant dish fast and surface restaurants the user hasn't tried.
- **Hypotheses:** higher conversion, faster decisions, more new-to-user restaurants. Tracked: mock-order conversion, time to selection, abandonment, new-restaurant picks.

## 2. Solution and scope

- **Does:** recommends individual dishes. Code filters and ranks; an LLM reranks with reasons (RAG over the menu) and parses free text.
- **MVP:** one resettable demo user (no auth), onboarding/settings, seeded menu, recommendations, feedback, free text, basic UI, mock orders.
- **Out of scope:** payments, real orders, delivery, live availability, reviews, menu upload, allergy safety (tags may be incomplete).

## 3. User flow

**Onboarding** (favorites, exclusions) → **2 dishes with reasons** → narrow with **👍/👎**, a **yes/no question** or **free text** → **3–4 new dishes** → **select** → mock order.

| Signal | Scope | Effect |
|---|---|---|
| 👍/👎, yes/no, free text | Session | Adjust want vector and tag weights; never ban |
| Mock order | Long-term | Raise weights of the dish's tags and restaurant |
| 👎 → Never show, Settings | Long-term | Ban restaurant / dish or hated ingredient |

## 4. Service architecture

```mermaid
flowchart TB
    UI[Web UI] --> CAT[Catalog] & REC[Recommender] & PROF[Profile]
    REC -->|menu snapshot| CAT
    REC -->|profile, orders| PROF
    REC --> LLM[(LLM API + Langfuse)]
```

- **Catalog:** menu data. Owns restaurants, dishes, tags, embeddings.
- **Profile:** demo user's preferences. Owns favorites, exclusions, soft prefs, mock orders.
- **Recommender:** ranking + all LLM calls. Owns sessions/events and a NumPy index refreshed from Catalog.
- All FastAPI over HTTP/JSON; each service reads only its own schema.

## 5. Recommendation pipeline

1. **Load** profile + catalog. Either down → `UNAVAILABLE`; exclusions are never skipped.
2. **Filter (code):** exclusions and session required / excluded tags.
3. **Score (code):** cosine(want, dish) + tags + long-term prefs + novelty; shown dishes removed; top 10 → LLM.
4. **LLM rerank:** JSON of candidate IDs with grounded reasons.
5. **Validate (code):** shortlist IDs only, exclusions re-checked, one dish per restaurant; timeout / bad output → score order. **The LLM never decides eligibility.**

- **Questions:** tag closest to a 50/50 split, phrased by a template. **Thumbs:** `want ± α·dish`, normalized.
- **Free text:** one LLM call → required / excluded / preferred tags from a fixed vocabulary (cuisine, diet, spice, temperature, weight, flavor, price, dish_type, ingredient); unmappable → ask to rephrase.

## 6. Requirements

| Functional | Non-functional |
|---|---|
| Onboarding + settings; Never show persists a ban | **0 results violate exclusions**, checked before and after rerank |
| 2 initial dishes; 3–4 after feedback; no repeats | p95 < 3 s with LLM, < 500 ms fallback; ≤ 1 LLM call per action |
| Yes/no question by information gain | LLM timeout (2.5 s) / bad output → fallback; Langfuse traces |
| Free text → validated tags | < $0.01 per session; < 100 ms ranking at 10k dishes |
| Mock order updates preferences | RFC 9457 errors; secrets in SSM; logs to CloudWatch |

## 7. Data model

| Entity | Key fields | Owner |
|---|---|---|
| restaurant → dish → dish_tag | price, embedding + model; tag group/value | Catalog |
| demo_user → hard_pref, preferable, order | ban type/value; weight; dish_id | Profile |
| session → session_event | want_vec, tag sets, shown IDs; event payload | Recommender |

## 8. AWS deployment

```mermaid
flowchart LR
    GH[GitHub Actions] -->|CD| EC2
    U[Browser] -->|HTTPS| EC2[EC2: nginx + UI + 3 services]
    EC2 --> RDS[(RDS, private)]
    EC2 --> AWS[CloudWatch / SSM]
```

Only nginx is public; RDS accepts the app security group only; least-privilege EC2 role. CI on every PR, CD on merge to `main`.

## 9. Test plan

- **Unit + API:** filter, scoring, Rocchio, tag and LLM-output validation; endpoints and service calls.
- **Property:** mocked LLM returns banned / unknown / duplicate IDs → still no violations.
- **Fallback:** timeout, bad JSON, bad IDs → score order.
- **On demand:** ~20 real-model eval scenarios; 10k-dish benchmark; E2E on the deployed app.
- CI runs the first three on every PR, with external services mocked.

**Stretch:** menu upload → SQS → worker + DLQ, alarms, contract tests, LangGraph, pgvector.
