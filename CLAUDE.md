# Python
__pycache__/
*.py[cod]
.venv/
venv/
.pytest_cache/
.ruff_cache/
.hypothesis/
.benchmarks/
*.egg-info/
dist/
build/

# Env and secrets
.env
.env.*
!.env.example
*.pem

# Data
data/raw/
*.parquet

# Editors / OS
.vscode/
.idea/
.DS_Store

# Claude Code local settings
.claude/settings.local.json

# Node (UI)
node_modules/

# Rule: docs/presentations/
`docs/presentations/` holds material for the mid-course presentation only. It is not a place for work.
- Do not put specs, plans, decisions, design docs or notes for milestones there.
- Do not read it for project decisions and do not link to it from work documents (`docs/spec.md`, `docs/plan.md`, `docs/decisions.md`, `docs/superpowers/`).
- Do not edit it as part of milestone work, reviews or refactors. Change it only when the user asks for presentation material.

# Rule: deferred minors are written down
A review finding, test gap or known limit that is not fixed now ("deferred minor") must be written in the repo before the work is called done, so it is not lost when the chat or session ends.
- Put each one in `docs/plan.md`, as an unchecked item under "Deferred minors" in the milestone that found it (or in the later milestone that should fix it). One line: what is wrong, where, and why it was deferred.
- A limit that affects how to read results also goes in the relevant doc (for example `docs/eval.md`).
- A deferred minor that only appears in a chat message or a PR description does not count as written down.
- Check this before offering a PR description.
