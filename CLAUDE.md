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
