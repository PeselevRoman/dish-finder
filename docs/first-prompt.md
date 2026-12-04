# First prompt for Claude Code

Paste this as your first message in Claude Code, from the repo root:

---

Read `CLAUDE.md`, then `docs/spec.md`, `docs/decisions.md` and `docs/plan.md`.

We're starting milestone **M0** on a new branch `feat/m0-skeleton`.

Before writing any code:
1. Summarize in 5 bullets what you understood about the architecture and the non-negotiable rules.
2. Ask me to settle the 4 open decisions in `docs/decisions.md` (LLM provider, embedding model, frontend, dependency tool). Suggest a default for each, with one line of reasoning.

After I answer, record the choices in `docs/decisions.md`, then build M0 task by task. Commit after each task with a clear message. When M0's "done when" check passes locally, tell me what I need to set up in AWS and GitHub (secrets, EC2, RDS, SSM) before the CD workflow can run.
