# Menu Upload: Research Task

> **For agentic workers:** this is a research task, not an implementation plan. Its output is a short written recommendation. Do not write product code for it.

**Goal:** Find out how a restaurant should add menu items to Dish Finder, and which of the options is worth building.

**Question to answer:** how do dishes get from a restaurant into the catalog, and must that path be asynchronous?

**Why:** the catalog is seeded once from a dataset today. The roadmap item (menu upload) only makes sense once we know the realistic path and its cost.

## Options to compare

1. **Synchronous JSON endpoint** (`POST /restaurants/{id}/menus`): enrichment and embedding happen inside the request.
2. **Asynchronous endpoint with a queue:** the request returns 202; a worker enriches and publishes (the design in the earlier SQS plan, now removed from the plans folder but in git history).
3. **Batch import script** run by us for a restaurant's file (CSV or JSON), no public endpoint.

## Research steps

- [ ] **Step 1: Measure the per-dish cost.** Time the existing enrichment and embedding steps (`services/catalog/app/seed/`) on 50 dishes, with the Bedrock calls it makes. Record seconds per dish and cost per dish. **This calls Bedrock: it starts only after the owner approves the cost.** Estimate first from the seed's existing numbers, if they are recorded.
- [ ] **Step 2: Estimate a realistic upload.** A menu of 100 dishes: total time synchronous, total cost. Decide whether a request can wait that long (a web request normally cannot).
- [ ] **Step 3: List what each option needs** (new AWS resources, a new worker process, a new endpoint, ownership checks). Quote the README rule on new AWS resources: ask before adding one.
- [ ] **Step 4: Check the ownership question.** The demo has one user and no restaurant accounts. Write down who would be allowed to upload, and say so if the answer is "nobody yet".
- [ ] **Step 5: Write the recommendation** in `docs/superpowers/research/2026-12-20-menu-upload.md`: the options, the measured numbers, one recommended option, and what the owner must decide.

## Output and done when

- The recommendation file exists, with measured numbers, not estimates alone.
- The owner has read it and chosen an option. Only then is an implementation plan written.
