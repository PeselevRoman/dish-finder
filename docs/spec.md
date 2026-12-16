# Dish Finder: AI food helper for a Wolt-like app

**Status (2026-12-16):** the Must scope is built and deployed (M7, live since 2026-12-12). This document describes the build; where the first plan differed, the text says what was built. Stretch items (§11) are not built.

## 1. Business

- **Product:** an AI helper inside a food-delivery marketplace like Wolt.
- **Users:** hungry but undecided people. They scroll through hundreds of dishes, reorder something familiar, or close the app without ordering.
- **Problem:** cuisine and restaurant filters can't express intent like "something light, not pizza again, not from that place."
- **Goal:** turn that intent into one relevant dish quickly, and surface restaurants the user hasn't tried.

**Why a delivery platform would invest**

The platform earns a commission on every order; an undecided session that ends without an order earns nothing.

| Lever | Evidence | KPI in this system |
|---|---|---|
| Convert undecided sessions | Personalized recommendations made DoorDash users >25% more likely to order than popularity lists, in email campaigns ([VentureBeat](https://venturebeat.com/ai/doordash-sees-25-lift-from-ai-recommendations)); DoorDash's AI assistant converted 15% better on open-ended restaurant queries ([InfoQ](https://infoq.com/news/2026/07/doordash-ai-ask-assistant)) | Helper sessions ending in a mock order |
| Retention | Personalization typically drives a 10–15% revenue lift, mostly through repeat engagement ([McKinsey](https://www.mckinsey.com/business-functions/growth-marketing-and-sales/our-insights/the-value-of-getting-personalization-right-or-wrong-is-multiplying)) | Repeat helper use |
| Restaurant discovery | Dish-level suggestions surface smaller restaurants; DoorDash's GenAI-personalized carousels increased merchant discovery ([DoorDash](https://careersatdoordash.com/?p=15516)) | Picks from restaurants new to the user |
| Faster decisions | Fewer screens between "I'm hungry" and an order | Time from session start to selection; abandonment |

These are hypotheses. A single demo user can't prove commercial impact; in a real product they would be validated by an A/B test (helper vs. regular browsing).

## 2. Solution and scope

**Does:** recommends individual dishes, not restaurants. A LangGraph agent calls the services as tools: code retrieves, filters and ranks; the LLM decides whether to recommend or ask a question, and explains its picks using only retrieved dish data. Session feedback changes current intent; mock orders update long-term preferences.

**MVP**
- One preconfigured, resettable demo user. No registration, authentication or multi-user support.
- Onboarding and settings: favorites and persistent exclusions.
- Seeded menu (~1,000 dishes, ~50 restaurants) with illustrative stock photos.
- Recommendations with reasons, 👍/👎, yes/no questions, free text.
- Mock orders, basic web UI.

**Out of scope:** payments, sending orders to restaurants, delivery, live availability, reviews, user-uploaded menus, real dish photos, and allergy safety. Results reflect catalog tags only, which may be incomplete or wrong; the feature must not be presented as an allergy-safety tool.

## 3. User flow

The flow is a loop: the user can refine as many times as they like, mixing any of the three narrowing methods, until they pick a dish.

```mermaid
flowchart TD
    A[Onboarding: favorites + exclusions] --> B[Open Food Helper]
    B --> C[Agent: 2 dishes with reasons<br/>or a question if unsure]
    C -->|Select dish| D[Dish details → mock order]
    D --> E[Profile updates long-term preferences]
    C -->|👍 / 👎| F[Update session intent]
    C -->|Answer yes / no| F
    C -->|Free text| G[Parse + embed intent] --> F
    C -->|👎 → Never show| H[Save persistent ban] --> F
    F --> I[3–4 new dishes, if available]
    I --> C
```

| Signal | Scope | Effect |
|---|---|---|
| 👍 / 👎 | Session + long-term (small) | "More / less like this": moves the want vector and session tag weights, and nudges the long-term weights of the dish's cuisine, dish type and ingredients by small bounded steps (D54); a plain 👎 never bans anything |
| Yes / no answer | Session | Raises or lowers the asked tag's weight |
| Free text | Session | Required, excluded and preferred tags, plus a text embedding for retrieval |
| Mock order | Long-term | Raises weights of the dish's tags and restaurant |
| 👎 → Never show, Settings | Long-term | Bans a restaurant or dish, or marks an ingredient as hated |

Persistent bans change only through an explicit action ("Never show" or Settings). A plain 👎 never bans anything.

## 4. Service architecture

```mermaid
flowchart LR
    UI[Web UI] -->|HTTP/JSON| REC[Recommender]
    UI -->|HTTP/JSON| PROF[Profile]
    UI -->|HTTP/JSON| CAT[Catalog]
    REC -->|HTTP/JSON: menu snapshot| CAT
    REC -->|HTTP/JSON: profile, orders| PROF
    REC -->|HTTPS| LLM[(LLM API)]
    REC -. traces .-> LF[(Langfuse)]
```

| Service (FastAPI) | Responsibility | Owns |
|---|---|---|
| **Catalog** | Publishes menu data | Restaurants, dishes, normalized tags, dish embeddings, illustrative photo URLs + credits |
| **Profile** | The demo user's preferences and orders | Favorites, persistent exclusions, soft preferences, mock orders |
| **Recommender** | LangGraph agent, retrieval index, filtering, ranking, questions, all user-facing LLM calls | Sessions and session events |
| **Web UI** | Onboarding, settings, helper, dish details, mock order | — |

**Why three services:** the Recommender alone holds the LLM key, the in-memory index and the slow calls, so it can fail, scale or be redeployed without touching menu or user data. At this size a modular monolith with the same boundaries would also work and be simpler to run.

**Ownership and data flow**
- Each service reads only its own database schema; cross-service data goes over HTTP.
- The Recommender loads the published dish/tag/embedding snapshot from Catalog into a NumPy in-memory index on first use and refreshes it every 5 minutes (a failed refresh keeps the old index for up to 15 minutes, then requests get `UNAVAILABLE`). Catalog and Profile remain the sources of truth.
- Mock orders go through the Recommender, which checks the dish was shown and is still eligible, fetches canonical dish data from Catalog, then asks Profile to save the order and update preferences in one transaction.

**Embeddings:** one fixed, versioned embedding model for dishes and user text. The model is Amazon Titan Text Embeddings V2 on Bedrock (1024 dimensions, normalized). The seed stores the model identifier with each vector. A session's want vector starts from the demo user's favorite-dish embeddings and is updated by feedback and free text.

## 5. Recommendation agent (LangGraph)

```mermaid
flowchart LR
    L[get_context] --> F{free text?}
    F -->|yes| P[parse_intent · LLM] --> R
    F -->|no| R[search_dishes]
    R --> A[agent · LLM:<br/>recommend or ask?]
    A -->|ask| Q[best_question] --> O[respond]
    A -->|recommend| V[validate · code] --> O
```

**Tools.** Python functions the graph calls. They reach the services over HTTP, and all safety logic is in code.

| Tool | Does | Calls |
|---|---|---|
| `get_context` | Loads the profile, exclusions and session state. If Profile or Catalog is down, returns `UNAVAILABLE`; exclusions are never skipped to keep the helper running | Profile, Catalog |
| `search_dishes` | Embedding retrieval → filter → score → top 10 candidates (see below) | Index |
| `best_question` | Returns the tag whose yes/no split of the candidates is closest to 50/50; ingredient questions are asked only when no other group splits the candidates | Index |
| `never_show` | Saves a persistent ban | Profile |
| `record_feedback` | Records 👍/👎 and answers in the session | Recommender DB |

**`search_dishes` in detail**
1. **Filter (code):** remove dishes matching persistent exclusions (banned restaurant or dish, hated ingredient), session-required/excluded tags, and dishes already shown in this session.
2. **Score (code):** `score = 1.0·cos(want_vec, dish_vec) + 0.5·(share of the session's preferred tags the dish has) + 0.5·(session yes/no and thumb tag weights) + 0.3·long_term_prefs + 0·novelty`. The preferred tags come from this session's free text or answers, not from long-term taste. The novelty term (a bonus for restaurants the user has not ordered from) is wired but off in the MVP (weight 0, D50).
3. **Return** 10 eligible candidates: the best dish of each restaurant first, filled up to 10 with the next-best dishes.

**Agent node** (one LLM call per user action)

| Input to the LLM | Example |
|---|---|
| The 10 candidates' fields | `412: Miso soup, Tokyo Bowl — japanese, light, hot_dish, umami` |
| Session intent | required `temperature:hot_dish`; preferred `weight:light` |
| Feedback so far | 👍 Tonkotsu ramen; 👎 Margherita pizza |
| Long-term taste summary | favorites: pad thai, ramen; often orders Japanese |
| Free text, if any | "something warm, not heavy" |

- **Output:** structured JSON, either `{action: "recommend", picks: [{id, reason}]}` with 2–4 picks, or `{action: "ask"}` when the candidates are too spread to recommend well (e.g. a new user with no favorites).
- **Reasons** may cite only fields in the prompt. The prompt forbids global claims ("best in town"), because the LLM sees only 10 dishes.
- **Ask path:** `best_question` picks the tag and a fixed template phrases it ("Something light?"). The user can also request a question directly (`ask: true`): that makes no LLM call. If no useful question is left, the response is score-order dishes with the message "Nothing useful to ask right now." The agent may ask at most 3 questions per session; user-requested questions are not capped. A question never marks dishes as shown.
- **Not given to the LLM:** the other dishes (too large, already ranked out) and the exclusions (already removed).

**Validate (code)**
- Accept only unique IDs from the shortlist. Re-check exclusions and already-shown status, and allow at most one dish per restaurant per set, relaxed only when fewer than the requested number of restaurants are eligible, so a set always has the requested size when enough eligible dishes exist.
- On timeout (2.5 s per LLM call, no retries), invalid JSON, invalid IDs or any other LLM failure, fall back to score order. The response then has `source: "fallback"` (see the API notes for when `source` is meaningful).
- **The agent never decides eligibility.**
- Return 2 suggestions initially and 3 after each feedback round, when enough candidates exist. If none remain, say why and offer to relax session preferences.

**Session updates**
- **Thumbs:** Rocchio-style update, `want_vec += α·dish_vec` (👍) or `want_vec −= β·dish_vec` (👎), then normalize, and adjust the dish's tag weights. Session only.
- **Free text:** one LLM call returns `{required_tags, excluded_tags, preferred_tags}` from the fixed vocabulary. The text is also embedded (Titan) and blended into the want vector, but only when the embedding model id and dimensions match the catalog's. Unmappable output, text that conflicts with the session's existing required/excluded tags, a parse failure, or no LLM configured → `kind: "rephrase"`, nothing is saved; constraints are never guessed.
- **Yes/no answers:** `POST /sessions/{id}/answers` takes `{tag, answer}`. The tag must be the pending question. Yes stores `+1.0` and no stores `-1.0` for that tag in the session. The weights add a soft score term (`W_SESSION_TAGS = 0.5`) and never decide eligibility. Once accepted, the answer is always recorded, even if no dishes are left.
- **Cold start:** with no favorites, the agent usually asks first. It doesn't fall back to "most popular", because with one demo user there are no other users' orders to rank by.

**Recommender API notes (M3).**
- `POST /sessions/{id}/suggestions`: optional body `{free_text, ask}`. `free_text` is at most 300 characters; blank counts as absent.
- `POST /sessions/{id}/answers`: body `{tag, answer}` with `answer` `yes` or `no`. A tag that is not the pending question is a domain error.
- Every response carries `kind` (`suggestions`, `question`, `rephrase`) and `source` (`agent`, `fallback`). `source` is meaningful only for a `suggestions` response that contains dishes (`agent`: the LLM chose at least one of them; `fallback`: score order, because the LLM failed, was off, or none of its picks passed validation) and for a question the agent asked. A `rephrase` or exhausted response carries the default `"fallback"`, and the UI must not read it. A question the user asked for (`ask: true`) involves no LLM decision, although it also reports `source: "agent"`. A `question` response has `question: {tag, text}` and no dishes. A `rephrase` response has no dishes and a message; the session is unchanged.
- LLM calls are traced in Langfuse when `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` (and optionally `LANGFUSE_HOST`) are set, and are a no-op otherwise. Each generation records the prompt version (`m3-v2`) and token usage. Cost in dollars is computed in M6. The prompts contain no exclusion data.
- The web proxy allows the Recommender 10 s (other services keep the default), because free text makes two LLM calls.

**Why this is RAG**

| RAG step | In Dish Finder |
|---|---|
| Query | User intent: free text plus session feedback |
| Retrieve | Embedding search over dish records |
| Augment | The top-10 dish records go into the prompt |
| Generate | Picks + reasons grounded only in those records |

**Fixed tag vocabulary.** Enrichment and parsing output are validated against this closed list (Pydantic enums); anything else is rejected.

| Group | Allowed values |
|---|---|
| cuisine | the dataset's 20: mexican, indian, chinese, israeli, thai, american, persian, turkish, italian, georgian, peruvian, ethiopian, japanese, greek, lebanese, spanish, korean, french, vietnamese, moroccan |
| diet | vegetarian, vegan, gluten_free, kosher, halal, dairy_free, nut_free |
| spice | none, mild, medium, hot, very_hot |
| temperature | hot_dish, cold_dish |
| weight | light, heavy |
| flavor | savory, sweet, sour, umami, smoky, herby, rich |
| price | budget, mid, premium |
| dish_type | pizza, pasta, salad, soup, burger, sandwich, wrap, noodles, rice_dish, curry, stew, grilled_meat, seafood, dumplings, bread, appetizer, dessert, breakfast, other |
| ingredient | normalized names (lowercase, singular, synonyms merged: `leaves` → `leaf`, `chilli` → `chili`) that appear in at least 15 of the dataset's 10,037 dishes, minus vague names (herb, spice, vegetable, sauce, oil, water, salt, broth): 313 names (cilantro, mushroom, pork, peanut, …) |

The dataset's `tangy` flavor maps to `sour` and `spicy` maps to `savory` (heat is carried by the spice group). `middle_eastern` is not a cuisine value: the dataset uses israeli, lebanese, turkish and persian instead.

A missing ingredient tag does not mean a dish is free of that ingredient.

**Seed data**
- **Menu:** [MenuVision](https://huggingface.co/datasets/erezmelzer/MenuVision), pinned to revision `19092ed5256cd0267691e6ce964c4c899271cedb` and checked by SHA-256 (MIT, ~10k synthetic dishes with cuisine, ingredients, dietary tags, spice, flavor, price range). The seed (`python -m app.seed` in the Catalog service) takes 50 dishes per cuisine (~1,000 in all), groups them into 50 invented restaurants (the 10 largest cuisines get 3 restaurants each, the other 10 get 2), converts the price range to ILS prices, and maps the columns to the vocabulary. Dish ids are the dataset's `dish_id`.
- **Enrichment:** the dataset lacks temperature, weight and dish_type. When `BEDROCK_LLM_MODEL_ID` is set, Claude on Bedrock fills them (10 dishes per call, output validated against the vocabulary). Keyword rules are the per-dish fallback when a call or its output fails, and the default when no model is configured, so the seed also runs without Bedrock for the LLM step. Dessert dishes get no weight.
- **Dietary tags are unreliable.** About 265 dishes carry dietary tags that contradict their names (for example a "Scallop Ceviche" tagged vegan). The helper must never be presented as allergy-safe (D5, D44).
- **Embeddings:** computed with Amazon Titan Text Embeddings V2 on Bedrock (`amazon.titan-embed-text-v2:0`, 1024 dimensions, normalized; the model ID is stored with each vector), the same model the Recommender uses, not the dataset's precomputed vectors, so dishes and free text share one vector space.
- **Photos:** illustrative only. When `UNSPLASH_ACCESS_KEY` is set, the seed makes one Unsplash search per dish type (19 searches and 19 download pings, about 38 requests, under the demo limit of 50 per hour) and stores the hotlink URL, the credit text ("Photo by {name} on Unsplash") and the photographer's profile link with `utm_source=dish_finder&utm_medium=referral` (`photo_credit_url`). All dishes of one type share one photo. Without the key, and under `--dry-run`, the photo fields stay NULL and the UI (M5) shows a placeholder. Real menu data would carry each dish's own photo.

## 6. Functional requirements

| ID | Requirement |
|---|---|
| FR1 | Complete onboarding for the demo profile: favorite cuisines and persistent exclusions (dish favorites from earlier profiles stay editable in Settings) |
| FR2 | View and edit favorites, soft preferences and exclusions in settings |
| FR3 | Return 2 initial dish suggestions with reasons and photos, when eligible dishes exist |
| FR4 | 👍/👎 update session intent and also nudge long-term weights slightly (cuisine, dish type, ingredients, bounded); thumbs alone never create bans; return 3 new suggestions |
| FR5 | Refinement repeats without limit; the user can mix thumbs, questions and free text in any order |
| FR6 | The agent asks a yes/no question when candidates are too spread; the user can also request one. Answers change session preferences only |
| FR7 | Free text is parsed into validated required, excluded and preferred tags and embedded for retrieval |
| FR8 | "Never show" persists a restaurant/dish ban or hated ingredient and applies it to the next request |
| FR9 | Open dish details and create a mock order; long-term preferences update after it |
| FR10 | Never suggest the same dish twice in one session |
| FR11 | The demo profile can be reset |

## 7. Non-functional requirements

| ID | Requirement |
|---|---|
| NFR1 | **Constraint enforcement:** no result conflicts with persistent exclusions or session-required/excluded tags. Enforced before and after the agent; covered by property-based tests. The guarantee covers catalog metadata only, not real-world allergens |
| NFR2 | **Latency:** p95 < 3 s per action with the LLM; deterministic fallback p95 < 500 ms. One LLM call per action, except free text: 2 calls (parse + agent), p95 < 5 s |
| NFR3 | **Resilience:** LLM timeout (2.5 s), invalid JSON or invalid IDs → score-order fallback. Profile or Catalog failure → structured `UNAVAILABLE`, never potentially unsafe results |
| NFR4 | **Observability:** every LLM call and graph run traced in Langfuse (prompt version, output, latency, tokens, cost); service logs to CloudWatch; no secrets or unnecessary personal data in logs |
| NFR5 | **Cost:** LLM cost tracked per helper session; target average < $0.01, subject to the chosen model; token and call limits configured |
| NFR6 | **Scale:** local retrieval and scoring p95 < 100 ms with 10,000 dishes (no model or network calls); the LLM sees at most 10 candidates |
| NFR7 | **Errors and secrets:** `application/problem+json` (RFC 9457) with stable codes `VALIDATION`, `NOT_FOUND`, `CONFLICT`, `UNAVAILABLE`; secrets in SSM Parameter Store, never in the repo |
| NFR8 | **Attribution:** every displayed stock photo shows the credit text "Photo by {name} on Unsplash" and a link to the photographer's profile with UTM parameters (`photo_credit_url`), as the [Unsplash API guidelines](https://help.unsplash.com/en/articles/2511245-unsplash-api-guidelines) require |

## 8. Data model

```mermaid
erDiagram
    RESTAURANT ||--o{ DISH : serves
    DISH ||--o{ DISH_TAG : has
    DEMO_USER ||--o{ HARD_PREF : sets
    DEMO_USER ||--o{ PREFERABLE : has
    DEMO_USER ||--o{ ORDER : places
    ORDER }o--|| DISH : for
    DEMO_USER ||--o{ SESSION : opens
    SESSION ||--o{ SESSION_EVENT : logs
```

| Entity | Key fields | Owner |
|---|---|---|
| `restaurant` | id, name, cuisine, active | Catalog |
| `dish` | id, restaurant_id, name, description, price, embedding, embedding_model, photo_url, photo_credit, photo_credit_url, published | Catalog |
| `dish_tag` | dish_id, group, value | Catalog |
| `demo_user` | id, created_at | Profile |
| `hard_pref` | user_id, type (`banned_restaurant` / `banned_dish` / `hated_ingredient`), value, source (`onboarding` / `settings` / `feedback`) | Profile |
| `preferable` | user_id, type (`dish` / `tag` / `restaurant`), value, weight | Profile |
| `order` | id, user_id, dish_id, created_at, mock=true | Profile |
| `session` | id, user_id, want_vec, required_tags, excluded_tags, preferred_tags (stored as `group:value`), shown_dish_ids, status (starts as `active`), tag_weights (`group:value` → ±1.0 from yes/no answers), asked_tags, pending_question, intent_text (the applied free text), agent_questions (count of agent-initiated questions, max 3) | Recommender |
| `session_event` | session_id, type (`thumb_up`, `thumb_down`, `question`, `answer`, `free_text`, `never_show`, `pick`, `suggestions`), payload, created_at | Recommender |

The five agent columns were added by migration `0002`. Event payloads: `suggestions` has `dish_ids` and `source`; `question` has `tag` and `source`; `answer` has `tag` and `answer`; `free_text` has `text`.

**M1 HTTP endpoints.** Catalog: `GET /restaurants`, `GET /restaurants/{id}`, `GET /dishes`, `GET /dishes/{id}`, `GET /snapshot` (published dishes with tags and embeddings). Profile: `GET /profile`, `PUT /profile/favorites`, `POST /profile/hard-prefs`, `DELETE /profile/hard-prefs/{id}`, `POST /profile/preferables` (types `tag` and `restaurant` only), `POST /profile/reset`.

Profile commits a mock order and its preference updates in one transaction. Relations across services (e.g. `order.dish_id` → Catalog's `dish`) are references by ID only, with no database foreign key, because each service owns its own schema.

## 9. AWS deployment

```mermaid
flowchart LR
    U[Browser] -->|HTTPS 443| ALB[AWS ALB + ACM cert]
    ALB -->|HTTP 3000| NG
    GH[GitHub Actions] -->|CD on merge to main| NG
    subgraph VPC
      subgraph Public subnet: EC2
        NG[web: Next.js UI + /api proxy] --> API[Catalog, Profile, Recommender<br/>Docker network only]
      end
      subgraph Private subnet
        RDS[(RDS PostgreSQL<br/>schema per service)]
      end
    end
    API --> RDS
    API --> AWS[CloudWatch Logs / SSM]
    API --> EXT[LLM API, Langfuse, Unsplash]
```

- **Public entry:** an internet-facing AWS ALB terminates HTTPS (ACM certificate) and forwards to the web container on EC2 port 3000. nginx is not used (D37).
- **EC2** runs the web container (Next.js UI, and a route handler that forwards `/api/<service>/...` to the services) and the three FastAPI services in Docker Compose. Only the web container publishes a port; the services and PostgreSQL publish none.
- **RDS PostgreSQL** sits in a private subnet and accepts connections only from the application security group. One instance with a separate schema per service.
- **IAM:** the EC2 role has least-privilege CloudWatch and SSM access; LLM, Langfuse and Unsplash keys are loaded from SSM at runtime.
- **CI/CD:** GitHub Actions runs CI on every PR and deploys to EC2 on merge to `main`. All work goes through feature branches and PRs from day one.
- **M7 specifics (D64):** host name `dishfinder.oz-ai.click`, region `us-east-1`, two availability zones (two public subnets for the ALB and the instance, two private subnets for RDS), no NAT gateway, access by Session Manager (no SSH). Settings and secrets are SSM parameters under `/dish-finder/`; `deploy.sh` loads them, migrates, starts the stack and health-checks it. The `postgres` Compose service runs only under the `local-db` profile. The site is used for demos: a park routine stops EC2 and RDS between uses (`docs/runbooks/11-park-and-wake.md`).
- **Design note:** pgvector and Lambda were considered and deferred. In-memory search is instant at ~1,000 dishes (benchmarked at 10k), and one deploy target keeps CD simple. Both can be added without changing any service API.

## 10. Test plan

| Level | Coverage | How |
|---|---|---|
| Unit | Filtering, scoring, Rocchio update, tag validation, question selection, agent-output validation | pytest, fixed fixtures |
| API / integration | Endpoints, persistence, RFC 9457 errors, HTTP calls between Recommender, Catalog and Profile | FastAPI `TestClient`, test DB |
| Property | Random catalogs and preferences: no result ever violates constraints, even when the mocked LLM returns banned, unknown, duplicate or non-candidate IDs | `hypothesis` |
| Agent graph | Routing with a mocked LLM: free text → parse path; "ask" → question; "recommend" → validate | LangGraph with fake LLM |
| Fallback | Timeout, invalid JSON, invalid IDs → score order; parser failure → "please rephrase" | Mocked LLM client |
| AI evaluation | 23 fixed scenarios (18 for tuning, 5 held out), each with acceptance criteria (e.g. "vegetarian, spicy, not Italian"). Metrics: constraint compliance, **hit@2** (at least one top-2 dish meets the criteria), restaurant diversity, and ungrounded-reason rate. Each scenario runs with the agent and with score order only | Real model, on demand; results and decisions in `docs/eval.md` |
| Performance | Retrieval + scoring on 10,000 dishes, without model or network calls | pytest-benchmark |
| Browser (web) | Keyboard focus and the demo flow in a real browser | Playwright (`web/e2e`) |
| E2E smoke | Deployed flow: onboarding → suggestions → feedback, question, free text → Never show → mock order → updated preferences | After each deploy |

CI runs unit, API/integration, property, agent-graph and fallback tests on every PR, with the LLM, Langfuse and Unsplash mocked. AI evaluation, benchmarks and E2E run separately.

## 11. Scope and plan

| Must (demo at review) | Stretch (only after must is deployed) |
|---|---|
| Onboarding, settings, Never show | Menu upload → SQS → worker (idempotent, DLQ after 3 retries); a dish isn't recommended until enriched |
| LangGraph agent with tools, validation and fallback | CloudWatch alarms (5xx rate, DLQ depth) |
| Thumbs, questions, free text, iterative refinement | OpenAPI contract tests |
| Mock order → preferences update | pgvector, if the catalog outgrows the in-memory index |
| Seeded menu with illustrative photos | Real-model evaluation tracked over time |
| Langfuse tracing, RFC 9457 errors, CI on PR, CD to EC2 | |

**Plan** (AI-assisted coding; assumes spec approval by 03-12)

| Date | Milestone |
|---|---|
| 04-12 | Repo, Docker Compose, CI, CD to EC2, RDS: a merge to `main` deploys |
| 05-12 | Catalog + Profile; seed script (menu, vocabulary, embeddings, photos) |
| 06-12 | `search_dishes`, validation, fallback, Langfuse; property test written first |
| 07-12 | LangGraph agent and tools; questions; free text |
| 08-12 | Thumbs, Never show, mock orders → preferences |
| 09-12 | UI |
| 10-12 | E2E on EC2, AI evaluation, prompt and weight tuning, 10k benchmark |
| 11-12 | Buffer |
| 12-12 | Freeze, update spec, submit |

Status: every Must item is built. The M7 deploy went live on 12-12 (dates above are the original plan).
