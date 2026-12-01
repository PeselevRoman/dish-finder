# Dish Finder — AI Food Helper

## Business
Dish Finder is an AI food helper for a Wolt-like delivery marketplace. It targets users who are hungry but undecided: they scroll through many dishes, repeat familiar orders, or leave without ordering. Cuisine and restaurant filters do not capture intent such as “something light, not pizza again.” The helper aims to turn that intent into a relevant dish quickly while helping users discover restaurants they have not tried.

**Business hypotheses:** improve helper-to-order conversion, reduce time to decision, and increase discovery of new-to-user restaurants. The demo tracks mock-order conversion, time to dish selection, session abandonment, and new-to-user restaurant selections. A single demo user cannot prove commercial impact.

## Solution and scope
The helper recommends individual dishes using code-based filtering/ranking plus retrieval-augmented LLM reranking, explanations, and free-text preference parsing. Session feedback changes current intent; mock orders update long-term preferences.

**MVP:** one preconfigured demo user; onboarding/preferences; seeded menu; recommendations; feedback; free text; basic UI; mock orders. No registration, authentication, or multi-user support. The demo profile can be reset.

**Out of scope:** payments, restaurant order submission, delivery, live availability, reviews, user-uploaded menus, and guaranteed allergy safety. Recommendations reflect catalog tags only; tags may be incomplete or incorrect. Do not present the feature as an allergy-safety tool.

## Main user flow

```mermaid
flowchart TD
    A[Demo profile: favorites and exclusions] --> B[Start helper session]
    B --> C[2 dish suggestions with reasons]
    C -->|Select dish| D[Dish details / mock order]
    D --> E[Profile saves order and updates preferences]
    C -->|👍 / 👎| F[Update session intent]
    C -->|Yes / no| G[Update session preference]
    C -->|Free text| H[LLM parses structured intent]
    F --> I[3–4 new suggestions, if available]
    G --> I
    H --> I
    I --> C
    C -->|👎 → Never show| J[Save persistent exclusion]
    J --> I
```

| Signal | Scope | Effect |
|---|---|---|
| 👍 / 👎 | Session | Adjusts vector/tag weights; does not permanently ban a dish |
| Yes / no | Session | Increases/decreases the asked-about tag's weight |
| Free text | Session | Parses required, excluded, and preferred tags |
| Mock order | Long-term | Increases preference weights for the dish's tags and restaurant |
| 👎 → Never show / Settings | Long-term | Adds or edits banned restaurants/dishes and hated ingredients |

## Service architecture

```mermaid
flowchart LR
    UI[Web UI] -->|HTTP/JSON| REC[Recommender]
    UI -->|HTTP/JSON| PROF[Profile]
    UI -->|HTTP/JSON| CAT[Catalog]
    REC -->|HTTP/JSON: menu snapshot| CAT
    REC -->|HTTP/JSON: profile and orders| PROF
    REC -->|HTTPS| LLM[(LLM API)]
    REC -. traces .-> LF[(Langfuse)]
```

| Component | Responsibility and data ownership |
|---|---|
| **Catalog (FastAPI)** | Restaurants, dishes, normalized tags, and stored dish embeddings; exposes published menu data. |
| **Profile (FastAPI)** | The demo user's favorites, persistent exclusions, soft preferences, and mock orders. |
| **Recommender (FastAPI)** | Sessions/events, in-memory retrieval index, filtering, scoring, question selection, and all user-facing LLM calls. |
| **Web UI** | Onboarding, settings, helper, dish details, and mock-order screens. |

**Ownership and data flow:** Recommender owns similarity retrieval and ranking. It loads the published dish/tag/embedding snapshot from Catalog into a NumPy in-memory index at startup and refreshes it periodically. Catalog and Profile remain their respective sources of truth. Each service accesses only its own database schema; cross-service data is obtained over HTTP.

**Embeddings:** use one fixed, versioned embedding model for dishes and user text. The seed process generates dish embeddings and stores the model identifier with each vector; Recommender uses the same model for text/query embeddings. A session vector starts from the demo user's favorite-dish embeddings and is updated by feedback. Without favorites, ranking falls back to tags and profile preferences until the user supplies intent.

## Recommendation and AI behavior

1. **Load context:** Recommender fetches the demo profile and current catalog snapshot. If Profile or Catalog is unavailable, return `UNAVAILABLE`; never ignore exclusions to keep the helper running.
2. **Filter in code:** remove dishes matching persistent exclusions (banned restaurant/dish, hated ingredient) or session-required/excluded tags.
3. **Retrieve and score in code:** cosine similarity plus weighted tag matches, long-term preferences, and a small new-to-user restaurant novelty signal. Previously shown dishes are excluded for the rest of the session. Send at most 10 eligible candidates to the LLM.
4. **LLM rerank:** the LLM sees only eligible candidates and session intent. It returns structured JSON with candidate IDs and short explanations grounded in supplied catalog fields. It may select only supplied IDs.
5. **Validate in code:** accept only unique IDs from the eligible shortlist; recheck exclusions, already-shown status, and at most one dish per restaurant per suggestion set. On timeout or invalid output, use deterministic score order. The LLM never decides eligibility.
6. **Return results:** 2 initial suggestions or 3–4 after feedback, when enough candidates exist. If none remain, explain why and offer to broaden session preferences.

**Assistant behavior:**
- **Yes/no questions:** code selects a tag that most evenly splits remaining candidates (closest to 50/50); a fixed template phrases it. Answers affect session weights only.
- **Free text:** one LLM call returns `{required_tags, excluded_tags, preferred_tags}` using the fixed vocabulary. Code applies required/excluded tags and scores preferred tags. Invalid/unmappable output is rejected and the user is asked to rephrase; constraints are never guessed.
- **Thumbs:** Rocchio-style update: `want_vec += α × dish_vec` for 👍 or `want_vec -= β × dish_vec` for 👎, followed by normalization; adjust related tag weights. Session-only.
- **Order:** UI sends the selected dish through Recommender. Recommender verifies it was shown and remains eligible, fetches canonical metadata from Catalog, then asks Profile to save the mock order and update long-term preferences.

**Fixed tag vocabulary:** `cuisine`, `diet` (vegetarian, vegan, gluten_free, kosher), `spice`, `temperature`, `weight`, `flavor`, `price`, `dish_type` (pizza, salad, soup, burger, etc.), and normalized `ingredient` values. All tags are validated against the vocabulary. Missing ingredient tags do not mean a dish is allergen-free.

## Functional requirements

| ID | Requirement |
|---|---|
| FR1 | Complete onboarding for the preconfigured demo profile with favorite dishes and persistent exclusions. |
| FR2 | View/edit favorites, soft preferences, and persistent exclusions in settings. |
| FR3 | Return 2 initial dish suggestions with reasons, when eligible dishes exist. |
| FR4 | Thumbs update session intent and return 3–4 new suggestions when available; thumbs alone never create persistent bans. |
| FR5 | Ask a yes/no question selected by information gain; the answer changes session preferences only. |
| FR6 | Parse free text into validated required, excluded, and preferred tags. |
| FR7 | Open dish details and create a mock order. |
| FR8 | Update long-term preferences after a mock order. |
| FR9 | “Never show” persists a restaurant/dish ban or hated ingredient and applies it to the next recommendation request. |
| FR10 | Never suggest the same dish twice in one session. |
| FR11 | MVP menu is seeded; menu upload and automatic enrichment are not required. |

## Non-functional requirements

| ID | Requirement |
|---|---|
| NFR1 | **Constraint enforcement:** no result conflicts with recorded persistent exclusions or session-required/excluded tags. Enforce before and after reranking; test with property-based tests. Guarantee is limited to catalog metadata, not real-world allergen safety. |
| NFR2 | **Latency:** recommendation p95 < 3 s with the LLM; deterministic fallback p95 < 500 ms. At most one LLM call per user action: free-text parsing or recommendation reranking. |
| NFR3 | **Resilience:** LLM timeout (2.5 s), invalid JSON, or invalid IDs trigger deterministic fallback. Profile/Catalog failures return structured `UNAVAILABLE`, not potentially unsafe results. |
| NFR4 | **Observability:** trace every LLM call in Langfuse (prompt/version, output, latency, tokens, cost); send service logs to CloudWatch. Do not log secrets or unnecessary personal data. |
| NFR5 | **Cost:** track model/API cost per helper session; target average < USD 0.01, subject to selected model and measured usage. Configure token and call limits. |
| NFR6 | **Scale:** local retrieval/scoring p95 < 100 ms (excluding model/network calls) with 10,000 dishes; benchmark separately. LLM sees at most 10 candidates. |
| NFR7 | **Errors/secrets:** return `application/problem+json` (RFC 9457) with stable codes `VALIDATION`, `NOT_FOUND`, `CONFLICT`, `UNAVAILABLE`. Store secrets in SSM Parameter Store, never in the repo. |

## Data model

| Entity | Key fields | Owner |
|---|---|---|
| `restaurant` | id, name, cuisine, active | Catalog |
| `dish` | id, restaurant_id, name, description, price, embedding, embedding_model, published | Catalog |
| `dish_tag` | dish_id, group, value | Catalog |
| `demo_user` | id, created_at | Profile |
| `hard_pref` | user_id, type (`banned_restaurant` / `banned_dish` / `hated_ingredient`), value, source | Profile |
| `preferable` | user_id, type (`dish` / `tag` / `restaurant`), value, weight | Profile |
| `order` | id, user_id, dish_id, created_at, mock=true | Profile |
| `session` | id, user_id, want_vec, required/excluded/preferred tags, shown_dish_ids, status | Recommender |
| `session_event` | session_id, type, payload, created_at | Recommender |

The MVP has one seeded demo user, no credentials, and no multi-user authorization. Profile commits the mock order and its preference updates together. Recommender never reads another service's tables directly.

## AWS deployment

```mermaid
flowchart TB
    U[Browser] -->|HTTPS| N[EC2: nginx + Web UI]
    subgraph VPC
      subgraph Public subnet
        N --> API[Docker Compose: Catalog, Profile, Recommender]
      end
      subgraph Private subnet
        DB[(RDS PostgreSQL<br/>schema per service)]
      end
    end
    API --> DB
    API --> CW[CloudWatch Logs]
    API --> SSM[SSM Parameter Store]
    API --> EXT[Langfuse and external LLM API]
    GH[GitHub Actions] -->|CD on merge to main| EC2[EC2 deployment]
```

- EC2 runs nginx, UI, and the three FastAPI services in Docker Compose. Only nginx is public; RDS is private and accepts connections only from the application security group.
- One RDS PostgreSQL instance has a separate schema per service. Services access only their own schema.
- The EC2 role has least-privilege CloudWatch/SSM access; LLM and Langfuse credentials are loaded from SSM at runtime.
- GitHub Actions runs CI on every PR and CD to EC2 on merge to `main`. Work in feature branches and PRs from day one; do not commit directly to `main`.

## Test plan

| Level | Coverage |
|---|---|
| Unit | Filtering, scoring, Rocchio updates, tag validation, question selection, and final LLM-output validation. |
| API/integration | Endpoints, persistence, structured errors, and HTTP communication among Recommender, Catalog, and Profile. |
| Property | Random catalogs/preferences prove no result violates constraints, even when mocked LLM returns banned, unknown, duplicate, or non-candidate IDs. |
| LLM fallback | Mock timeout, invalid JSON, and invalid IDs; verify score-only fallback and safe parser failure. |
| AI evaluation | About 20 fixed scenarios measure constraint compliance, relevance, and diversity separately. Run against the real model on demand and inspect traces in Langfuse. |
| Performance | Benchmark local retrieval/scoring with 10,000 dishes, excluding model/network latency. |
| E2E smoke | Deployed flow: onboarding → recommendations → feedback/question/free text → Never show → mock order → updated preferences. |

CI on every PR runs unit, API/integration, property, and mocked fallback tests. Real-model evaluation, performance benchmarks, and deployed E2E run separately; external dependencies are mocked in CI.

## Stretch (only after MVP works)

Admin JSON menu upload → SQS queue → container worker. The worker validates tags, generates embeddings, and writes through Catalog API. Processing is idempotent; failed messages retry up to 3 times before the DLQ. A dish is not recommended until enrichment is complete. Other stretch items: CloudWatch alarms (including DLQ depth), OpenAPI contract tests, optional LangGraph orchestration, or pgvector if the catalog outgrows the in-memory index.
