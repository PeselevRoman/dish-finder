# M3: LangGraph agent, questions and free text, design

Date: 2026-12-05. Branch: `feat/m3-agent`. Source: `docs/plan.md` (M3), `docs/spec.md` §5, NFR1, NFR3, D33, D38, D44, D50, and the M2 design (`2026-12-05-m2-recommender-core-design.md`). Local-first (D38): everything runs on the dev machine; Bedrock calls from the dev machine are allowed.

## Intent and why

M2 gives a safe floor: dishes that always respect every exclusion, ranked by taste, no LLM. M3 puts the product's "brain" on top of it: an LLM that chooses among the 10 shortlisted dishes and explains each choice, asks a yes/no question when the shortlist is too spread to choose well, and understands a free-text wish ("something warm, not heavy"). The LLM never decides eligibility. Every pick goes through the M2 validator, and any failure falls back to the M2 score order. The course grades the agent graph, the fallback behaviour and the tracing, so those are first-class.

## Goals

- `POST /sessions/{id}/suggestions` runs a real LangGraph graph (`get_context`, optional `parse_intent`, `search_dishes`, agent, `validate` or `best_question`, `respond`) and returns dishes with LLM-written reasons, or a question.
- The user can type free text, request a question, and answer a question with yes or no. Each answer changes the next set.
- A timeout, bad JSON or bad IDs from the LLM never fails the request: the response is the M2 score-order set, marked `source: "fallback"`.
- Every LLM call is traced in Langfuse (cloud) with model, prompt version, input, output and token usage. Without Langfuse keys tracing is a no-op.
- CI passes with the LLM mocked (no Bedrock, no Langfuse, no network). The helper works end to end on the user's machine with the real Haiku model.

## Non-goals

- Thumbs, Rocchio update, Never show, orders, "relax preferences" (M4). UI (M5). Eval metrics and prompt tuning (M6). Deploy (M7).
- No change to Catalog or Profile. No pgvector. No second LLM model, no streaming, no LLM retries.
- Not allergy-safe (D44). Free-text exclusions are session-only taste filters, not a safety feature.

## Anti-goals (a failure even if tests pass)

- Any path that returns a dish the M2 validator did not approve, or that lets the LLM see or change the exclusions.
- A request that fails or hangs because the LLM or Langfuse is slow or down.
- LLM reasons that cite things not in the prompt (global claims, invented fields) shown as fact without the prompt forbidding it and the fallback template available.
- Tracing code that can raise into a request.

## Constraints

- Spec rules 1-4, 8, 9 (README). The Recommender reads and writes only the `recommender` schema; Catalog and Profile data comes over HTTP; no change to those services.
- All safety logic stays in code: `filter_mask` is still the only place exclusion logic lives; `validate_picks` is called unchanged. Picks from the LLM are Python `int`s from JSON (the validator ignores non-int and bool picks).
- Spec timing: 2.5 s limit per LLM call, one LLM call per user action (free text = two: parse, then agent). Cost target under $0.01 per session (checked in M6 from Langfuse token usage).
- Tests never call Bedrock or Langfuse. Real calls happen only by hand, with the user's go-ahead.
- Migrations follow D48 (`schema=current_schema()`; tests on throwaway `t_*` schemas).

## Approaches considered

1. **Real LangGraph graph with the spec's nodes (chosen).** Matches the spec, README and course requirements; routing is testable with a fake LLM node by node.
2. A plain function pipeline. Simpler, but contradicts the spec's named design and the grading criteria. Rejected.
3. An LLM tool-calling loop where the model calls `search_dishes` itself. Rejected: the model would control retrieval and filters, and the spec says the agent never decides eligibility; also more LLM calls, more latency, more cost.

Langfuse (chosen by the user, 2026-12-05): real Langfuse cloud now, SDK optional. The alternative (local log traces, Langfuse in M6) was rejected by the user.

## Design

### API

`POST /sessions/{id}/suggestions` body (all optional): `{ "free_text": str (max 300 chars), "ask": bool }`. An empty body works as before. Response:

```
{ "kind": "suggestions" | "question" | "rephrase",
  "source": "agent" | "fallback",
  "suggestions": [ ... as M2 ... ],          // kind = suggestions
  "question": { "tag": "weight:light", "text": "Something light?" },   // kind = question
  "exhausted": bool, "message": str | null }
```

- `suggestions`: M2 fields, with `reason` written by the LLM when `source` is `agent` and the pick has a usable reason, else the M2 template reason (per dish).
- `question`: nothing is marked shown; the set count does not advance.
- `rephrase`: free text could not be mapped; the session is unchanged; `message` asks the user to rephrase.
- `exhausted: true` as in M2 (no eligible dish left).

`POST /sessions/{id}/answers` body `{ "tag": "weight:light", "answer": "yes" | "no" }`. The tag must be a currently asked tag (the session's `pending_question`), else `VALIDATION`. It records the answer, then runs the graph like a suggestions request and returns the same response shape. Answers cost one LLM call (the agent), like every action.

Both routes lock the session row (`FOR UPDATE`) for the whole request, as M2 does, and write only when a set is returned. The lock is held during the LLM call (at most a few seconds); acceptable with one demo user (call: the alternative, optimistic locking, is more code for no gain here).

### Session state (migration `0002`)

New nullable-with-default columns on `session`:
- `tag_weights jsonb` default `{}`: session tag weights (`"group:value"` to float). Yes sets `+1.0`, no sets `-1.0`. This is the same map M4's thumbs will adjust ("adjust the dish's tag weights, session only").
- `asked_tags text[]` default `{}`: tags already asked (never ask the same tag twice).
- `pending_question text null`: the tag of the question shown and not yet answered.
- `intent_text text null`: the last free text (for the agent prompt).

Free-text results are merged into the existing `required_tags`, `excluded_tags`, `preferred_tags` columns (union, validated) and the stored `want_vec` is updated (see Free text). Events: `session_event` types `suggestions` (payload gains `source`), `question`, `answer`, `free_text`.

### Scoring change (small, in `search.py`)

`Context` gains `session_tag_weights: Mapping[str, float]`. The score gains `W_SESSION_TAGS * sum(weights of the dish's tags)`, `W_SESSION_TAGS = 0.5` (named constant, tuned in M6). This is score only: no eligibility logic changes, and the property tests stay valid. A "no" answer is therefore a strong demotion, not a ban (call: soft, so one answer can never empty the result; the agent still sees the answer in its prompt).

### Graph (`app/agent/graph.py`, LangGraph `StateGraph`, synchronous)

State (TypedDict): request (free_text, ask, answer), ctx, index, candidates, action, picks and reasons, question, result kind, source.

Nodes and routes:
1. `get_context`: Profile fetched, index from the provider, `Context` built exactly as M2 (fail closed, `UNAVAILABLE`). Unchanged code, called from the node.
2. If `free_text`: `parse_intent` (LLM call 1). Output is validated; if nothing maps, route straight to `respond` with `kind: "rephrase"` (no further LLM call). Else the session tags and want vector are updated in the Context, then continue.
3. `search_dishes`: M2 `search` (10 candidates).
4. Route: `ask: true` (user requested a question) goes to `best_question` with no LLM call. No candidates: `respond` with `exhausted`.
5. `agent` (LLM call): returns `recommend` with picks or `ask`.
6. `ask` goes to `best_question`; if it finds no splitting tag, or the session already had `MAX_AGENT_QUESTIONS = 3` agent-initiated questions, the graph treats the action as `recommend` using score order (the LLM is not called again). User-requested questions are not capped; if no tag splits the candidates, a user-requested question returns a normal suggestion set (`source: "agent"` is not claimed: `source: "fallback"`, no LLM call) with a short `message` saying there is nothing useful to ask.
7. `recommend` goes to `validate`: M2 `pick_suggestions` with the LLM picks as the picker. It always appends score-order picks and uses `validate_picks`, so the set is valid and reaches the requested count whatever the LLM did. Reasons are attached only for dishes the validator kept.
8. `respond` builds the response; the route persists (shown ids, events, answers, free-text state) in one transaction.

`source` is `fallback` when the agent node failed (timeout, malformed output, no usable picks, LLM not configured) or `parse_intent` failed on a free-text request that then continued without it; otherwise `agent`. Failure of `parse_intent` itself (timeout, bad JSON) gives `rephrase`: constraints are never guessed (spec).

### LLM client (`app/agent/llm.py`)

`LlmClient` protocol: `call(system: str, user: str, tool: ToolSpec, *, name: str) -> LlmResult` where `LlmResult` has the parsed tool input (a dict), token usage and latency; raises `LlmError` for any failure. The Bedrock implementation uses the Converse API with one tool and `toolChoice` forcing it (D33), `inferenceConfig={"maxTokens": 600}`, no `temperature`, a botocore config with `read_timeout=2.5`, `connect_timeout=1.0` and no retries (the 2.5 s limit is per call). Model from `BEDROCK_LLM_MODEL_ID` (a Haiku inference profile, set by the user). If it is empty, or the client cannot be built, the graph runs in fallback mode (`source: "fallback"`), so the service works without Bedrock. The client is injected via `deps.py` so tests substitute a fake.

### Prompts (`app/agent/prompts.py`)

`PROMPT_VERSION = "m3-v1"` (bumped on any prompt change; recorded on every trace). Two prompts, each a system text plus a builder for the user text.

Agent input (spec §5): the 10 candidates as `id: name, restaurant, price: tags`; session intent (required, excluded, preferred tags, free text); feedback so far (answers as "yes: weight:light", dish names already shown); long-term taste summary (favorite dish names, top positive tag weights). Output (forced tool `respond`): `{action: "recommend", picks: [{id, reason}]}` with exactly the requested count of picks or `{action: "ask"}`. Rules in the system text: reasons may cite only fields in the prompt, one short sentence, no global claims ("best in town"), never mention hidden dishes or exclusions; choose only listed ids; ask only if the candidates are too spread to recommend well (typical for a user with no favorites and no feedback). The exclusions are never in the prompt (spec).

`parse_intent` output (forced tool): `{required_tags, excluded_tags, preferred_tags}` as `group:value` lists from the closed vocabulary; the prompt lists the vocabulary groups and values (ingredients included). Output is validated in code against the vocabulary (`tags.parse_tag` plus the shared enums); unknown tags are dropped; a tag in two lists is a conflict, and the whole parse is treated as unmappable. If after validation all three lists are empty, the text is unmappable.

### `best_question` (`app/agent/question.py`, pure code)

Over the 10 candidates, for each tag present on at least 1 and at most 9 of them, not already asked and not in the session required or excluded tags, and not a tag that every candidate shares: pick the tag with the count closest to 5 (ties: higher group priority in a fixed list weight, temperature, spice, diet, cuisine, dish_type, flavor, ingredient, price; then alphabetical). Fixed text templates per group, for example `weight:light` gives "Something light?", `temperature:hot_dish` "Something hot?", `cuisine:thai` "In the mood for Thai?", `ingredient:cilantro` "Would you like cilantro in it?", `diet:vegan` "Vegan?". Template wording is the builder's. The chosen tag is stored as `pending_question` and added to `asked_tags`. Deterministic and unit-tested.

### Answers

`yes` sets the tag's session weight to `+1.0`, `no` to `-1.0` (replacing any earlier value), clears `pending_question`, records an `answer` event, then runs the graph with no free text. The agent prompt lists the answers as feedback.

### Free text

Applied by `parse_intent` plus the embedding step, both inside the request:
- Tags: merged into the session's required/excluded/preferred by union. A conflict with existing session tags (a newly required tag already excluded, or the reverse) makes the text unmappable (rephrase) rather than silently overriding.
- Want vector: the text is embedded with Titan (`amazon.titan-embed-text-v2:0`, via the `dish_embeddings` library, a path dependency like in Catalog) and blended: `want = normalize(want_old + FREE_TEXT_BLEND * text_vec)`, `FREE_TEXT_BLEND = 1.0`; with no old vector the text vector becomes the want vector. The embedding is used only if the snapshot's `embedding_model` equals the embedder's model id and dimensions match; otherwise the blend is skipped and the tags still apply (logged). Embedding failure also skips the blend (tags still apply), never fails the request.
- The blended vector is stored back on the session, so later requests use it.
- A request needs at least the tags or the vector to count as understood: tags empty and embedding failed counts as unmappable.

### Timeouts

Per LLM call 2.5 s (spec). A free-text request makes two calls, so its worst case is about 5 s plus the embedding and DB, so the web proxy's 3 s timeout would cut it (today `web/lib/proxy.ts` has one default for all services). The proxy gets a per-service timeout: 10 s for the Recommender, 3 s for the others. Small change plus a proxy test (call: needed or the free-text path would fail through the UI). A request that needs both calls and times out in both still returns the fallback set, not an error, as long as the process finishes within the proxy limit.

### Tracing (`app/tracing.py`)

The `Tracer` protocol gains `generation(name, *, model, prompt_version, input) -> context manager` yielding an object with `set_output(output, usage)`. Implementations: `NoopTracer` (default) and `LangfuseTracer` (Langfuse Python SDK v3; new dependency `langfuse`). Enabled when `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` are set (`LANGFUSE_HOST` optional, default cloud); built once at startup; flushed at shutdown. Each request is one trace; spans for graph nodes; each LLM call is a generation with model id, `PROMPT_VERSION`, input, output and token usage. Every tracer call is wrapped so any exception is logged and swallowed. Privacy note: prompts contain dish data and the user's free text and go to Langfuse cloud; acceptable for the demo (no personal data, one demo user).

### Settings (`settings.py`, `.env.example`)

`BEDROCK_LLM_MODEL_ID` (already used by Catalog; the Recommender reads the same variable), `AWS_REGION`, `AGENT_TIMEOUT_SECONDS=2.5`, `MAX_AGENT_QUESTIONS=3`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST`. `.env.example` documents the three Langfuse variables as commented lines. The README run line is unchanged (it already passes `--env-file ../../.env`).

### Dependencies (new, approved by the spec)

`langgraph`, `langfuse`, `boto3` (Bedrock client, as in Catalog's extra), `dish-embeddings[bedrock]` (path). Lockfile updated; CI installs with `uv sync --frozen` as before.

## Tests

1. **Graph routing with a fake LLM** (the spec's required tests): free text routes through `parse_intent`; `ask: true` routes to `best_question` with zero LLM calls; agent `ask` routes to `best_question`; agent `recommend` routes to `validate`; `MAX_AGENT_QUESTIONS` cap; no candidates gives `exhausted`; unmappable free text gives `rephrase` and changes nothing.
2. **Fallback tests:** timeout, malformed JSON, wrong tool input shape, picks with bad IDs, banned IDs, duplicates, non-int picks, empty picks, LLM not configured: each yields a valid score-order set with `source: "fallback"` and never an error.
3. **Safety property test extended:** the existing hypothesis tests stay; add a pipeline test where the fake agent returns hostile picks and hostile reasons through the full graph; the independent assertions (no banned, no hated, required present, excluded absent, none shown, unique, at most `count`) still hold. The agent prompt builder is tested to contain no exclusion data (a banned restaurant's name never appears).
4. **Free text:** parsing validation (unknown tags dropped, conflicts, empty), want-vector blend math, model-id mismatch skips the blend, embedding failure skips it.
5. **`best_question`:** 50/50 choice, tie-break, never repeats an asked tag, never a required/excluded tag, no splitting tag gives none, template for every group.
6. **API:** suggestions with free text, ask, answers (yes then no effect on the next set), invalid answer tag, session state persisted, events written; throwaway schemas; migration `0002` through the real-schema fingerprint guard like `0001`.
7. **Tracing:** noop by default; Langfuse tracer built only with keys; tracer exceptions never propagate; prompt version on every generation (tested against a fake Langfuse client).
8. **Web proxy:** per-service timeout test.
9. **By hand, with the user's go-ahead:** a latency probe of the chosen Haiku model (5 calls with a real prompt, report p50 and max against 2.5 s, before prompt tuning), then the end-to-end hand test through the web proxy, then a look at the traces in Langfuse.

## Calls I made (check these)

- Soft answers: yes/no change score weights (+1.0 / -1.0, `W_SESSION_TAGS = 0.5`), they do not add required/excluded tags, so an answer never empties the result.
- Free text accumulates into the session's tags (union) and the want vector; a conflicting tag makes it "rephrase".
- User-requested questions use no LLM call; agent-initiated questions are capped at 3 per session.
- A question does not advance the set count or mark anything shown.
- `source: "agent" | "fallback"` and `kind` fields in the response; the web UI (M5) will use them.
- Web proxy timeout raised to 10 s for the Recommender only.
- Session row stays locked during the LLM call.
- Langfuse SDK v3 with token usage; cost in dollars is computed in M6 from token counts (Langfuse may not know the price of an inference-profile id).
- Prompt text: the first version is written by the builder from the rules above and tuned in M6.

## Left to the builder

Exact prompt wording, template wording, module and function names inside `app/agent/`, how the Bedrock response is parsed (Converse `toolUse` block), LangGraph state typing and how dependencies are injected into nodes, the Langfuse SDK calls, migration column details, fixture shapes, and the latency-probe script.
