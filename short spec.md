# Dish Finder: AI food helper for a Wolt-like app

## 1. Business

- **Product:** food-delivery marketplace (like Wolt). **Users:** hungry, undecided people facing hundreds of dishes.
- **Problem:** filters by cuisine or restaurant can't express "something light, not pizza again, not from that place", so users scroll, reorder the same thing, or leave.
- **Value:** personalized recs made DoorDash users >25% more likely to order ([VentureBeat](https://venturebeat.com/ai/doordash-sees-25-lift-from-ai-recommendations)); personalization typically lifts revenue 10–15% ([McKinsey](https://www.mckinsey.com/business-functions/growth-marketing-and-sales/our-insights/the-value-of-getting-personalization-right-or-wrong-is-multiplying)). KPI: share of helper sessions ending in an order.

## 2. Solution

- **Does:** suggests specific dishes that respect hard bans, lean toward the user's tastes and match what they want now. The user narrows with 👍/👎, yes/no questions or free text.
- **Does not:** payments, real orders, delivery, live availability, reviews. Menus are seeded; "Order" creates a mock record. Not an allergy-safety guarantee.

## 3. User flow

**Onboarding** (bans, favorites) → **Food Helper**: 2 dishes with reasons → **narrow** with 👍/👎, a yes/no question or free text ("warm, not heavy") → 3–4 new dishes → **pick** → mock order → profile learns.

| Signal | Scope | Effect |
|---|---|---|
| 👍 / 👎 | Session | More / less like this; never bans by itself |
| Answer, free text | Session | Adds / removes required tags |
| 👎 → "Never show" (restaurant / dish / ingredient) | Permanent | Adds a hard ban |
| Order placed | Permanent | Raises weight of the dish's tags and restaurant |

## 4. Service architecture

```mermaid
flowchart LR
    UI[Web UI] --> REC[Recommender]
    UI --> PROF[Profile]
    UI --> CAT[Catalog]
    REC --> CAT
    REC --> PROF
    REC --> LLM[(LLM + Langfuse)]
    CAT --> SQS[[SQS + DLQ]] --> ENR[Enrichment worker] --> CAT
```

| Service | Responsibility | Owns |
|---|---|---|
| Catalog | Restaurants, dishes, similarity search | restaurants, dishes, tags, embeddings |
| Profile | Onboarding, preferences, orders | users, bans, preferables, orders |
| Recommender | Sessions, scoring, assistant | sessions, events; LLM key |
| Enrichment worker | Tags + embeds new dishes from SQS | nothing; writes via Catalog API |

**AI (RAG over the menu):**
1. **Filter (code):** remove banned and hated dishes; the LLM never sees them.
2. **Score (code):** cosine(want vector, dish) + tag match + taste profile + history − already shown.
3. **LLM rerank:** top 10 → best 2–4 with reasons; on timeout, fall back to score order.

- **Assistant:** each question asks about the tag that splits the remaining dishes closest to 50/50; free text is mapped by the LLM to a fixed tag vocabulary (cuisine, diet, spice, temperature, weight, flavor, ingredient); thumbs move the want vector toward / away from the dish.
- **Data:** [MenuVision](https://huggingface.co/datasets/erezmelzer/MenuVision) (MIT): ~1,000 dishes in ~50 invented restaurants.

## 5. Requirements

| Functional | Non-functional |
|---|---|
| Onboarding; edit bans and favorites | **0 suggestions violate bans** (code + tests) |
| Helper returns 2 dishes with reasons | p95 < 3 s; < 500 ms on fallback |
| 👍/👎 returns 3–4 new dishes | LLM failure never breaks the helper |
| Questions and free text narrow results | Every LLM call traced (Langfuse) |
| "Never show" from 👎; mock order updates profile | < 100 ms without LLM at 10k dishes |
| Menu upload tagged asynchronously | Idempotent worker + DLQ; secrets in SSM |

## 6. Data model

| Entity | Key fields | Service |
|---|---|---|
| restaurant → dish → dish_tag | name, price, embedding; tag group + value | Catalog |
| user → hard_pref, preferable, order | ban type + value; tag/restaurant weight; dish_id | Profile |
| session → session_event | want vector, shown dishes; thumb / answer / text / pick | Recommender |

## 7. Cloud architecture

```mermaid
flowchart LR
    GH[GitHub Actions] -->|CD| EC2
    U[Browser] --> EC2[EC2: Docker Compose<br/>all services + nginx]
    EC2 --> RDS[(RDS PostgreSQL)]
    EC2 <--> SQS[[SQS + DLQ]]
    EC2 --> CW[CloudWatch / SSM]
```

- One PostgreSQL schema per service; services share data only over HTTP.
- pgvector and Lambda deferred: in-memory search is instant at this size.

## 8. Test plan

| Test | What |
|---|---|
| Property (`hypothesis`) | No suggestion ever violates bans, even if the LLM returns banned dishes |
| Unit | Scoring, thumbs update, question choice, vocabulary validation |
| Failure paths | LLM timeout / bad JSON → score order; worker retry → DLQ (`moto`) |
| Benchmark | Pipeline < 100 ms on 10k dishes |
| E2E smoke | Onboarding → helper → 👎 → order, after each deploy |

CI runs all but benchmark and E2E on every PR, with LLM and AWS mocked. **Stretch:** LangGraph agent, AI eval set, contract tests, alarms.
