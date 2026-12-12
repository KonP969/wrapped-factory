---
name: wrapped-factory
description: Use when building a noir Wrapped recap from YouTube Takeout, a Hermes DB or public GitHub repos. Local, static, privacy-first.
---

# Wrapped Factory

Builds a full-screen, noir-styled "Wrapped" page (big film titles, red stamp accent) from a user's own
export, entirely locally, as a static site. Repo layout: `adapters/<source>/` (extract + fixture),
`themes/noir/<showcase>/` (page), `scripts/build_showcase.py` (build), `tests/`.

## 1. Interview (short)

Ask, one at a time, only what you need:
1. Which source? **YouTube** (Google Takeout), **Hermes** (agent `state.db`) or **GitHub** (login; public repos only) — or several.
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

## Adding a new source

Write `adapters/<source>/extract.py` (input → `data.json`, fail-closed privacy asserts) and
`make_fixture.py` (fictional data + synthetic marker), a page in `themes/noir/<source>/`, a card in
`build_showcase.py`, and tests mirroring `tests/test_fixtures.py` / `tests/test_build.py`.
