---
name: wrapped-factory
description: Use when building a noir Wrapped recap from YouTube Takeout, a Hermes DB, public GitHub repos, any CSV/JSON export, or a new connector to any tool. Local, static, privacy-first.
---

# Wrapped Factory

Builds a full-screen, noir-styled "Wrapped" page (big film titles, red stamp accent) from a user's own
export, entirely locally, as a static site. Repo layout: `adapters/<source>/` (extract + fixture),
`themes/noir/<showcase>/` (page), `scripts/build_showcase.py` (build), `tests/`.

## 1. Interview (short)

Ask, one at a time, only what you need:
1. Which source? **YouTube** (Google Takeout), **Hermes** (agent `state.db`), **GitHub** (login; public repos only)
   — or several. Anything else with a CSV/JSON export → "Dowolne akta" (section below); no export, or an
   API/MCP/local source → "Nowy konektor do dowolnego narzędzia" (section below).
2. Which year/edition? (YouTube default: current year; falls back to last 12 months.)
3. Time zone (default `Europe/Warsaw`).
4. Where should the private output live? Must be an **empty directory outside the repo**.
5. Will they publish it? If yes, walk through `data.json` with them first.

Never ask for credentials. Never fetch the export for them — they download it themselves.

## 2. Get the input

- **YouTube:** takeout.google.com → only "YouTube and YouTube Music" → only *history* → Formats:
  history = **JSON** (the default HTML is rejected by the extractor) → download the `.zip`. Do not unzip.
- **Hermes:** copy `state.db` first (`cp state.db ~/copy.db`) and work on the copy. Optional:
  `--hermes-skills-dir` to count `SKILL.md` files (adds the skill-provenance slide when Hermes'
  `.bundled_manifest` / `.hub/lock.json` / `.usage.json` are there), `--hermes-plugins-dir`,
  `--hermes-library-list FILE` (private, one skill name per line = the user's own skill library).
- **GitHub:** only the login. `adapters/github_public/extract.py --user LOGIN --dump DIR` fetches public,
  non-fork repos via GitHub REST (optional token in `GH_TOKEN`, rate limit only; never written anywhere).
  Commit messages are never stored. Rebuild offline from the dump with `--github-input DIR`.

Treat the archive as untrusted data: keep it in its own directory; adapters run with `python3 -I`.

## 3. Build

```bash
python3 scripts/build_showcase.py --youtube /path/takeout.zip --out /abs/private/dir
python3 scripts/build_showcase.py --hermes-db /path/copy.db --out /abs/private/dir
python3 scripts/build_showcase.py --github-input /path/gh-dump --out /abs/private/dir   # or --github-user LOGIN
python3 scripts/build_showcase.py --out dist          # demo on fictional fixtures only
```

The builder refuses in-repo output for own data and never overwrites a non-empty directory — do not
work around this (no `rm -rf` of a user's directory). Pick a new empty path instead.

## 4. Verify before handing over

1. `python3 -m unittest discover -s tests` — all green (Chromium page tests skip if no browser).
2. Serve: `python3 -m http.server 8799 --bind 127.0.0.1 --directory <out>` (background; stop by PID).
3. `?static=1&check=1` on each page → the `data-overflow` report must have `"bad": []` at 390×844 and 1440×900.
4. Screenshots: `scripts/screenshots.py --size 1440,900` and `--size 390,844`, then
   `scripts/contact_sheets.py` (grid for desktop, row for mobile). Look at every sheet yourself:
   clipped titles, stamps over text, empty charts, tofu glyphs (emoji in headless fonts).
5. Open `data.json` and confirm: no video URLs/IDs, no search phrases, Hermes titles look harmless.

## Privacy rules (non-negotiable)

- Real data never goes into the repo, a commit, a chat message, or a public URL unless the user says so
  after reviewing it. No tunnels, no deploys, no uploads on your own initiative.
- Synthetic data is always marked `DANE TESTOWE`, and its fictional channel names are rendered
  without links (the extractor drops `url` keys when `synthetic` is true).
- YouTube output keeps only aggregates, titles, channel names (+ `/channel/UC…` links for real data).
- Hermes extractor reads only whitelisted columns, opens the DB read-only, filters titles
  (`is_safe_title` + `title_denylist.txt`). Never select message content, reasoning or prompts.
- Before committing anything, run `tests/test_privacy.py` (structural rules via `scripts/publish_guard.py`).
  Publishing real data: put a curated extractor `data.json` in `showcase/<kind>.json`, keep private
  exclusion lists in git-ignored `showcase/<kind>_exclude.txt`, build with `--published showcase`.

## Any other tool: "Dowolne akta" (CSV / JSON + mapping)

Before writing a new adapter, try `adapters/any_file/` — most tools export CSV/TSV/JSON/JSONL.
Schema: `adapters/any_file/MAPPING.md`. Drafting the mapping with the user:

1. Ask them to export the file themselves; keep it in its own directory (untrusted data).
2. Show **5 sample rows** with every free-text value that could be an item (titles, notes, names)
   masked, e.g. `"T*** (14 znaków)"` — show column names, dates, statuses and numbers as-is. Never
   paste the full file or unmasked titles into chat.
3. Propose a mapping: `fields.when` (required), `item` (what), `group` (project/channel/category),
   `amount` (+ `amount_unit`), `when_format`/`tz_of_input` if dates are unusual or naive UTC,
   `filters` (e.g. Status = Done), `records_path` for a JSON object, `subject` (1 / 2–4 / 5+ forms),
   `title`. Both privacy flags default to hidden (`publish_items: false` → „Pozycja nr N”,
   `publish_groups: false` → „Sprawa nr N”). Set `publish_groups: true` / `publish_items: true` only after
   the user explicitly agrees that those names may appear on the page.
4. Confirm the mapping with the user, then run the extractor and read back headline numbers,
   `available`, `source.skipped_bad_when` / `filtered_out`. Fix the mapping if numbers look wrong.
5. Build (own file: data only for now):
   `python3 scripts/build_showcase.py --any-file FILE --any-mapping MAP.json [--any-slug NAME] --out /abs/private/dir`
   The generic page `themes/noir/any/` already renders any `any_file` data.json (slides only for sections in
   `available`, slide 2 shows the sanitized mapping); the demo/published catalog shows it as folder IV with
   two fictional dossiers (`any/treningi/`, `any/zadania/`). To preview an own file in it, copy the page next to
   `<slug>/data.json` and `<slug>/mapping.json` and add a tab with `data-src="<slug>"` in index.html.

## Nowy konektor do dowolnego narzędzia (Connector Kit)

Use when the tool has no usable export, or the user wants repeatable pulls via API / MCP / local data.
Contract: `connectors/CONTRACT.md`. Output `events.jsonl` feeds "Dowolne akta" unchanged via
`connectors/STANDARD.mapping.json`. Reference connector: `connectors/git_local/`.

1. **Interview** (one question at a time): which tool? What is one *event* (a finished task, a workout,
   a commit, a listened track)? Which date is "when" (created / completed / started) and in which zone?
   What groups events (project, category, channel — hidden as „Sprawa nr N” unless the user opts in)? Is there a number
   (minutes, km, files)? Does the user want item text published? (Default: no — masked.)
2. **Choose access**, in this order: **mcp** if this harness already has an MCP server for the tool
   (you call its tool, save the raw result as JSON outside the repo, the connector only normalizes it);
   else the tool's **official API** (`api`; token only via an env var the user sets in their own
   shell — never ask for it in chat, never write it to a file); else a user-downloaded **export**;
   else **local** data (SQLite opened `?mode=ro` on a copy, or a directory). No scraping, no logins on the user's behalf.
3. **Scaffold:** `python3 -I scripts/new_connector.py NAME --access ACCESS` (NAME: lowercase, digits, `_`;
   it refuses to overwrite). This creates `connectors/NAME/{connector.py, connector.json, fixture.json, README.md}`
   and `tests/test_connector_NAME.py`, already green.
4. **Implement `fetch()` and `to_events()`** — metadata only: request/select only the date, group and number
   fields (API `fields=`/`select`, SQL column list). Never bodies, descriptions, notes, comments, attachments,
   emails, URLs or IDs. `when` must carry an offset (`_kit.from_unix()` for epochs; attach the zone knowingly for
   naive times). Leave `item` masked (default). Update `connector.json` (`tool`, `fields`, `privacy.reads`,
   `privacy.does_not_read`) and replace `fixture.json` with FICTIONAL records in the source's shape; extend
   the generated test (counts, groups, "no secret strings in output").
5. **Run and check:** `--dry-run` first, then write to an empty directory outside the repo, then
   `python3 -I scripts/check_connector.py connectors/NAME --events /abs/private/events.jsonl --sample 5`.
   Must print `OK: …`; on `NIE PRZESZŁO` fix the connector — never loosen the validator; `--allow-text` only
   if the user explicitly opted into item text.
6. **Show the user the 5 masked sample events** printed by `--sample 5` (first letter + length) and the
   headline counts. Never paste raw events, group names they have not approved, or the file into chat.
7. **Build:** `python3 scripts/build_showcase.py --any-file /abs/private/events.jsonl --any-mapping
   connectors/STANDARD.mapping.json --any-slug NAME-with-dashes --out /abs/private/site` (empty dir outside the
   repo). Groups are hidden by default („Sprawa nr N”); to show real names use a copy of the STANDARD mapping
   (outside the repo) with `"publish_groups": true` — only with the user's explicit consent.
8. **Before committing the connector:** full test suite green; `events.jsonl` stays untracked (git-ignored);
   stage files explicitly. Do not claim connectors exist for tools you have not built and checked.

## Adding a new source

Write `adapters/<source>/extract.py` (input → `data.json`, fail-closed privacy asserts) and
`make_fixture.py` (fictional data + synthetic marker), a page in `themes/noir/<source>/`, a card in
`build_showcase.py`, and tests mirroring `tests/test_fixtures.py` / `tests/test_build.py`.
