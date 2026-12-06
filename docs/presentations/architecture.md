# Architecture (as built, through M4)

This document shows the system as the code has it after M4 and lists what differs from `docs/spec.md`. The spec stays the authority for requirements; this file is the picture for showing it. The web proxy is built (M3); M5 (web UI), M6 (eval) and M7 (AWS deploy) are not built yet.

## 1. Services

```mermaid
flowchart LR
    subgraph Client
        WEB["Web (Next.js 15)<br/>proxy /api/&lt;service&gt;/... (UI: M5, not built)"]
    end

    subgraph Services["FastAPI services (Python 3.12)"]
        REC["Recommender<br/>sessions, agent, feedback, orders"]
        PROF["Profile<br/>favorites, bans, preferables, orders"]
        CAT["Catalog<br/>restaurants, dishes, tags, embeddings"]
    end

    subgraph PG["PostgreSQL 18, one schema per service"]
        DBR[("recommender<br/>session, session_event")]
        DBP[("profile<br/>hard_pref, preferable, order")]
        DBC[("catalog<br/>dish, restaurant, tag")]
    end

    subgraph AWS["AWS Bedrock"]
        LLM["Claude Haiku 4.5<br/>Converse, forced tool use"]
        EMB["Titan Text Embeddings V2<br/>1024 dims"]
    end

    LF[("Langfuse<br/>traces, no-op without keys")]

    WEB -->|"3 s timeout"| PROF
    WEB -->|"3 s timeout"| CAT
    WEB -->|"10 s timeout"| REC

    REC -->|"GET /snapshot (cached index, TTL 5 min)<br/>GET /dishes/id (order)"| CAT
    REC -->|"GET /profile<br/>POST /profile/hard-prefs (Never show)<br/>POST /profile/orders (order)"| PROF
    REC -->|"2.5 s per call, no retries"| LLM
    REC -->|"1.0 s, free text only"| EMB
    REC -.->|traces| LF

    REC --- DBR
    PROF --- DBP
    CAT --- DBC

```

Each service reads only its own schema. Cross-service data goes over HTTP, and the Recommender fails closed: a Profile or Catalog error is a 503 `UNAVAILABLE`, never a result built without exclusions.

## 2. Agent graph (one `/suggestions`, `/answers`, `/feedback` or `/never-show` call)

```mermaid
flowchart TD
    S([start]) --> GC[get_context<br/>Profile + index + session]
    GC -->|free text| PI[parse_intent<br/>LLM, 2.5 s]
    GC -->|no free text| SD
    PI -->|unmappable or failed| R
    PI -->|tags + Titan blend| SD[search_dishes<br/>filter_mask, score, shortlist 10]
    SD -->|nothing eligible| R
    SD -->|ask: true| BQ[best_question<br/>no LLM]
    SD --> AG[agent<br/>LLM picks or asks, 2.5 s]
    AG -->|action ask| BQ
    AG --> V[validate<br/>re-check filter_mask, ids, one per restaurant]
    BQ -->|question found| R
    BQ -->|none left| V
    V --> R[respond<br/>suggestions, question, rephrase or exhausted]
    R --> E([end])
```

Any LLM failure inside `agent` or `validate` falls back to score order (`source: "fallback"`). For `/feedback` and `/never-show` the agent may not ask: an `ask` answer is treated as a score-order recommend.

## 3. Feedback, Never show, order and relax (M4)

```mermaid
sequenceDiagram
    actor U as User
    participant R as Recommender
    participant P as Profile
    participant C as Catalog

    U->>R: POST /sessions/{id}/feedback (dish, up or down)
    R->>R: Rocchio on want_vec, adjust session tag_weights
    R->>P: GET /profile (fresh exclusions)
    R-->>U: 3 new suggestions or exhausted (never a question)

    U->>R: POST /sessions/{id}/never-show (dish, scope)
    R->>P: POST /profile/hard-prefs (source feedback; 409 is success)
    R->>P: GET /profile
    R-->>U: 3 new suggestions without the ban (never a question)

    U->>R: POST /sessions/{id}/orders (dish)
    R->>R: dish was shown?
    R->>P: GET /profile
    R->>R: still eligible? (filter_mask, no shown, no session tags)
    R->>C: GET /dishes/{id} (canonical restaurant and tags)
    R->>P: POST /profile/orders
    P->>P: one transaction: order row, tag and restaurant weights +0.25 (cap 2.0)
    R-->>U: 201 order id

    U->>R: POST /sessions/{id}/relax
    R->>R: clear required, excluded and negative weights (Profile bans stay)
    R-->>U: session
```

Each `/feedback` and `/never-show` call writes a `feedback` or `never_show` event and a `suggestions` event for the returned set.

## 4. What changed since `docs/spec.md`

| Area | Spec | As built |
|---|---|---|
| LLM | "LLM API" | Claude Haiku 4.5 on Bedrock via Converse with forced tool use (`us.anthropic.claude-haiku-4-5-20251001-v1:0`) |
| Embeddings | Titan V2, used for dishes and user text | Same; the query embedding is blended into the want vector only when the model id and dimensions match the index |
| Agent | LangGraph agent | Seven nodes (section 2); at most 3 agent questions per session; prompt version `m3-v2` |
| Question choice | `best_question` picks a tag | Prefers non-ingredient tags, so the cold-start question is no longer "parsley" |
| Free-text parsing | Tags from free text | Parser normalizes spacing and case around the colon (Haiku returned "temperature: hot_dish"); `parse_tag` itself stays strict |
| API shape | `kind`, `source` | `POST /sessions/{id}/suggestions` (optional `free_text` up to 300, `ask`), `POST .../answers {tag, answer}`; answers are soft ±1.0 session weights |
| M4 endpoints | "Thumbs, Never show, order" | `/feedback`, `/never-show`, `/orders`, `/relax` on the Recommender; `POST /profile/orders` on Profile |
| Rocchio | `want_vec ± α/β·dish_vec` | α = β = 0.4, tag step ±0.5, tag weights clamped to [-1, 1] (constants in `app/feedback.py`) |
| Order learning | "raises weights of the dish's tags and restaurant" | +0.25 per order, capped at 2.0 (constants in Profile `app/orders.py`); an order never lowers a higher existing weight; favorites untouched |
| Feedback and Never show results | "3-4 new suggestions after feedback" | Always `kind: suggestions` (or exhausted), never a question, even if the agent answers `ask`; each call also records a `suggestions` event |
| Thumbs in the prompt | not specified | Thumbs weights feed the score but are not shown to the agent as answers; only tags the user was asked appear under "Answers so far" |
| Relax | "offer to relax session preferences" | Clears required and excluded tags and negative weights; never touches Profile bans |
| Never show | "persists a ban" | Scope restaurant, dish or ingredient; ingredient must be on the dish; an existing ban counts as success |
| Timeouts | LLM 2.5 s | Plus embedder 1.0 s, web proxy 10 s for the Recommender and 3 s for the others |
| Tracing | Langfuse | Real when `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` are set, no-op otherwise |
| Cost | not specified | About $0.009–$0.012 per session against a $0.01 target; levers recorded in the M6 plan |
| Session tables | `session`, `session_event` | Session also stores `tag_weights`, `asked_tags`, `pending_question`, `intent_text`, `agent_questions`; events are `suggestions`, `question`, `answer`, `free_text`, `feedback`, `never_show`, `order`, `relax` |
| Demo user | one demo user | `USER_ID = 1` is hard-coded in Profile and Recommender |
| Not built yet | UI, eval, deploy | M5 web UI, M6 eval and cost check, M7 AWS deploy (CD, compose env vars, refresh backoff, DB outage mapped to 503) |

Decisions behind these rows are in `docs/decisions.md` (D51 for M3, D52 for M4).
