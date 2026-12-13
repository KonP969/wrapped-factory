# AGENTS.md — wrapped-factory

Instructions for coding agents (Hermes, Claude Code, Codex, …) working in this repo.

- Main workflow (interview → input → build → verify) and privacy rules: `skills/wrapped-factory/SKILL.md`.
- **Connect any tool** (API, MCP server, export, local data): follow the recipe
  "Nowy konektor do dowolnego narzędzia" in `skills/wrapped-factory/SKILL.md`. Contract:
  `connectors/CONTRACT.md`; scaffold `scripts/new_connector.py`; validator `scripts/check_connector.py`;
  reference connector `connectors/git_local/`.
- Python standard library only; user-facing text in Polish.
- Tests: `python3 -m unittest discover -s tests` (set `WF_CHROME` to a headless Chromium for page tests).
- Real user data (exports, `events.jsonl`, `data.json`) never goes into the repo, a commit or chat;
  output goes to an empty directory outside the repo. Stage files explicitly (no `git add -A`).
