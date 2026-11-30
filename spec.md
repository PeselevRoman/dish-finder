# Dish Finder: an AI food helper for a Wolt-like app

## 1. Business

- **Product:** a food-delivery marketplace like Wolt, where users browse many restaurants and order.
- **Users:** people who are hungry and undecided. They open the app, scroll, and either reorder the same thing or close the app without ordering.
- **Problem:** choice overload. Hundreds of dishes, and filters by cuisine or restaurant don't capture "something light, not pizza again, not from that place."
- **This project:** the **Food Helper**, which goes from "I don't know what I want" to one specific dish in under a minute.

**Business value** (hypotheses, measured by the KPIs the system logs)

| Lever | Why it matters | KPI in this system |
|---|---|---|
| Conversion of undecided sessions | DoorDash: personalized recs made users >25% more likely to order than popularity lists, in email campaigns ([VentureBeat](https://venturebeat.com/ai/doordash-sees-25-lift-from-ai-recommendations)); its AI assistant converted 15% better on open-ended restaurant queries ([InfoQ](https://infoq.com/news/2026/07/doordash-ai-ask-assistant)) | Helper sessions ending in an order |
| Retention | Personalization typically drives a 10–15% revenue lift, mostly through repeat engagement ([McKinsey](https://www.mckinsey.com/business-functions/growth-marketing-and-sales/our-insights/the-value-of-getting-personalization-right-or-wrong-is-multiplying)) | Repeat helper use per user per week |
| Merchant discovery | Suggestions surface dishes, not famous brands. DoorDash's GenAI-personalized carousels increased merchant discovery, especially for small and mid-sized businesses ([DoorDash](https://careersatdoordash.com/?p=15516), [summary](https://www.zenml.io/llmops-database/genai-powered-personalized-homepage-carousels-for-food-delivery)) | Share of orders from restaurants new to the user |
| Fewer bad orders | Bans and hated ingredients are never suggested | Bans added per 100 suggestions (should fall over time) |
| First-party preference data | Explicit likes, bans and in-the-moment wants feed recommendations elsewhere in the app | Users with completed onboarding |

## 2. Solution

**Does:** suggests specific dishes (not restaurants) that respect the user's hard constraints, lean toward their tastes, and match what they want right now. The user narrows the choice with thumbs up/down, guided yes/no questions, or free text.

**Does not:** take payments, send orders to real restaurants, handle delivery or courier logistics, track real-time menu availability, or show ratings and reviews. Restaurants and menus are seeded. "Order" creates a mock order record. Allergy safety is **not** guaranteed: hard preferences filter only on the tagged menu data.

## 3. User flow

```mermaid
flowchart TD
    A[Onboarding: hard prefs + a few favorites] --> B[Press Food Helper]
    B --> C[System: 2 suggestions from preferables + history]
    C -->|Tap a dish| O[Order page → mock order placed]
    C -->|Thumbs up / down| D[Session wants updated: more / less like this]
    D -->|optional after 👎| N[Never show: restaurant / dish / ingredient → hard prefs]
    N --> E
    D --> E[3–4 new suggestions]
    E --> C
    C -->|Assistant button| Q[Yes/No question that best splits the remaining candidates]
    Q --> D
    C -->|Free text: 'something warm, not too heavy'| P[LLM parses text into structured wants]
    P --> D
    O --> L[Profile learns: preferables updated from the order]
```

**Feedback semantics**

| Signal | Scope | Effect |
|---|---|---|
| 👍 / 👎 | Session only | "More / less like this": shifts current wants and does not change the long-term profile |
| Yes/no answer, free text | Session only | Adds or removes required tags (e.g. `hot`, `vegetarian`, `cuisine=chinese`) |
| Order placed | Long-term | Increases preferable weight for the dish's tags and restaurant |
| 👎 → "Never show" (restaurant / dish / ingredient) | Long-term | Adds to the ban/hate list immediately; the current results are refreshed |
| Edit hard prefs (settings) | Long-term | Add or remove bans and hated foods at any time |

Hard prefs change only through an explicit user action. A plain 👎 never bans anything on its own. Pressing 👎 opens an optional "Never show me…" menu (this restaurant / this dish / an ingredient picked from the dish's tags), so banning takes one extra tap.

## 4. Service architecture

```mermaid
flowchart LR
    UI[Web UI] -->|HTTP/JSON| REC[Recommender service]
    UI -->|HTTP/JSON| PROF[Profile service]
    UI -->|HTTP/JSON| CAT[Catalog service]
    REC -->|HTTP| CAT
    REC -->|HTTP| PROF
    REC -->|HTTPS| LLM[(LLM API)]
    REC -.traces.-> LF[(Langfuse)]
    CAT -->|menu.uploaded| SQS[[SQS queue + DLQ]]
    SQS --> ENR[Enrichment worker - container]
    ENR -->|HTTPS| LLM
    ENR -->|PATCH dish tags + embedding| CAT
```

| Service | Responsibility | Owns |
|---|---|---|
| **Catalog** (FastAPI) | Restaurants, dishes, and similarity search over dishes (in-memory cosine; ~1,000 dishes) | `restaurant`, `dish`, `dish_tag`, dish embeddings (float array column) |
| **Profile** (FastAPI) | Users, onboarding, preferences, and orders | `user`, `hard_pref`, `preferable`, `order` |
| **Recommender** (FastAPI) | Helper sessions, scoring, the assistant, and all user-facing LLM calls | `session`, `session_event`; the LLM API key |
| **Enrichment worker** (Python container, SQS long-polling) | Tags new dishes (cuisine, healthy, spicy, hot/cold, ingredients) and computes embeddings | No data of its own; writes through the Catalog API |
| **Web UI** | Onboarding, helper screen, order page | — |

**AI pattern:** RAG over the menu catalog. Embedding retrieval and scoring select the candidates, and the LLM reranks them and explains its picks, seeing only those retrieved dishes. Every LLM call is traced in Langfuse.

**Recommendation pipeline** (inside Recommender):

1. **Hard filter (code):** drop dishes from banned restaurants or with hated ingredients or tags. The LLM never sees filtered dishes.
2. **Retrieve + score (code):** in-memory cosine over all remaining dishes (NumPy), then on the top ~100: `score = w1·cos(want_vec, dish_vec) + w2·tag_match(session_wants) + w3·preferable_match + w4·order_history − w5·already_shown`.
3. **LLM rerank:** the top ~10 candidates plus the session context go to the LLM, which returns the top 2–4 with a one-line reason each, at most one dish per restaurant per set. If the LLM times out or returns invalid output, fall back to the score order.

**Assistant** (plain functions in the must-have scope; *stretch:* a LangGraph agent with tools `search_dishes`, `get_user_prefs`, `record_feedback`):

- **Question selection:** among the remaining candidates, find the tags whose yes/no split is closest to 50/50 (highest information gain). The LLM chooses the most natural of the top 3 and phrases it as a question.
- **Free text:** one LLM call with structured output turns the text into `{include_tags, exclude_tags, cuisines, health}`, which is merged into the session wants.
- **Thumbs:** Rocchio update, `want_vec += α·dish_vec` (👍) or `−= β·dish_vec` (👎), plus ± on the dish's tags.

**Tag vocabulary (fixed).** Enrichment output is validated against this closed list (Pydantic enums); tags outside it are rejected. Each group also maps to a natural yes/no question ("Something light?").

| Group | Allowed values |
|---|---|
| cuisine | italian, chinese, japanese, indian, mexican, middle_eastern, american, thai, … |
| diet | vegetarian, vegan, gluten_free, kosher |
| spice | none, mild, medium, hot |
| temperature | hot_dish, cold_dish |
| weight | light, heavy |
| flavor | savory, sweet, sour, umami |
| price | budget, mid, premium |
| ingredient | normalized list (cilantro, mushrooms, pork, peanuts, …) |

**Seed data.** [MenuVision](https://huggingface.co/datasets/erezmelzer/MenuVision) (MIT, ~10k synthetic dishes with cuisine, ingredients, dietary tags, spice, flavor and price range). A seed script samples ~800–1,000 dishes, groups them into ~50 invented restaurants, converts the price range to ILS prices, and maps the columns to the vocabulary. The enrichment worker adds the missing groups (temperature, weight). Embeddings are computed with the Recommender's own model, not the dataset's precomputed vectors, so dishes and free-text queries share one vector space.

## 5. Requirements

**Functional**

| # | Requirement |
|---|---|
| FR1 | A user can register and complete onboarding: hated foods, banned restaurants, favorites |
| FR2 | A user can view and edit their hard prefs and preferables in settings |
| FR2a | From a 👎, a user can ban the restaurant or dish, or mark one of the dish's ingredients as hated, in one tap; it applies immediately and in all future sessions |
| FR3 | Food Helper returns 2 initial dish suggestions, each with a reason |
| FR4 | 👍/👎 on a suggestion returns 3–4 new suggestions that reflect the feedback |
| FR5 | The assistant asks yes/no questions; each answer narrows the candidates |
| FR6 | The assistant accepts free text and turns it into session wants |
| FR7 | Tapping a suggestion opens the order page; "Order" creates a mock order |
| FR8 | Placed orders update the user's preferables |
| FR9 | An admin can upload a restaurant menu (JSON); dishes are tagged and embedded asynchronously. The initial seed data is tagged by a one-off script that reuses the worker's code |
| FR10 | A dish is never suggested twice in the same session unless the user goes back to it |

**Non-functional**

| # | Requirement |
|---|---|
| NFR1 | **Safety of hard prefs:** 0 suggestions may violate hard prefs; enforced in code and covered by tests |
| NFR2 | Latency: suggestions p95 < 3 s with the LLM, < 500 ms on the fallback path |
| NFR3 | Resilience: an LLM failure or timeout (2.5 s) falls back to score-only results; the helper never errors out |
| NFR4 | Observability: every LLM call is traced in Langfuse (prompt, output, latency, tokens, cost); service logs go to CloudWatch (*stretch:* alarms) |
| NFR5 | Structured errors: every service returns `{error: {code, message, details}}` with correct HTTP status codes |
| NFR6 | Enrichment is idempotent; failed messages go to the DLQ after 3 retries |
| NFR7 | Secrets (LLM key, DB password) live in SSM Parameter Store, never in the repo |
| NFR8 | Cost: average LLM cost per helper session is tracked and below $0.01 |
| NFR9 | Scale: helper latency, excluding the LLM call, stays < 100 ms with 10,000 dishes. LLM latency doesn't grow with the catalog (it sees only the top ~10) |

## 6. Data model

| Entity | Key fields | Owner |
|---|---|---|
| `restaurant` | id, name, cuisine, active | Catalog |
| `dish` | id, restaurant_id, name, description, price, embedding (float[]), enriched_at | Catalog |
| `dish_tag` | dish_id, group, value (from the fixed vocabulary, e.g. `spice:hot`, `ingredient:cilantro`) | Catalog |
| `user` | id, name, created_at | Profile |
| `hard_pref` | user_id, type (`banned_restaurant` / `banned_dish` / `hated_tag`), value, source (`onboarding` / `settings` / `feedback`) | Profile |
| `preferable` | user_id, type (`tag` / `restaurant`), value, weight | Profile |
| `order` | id, user_id, dish_id, created_at (mock) | Profile |
| `session` | id, user_id, want_vec, tag_weights, shown_dish_ids, status | Recommender |
| `session_event` | session_id, type (`thumb_up`, `thumb_down`, `answer`, `free_text`, `pick`), payload, ts | Recommender |

## 7. Cloud architecture (AWS)

```mermaid
flowchart TB
    U[Browser] -->|HTTPS| EC2
    subgraph VPC
      subgraph Public subnet
        EC2[EC2: Docker Compose<br/>nginx + UI, catalog, profile, recommender, enrichment worker]
      end
      subgraph Private subnet
        RDS[(RDS PostgreSQL<br/>schema per service)]
      end
    end
    EC2 --> RDS
    EC2 -->|SendMessage / ReceiveMessage| SQS[[SQS menu-enrichment + DLQ]]
    EC2 --> CW[CloudWatch Logs]
    EC2 --> SSM[SSM Parameter Store: secrets]
    GH[GitHub Actions] -->|CD on merge to main| EC2
```

- **EC2:** all FastAPI services, the enrichment worker, and the UI run in Docker Compose behind nginx, deployed by GitHub Actions on merge to `main`. The instance role grants access to SQS, SSM and CloudWatch.
- **RDS PostgreSQL:** one instance with a separate schema per service. A service reads only its own schema; anything else goes through HTTP.
- **SQS + DLQ:** asynchronous menu enrichment, so LLM tagging never blocks requests.
- **CloudWatch:** logs from every service (*stretch:* alarms on DLQ depth > 0 and on 5xx rate).
- **Design note:** pgvector and Lambda were considered and deferred. With ~1,000 dishes (benchmarked at 10k), in-memory cosine is instant, and one deployment target (EC2) keeps CD simple. Both can be swapped in without changing any service API.
- External: LLM API (OpenAI/Anthropic), Langfuse Cloud.

## 8. Test plan

| Level | What | How |
|---|---|---|
| Unit | Scoring formula, Rocchio update, question selection (info gain), hard filter, vocabulary validation | pytest with fixed fixtures |
| Benchmark | NFR9: load the full MenuVision set (~10k dishes) and measure the pipeline without the LLM | pytest-benchmark, run on demand |
| Property | **No suggestion ever violates hard prefs**, whatever the LLM returns (including a malicious rerank output) | `hypothesis`: random prefs + catalogs, LLM mocked to return banned items |
| Service | Each FastAPI service's endpoints and structured errors | `TestClient`, test DB in Docker |
| Contract (*stretch*) | Recommender ↔ Catalog/Profile calls match the OpenAPI specs | Schemas in `contracts/openapi/*.json`, validated in CI |
| Async | Enrichment handler: idempotent, bad LLM output → retry → DLQ | Handler unit tests with mocked LLM; `moto` for SQS |
| LLM fallback | Timeout or invalid JSON → score-only results | Mocked LLM client injected through dependency injection |
| AI eval (*stretch*) | ~20 scripted scenarios ("vegetarian, wants spicy, hates cilantro") → the top-3 must satisfy the scenario | Run on demand against the real LLM, results traced in Langfuse; not in CI |
| E2E smoke | Onboarding → helper → 👎 → question → order | Runs after each deploy against EC2 |

CI (GitHub Actions, every PR): lint, unit, property, service, and async tests (plus contract tests once added). All external dependencies (LLM, Langfuse, SQS) are mocked.

## 9. Scope: must / stretch

| Must (demo at review) | Stretch (only after must is deployed) |
|---|---|
| Onboarding, settings, "Never show" from 👎 | LangGraph agent wrapping the assistant functions |
| Helper: filter → score → LLM rerank with reasons, plus fallback | AI eval suite (~20 scenarios) in Langfuse |
| Thumbs (Rocchio), yes/no questions (info gain), free text | OpenAPI contract tests |
| Mock order → preferables update | CloudWatch alarms (DLQ depth, 5xx) |
| SQS enrichment worker + DLQ; seed data tagged by script | pgvector / Lambda (see design note) |
| Langfuse tracing, structured errors, CI on PR, CD to EC2 | Menu-upload admin UI (API-only in must) |

**Plan (~8 working days after approval):** D1 repo, Compose, CI/CD skeleton deployed → D2 Catalog + Profile + seed script → D3–4 Recommender pipeline + thumbs + fallback → D5 questions + free text → D6 SQS worker → D7 UI → D8 tests, tracing, buffer.
