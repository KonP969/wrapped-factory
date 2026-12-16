#!/usr/bin/env python3
"""Hermes Wrapped — privacy-safe stats extractor.

Reads the Hermes state database strictly READ-ONLY and writes aggregated
statistics to a JSON file consumed by web/index.html.

PRIVACY CONTRACT
----------------
Only these columns are ever selected:
  sessions: source, started_at, ended_at, message_count, tool_call_count,
            input_tokens, output_tokens, cache_read_tokens, model, title,
            parent_session_id
  messages: role, timestamp, tool_name   (aggregated counts only)
Never selected: content, reasoning, tool payloads, system prompts, user_id,
chat_id, origin_json. Titles are published only for human sessions and only
after passing the title filter (see is_safe_title).

Usage (wrapped-factory):
  python3 -I adapters/hermes_state/extract.py --db PATH --out PATH [--skills-dir DIR]
         [--plugins-dir DIR] [--library-list FILE]
         [--denylist FILE] [--exclude-titles FILE] [--tz Europe/Warsaw] [--edition TEXT] [--synthetic]

Skill provenance (`skills_origin`, optional): with --skills-dir holding Hermes'
.bundled_manifest / .hub/lock.json / .usage.json, every ACTIVE skill (SKILL.md not
under a hidden dir such as .archive/) lands in exactly one bucket — see
classify_skill(): installed > bundled > library > agent. Only SKILL.md frontmatter
`author:` is read. Output carries counts, top-3 per bucket and the list of
installed skills/plugins — never full library or agent lists.

--db is required (no default pointing at a live Hermes database). Synthetic
fixture databases carry an empty marker table `wrapped_fixture_marker`; the
output is then flagged "synthetic": true and the page shows DANE TESTOWE.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from collections import Counter
from typing import Sequence
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
HUMAN_SOURCES = ("discord", "telegram", "cli", "tui")
MARKER_TABLE = "wrapped_fixture_marker"

SESSION_COLUMNS = (
    "source", "started_at", "ended_at", "message_count", "tool_call_count",
    "input_tokens", "output_tokens", "cache_read_tokens", "model", "title",
    "parent_session_id",
)

MONTHS_PL = ["sty", "lut", "mar", "kwi", "maj", "cze", "lip", "sie", "wrz",
             "paź", "lis", "gru"]
MONTHS_PL_NOM = ["styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec",
                 "lipiec", "sierpień", "wrzesień", "październik", "listopad",
                 "grudzień"]
MONTHS_PL_FULL = ["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca",
                  "lipca", "sierpnia", "września", "października",
                  "listopada", "grudnia"]
WEEKDAYS_PL = ["pon", "wt", "śr", "czw", "pt", "sob", "niedz"]

SOURCE_LABELS = {
    "cron": "Automaty (cron)", "subagent": "Podwładni (subagenci)",
    "discord": "Discord", "telegram": "Telegram", "cli": "CLI", "tui": "TUI",
    "oneshot": "Jednorazowe",
}

# ---------------------------------------------------------------- titles --
_TITLE_PATTERNS = [
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),                    # e-mail
    re.compile(r"(https?://|www\.)", re.I),                     # URL
    re.compile(r"\b[\w-]+\.(com|pl|io|net|org|dev|ai|app|eu)\b", re.I),
    re.compile(r"\b(sk|pk|rk)-[A-Za-z0-9_-]{8,}"),              # API keys
    re.compile(r"\b(ghp|gho|ghs|github_pat|xox[abps]|AKIA|AIza)[A-Za-z0-9_-]*"),
    re.compile(r"\b[A-Fa-f0-9]{16,}\b"),                        # hex tokens
    re.compile(r"[A-Za-z0-9+/_-]{24,}"),                        # base64-ish
    re.compile(r"\+?\d[\d\s().-]{7,}\d"),                       # phone numbers
    re.compile(r"\d{5,}"),                                      # long ids
    re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-", re.I),            # UUID
    re.compile(r"(passw|hasł|haslo|token|secret|sekret|api[ _-]?key|apikey|"
               r"klucz|bearer|credential|login|2fa|otp|pin\b|iban|pesel|"
               r"cvv|karta|card)", re.I),
]


def load_denylist(path: Path | None) -> list[str]:
    if not path or not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.append(line.lower())
    return out


def is_safe_title(title: str | None, denylist: Sequence[str] = ()) -> bool:
    """True only if a title looks free of secrets / contact data / ids."""
    if not title or not title.strip():
        return False
    t = title.strip()
    if len(t) > 120:
        return False
    if any(p.search(t) for p in _TITLE_PATTERNS):
        return False
    low = t.lower()
    if any(d in low for d in denylist):
        return False
    return True


_GENERIC_TITLE = re.compile(
    r"^\s*(wzn[oó]w|kontynu|nowa (rozmowa|sesja)|bez tytułu|untitled|new (chat|session)|resume)",
    re.I)


def is_generic_title(title: str | None) -> bool:
    """True for placeholder titles that say nothing about the case."""
    return bool(title) and bool(_GENERIC_TITLE.search(title))


def clean_title(title: str, limit: int = 60) -> str:
    t = re.sub(r"\s+", " ", title.strip())
    return t if len(t) <= limit else t[: limit - 1].rstrip() + "…"


# ---------------------------------------------------------------- models --
def model_family(model: str | None) -> str:
    m = (model or "").lower()
    if not m:
        return "Nieznany"
    if "claude" in m and "opus" in m:
        return "Claude Opus"
    if "claude" in m and "sonnet" in m:
        return "Claude Sonnet"
    if "claude" in m:
        return "Claude"
    if "gpt" in m and "sol" in m:
        return "GPT Sol"
    if "gpt" in m and "terra" in m:
        return "GPT Terra"
    if "gpt" in m and "astra" in m:
        return "GPT Astra"
    if "gpt" in m:
        return "GPT"
    if "glm" in m:
        return "GLM"
    return "Inne"


# ------------------------------------------------------------- archetype --
ARCHETYPES = {
    # key: (name, tagline)
    "cron": ("Nocny stróż",
             "Większość spraw prowadzą za Ciebie automaty — Ty pilnujesz, "
             "żeby w mieście było cicho, zanim ktokolwiek się obudzi."),
    "subagent": ("Szef wydziału",
                 "Nie biegasz po mieście sam. Rozdzielasz sprawy podwładnym "
                 "i czytasz raporty na biurku."),
    "human": ("Detektyw terenowy",
              "Większość tropów sprawdzasz osobiście — rozmowa po rozmowie."),
}
SECOND_DNA = {
    "cron": "z siatką informatorów na etacie",
    "subagent": "z wydziałem na zawołanie",
    "human": "który lubi przesłuchiwać osobiście",
}
TOOL_EPITHETS = {
    "read_file": "Czytelnik akt",
    "terminal": "Człowiek z terminalem",
    "patch": "Fałszerz poprawek",
    "search_files": "Tropiciel śladów",
    "execute_code": "Laborant",
    "web_search": "Informator z miasta",
    "browser_exec": "Agent pod przykryciem",
    "delegate_task": "Koordynator",
}


def derive_archetype(by_source: dict, top_tool: str | None,
                     skill_manage_calls: int) -> dict:
    """Deterministic 'Typ detektywa'.

    Rules (documented, in order):
      1. Group sessions into three crews: cron, subagent, human
         (discord/telegram/cli/tui). oneshot sessions are ignored.
      2. PRIMARY archetype = crew with the largest share
         (ties broken cron > subagent > human):
           cron     -> 'Nocny stróż'
           subagent -> 'Szef wydziału'
           human    -> 'Detektyw terenowy'
      3. SECOND crew (if its share >= 20%) adds a 'drugie dno' phrase.
      4. EPITHET from the most used tool (TOOL_EPITHETS, default 'Wszechstronny').
      5. Badge 'Archiwista' if skill_manage was called >= 100 times
         (the detective keeps rewriting his own playbook).
    """
    crews = {
        "cron": by_source.get("cron", 0),
        "subagent": by_source.get("subagent", 0),
        "human": sum(by_source.get(s, 0) for s in HUMAN_SOURCES),
    }
    total = sum(crews.values()) or 1
    order = ["cron", "subagent", "human"]
    ranked = sorted(order, key=lambda k: (-crews[k], order.index(k)))
    primary, second = ranked[0], ranked[1]
    name, tagline = ARCHETYPES[primary]
    shares = {k: round(v / total, 3) for k, v in crews.items()}
    full = name
    if shares[second] >= 0.20:
        full = f"{name} {SECOND_DNA[second]}"
    badges = []
    if skill_manage_calls >= 100:
        badges.append("Archiwista")
    epithet = TOOL_EPITHETS.get(top_tool or "", "Wszechstronny")
    badges.append(epithet)
    return {
        "key": primary, "name": name, "full_name": full, "tagline": tagline,
        "badges": badges, "shares": shares,
        "rule": f"największy udział: {primary} ({round(shares[primary]*100)}%), "
                f"drugi: {second} ({round(shares[second]*100)}%)",
    }


# --------------------------------------------------------------- extract --
def _local(ts: float, tz: ZoneInfo) -> datetime:
    return datetime.fromtimestamp(float(ts), tz=timezone.utc).astimezone(tz)


def count_skills(skills_dir: Path | None) -> int:
    if not skills_dir or not skills_dir.exists():
        return 0
    n = 0
    for _root, _dirs, files in os.walk(skills_dir):
        n += files.count("SKILL.md")
    return n


# ------------------------------------------------------ skill provenance --
PROVENANCE_RULE = (
    "Twoje = skille z Twojej biblioteki i te zainstalowane na Twoje polecenie (z huba albo od obcego "
    "autora); Hermes sam = napisane przez agenta; fabryczne = przyszły razem z Hermesem. Każdy aktywny "
    "skill liczony raz, przy konflikcie: zainstalowane > fabryczne > biblioteka > agent.")
PROVIDER_PLUGIN_MARKERS = ("directsdk", "subscription")
_DATE = re.compile(r"^(\d{4}-\d{2}-\d{2})")


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _date_only(v) -> str | None:
    """ISO string / epoch → 'YYYY-MM-DD' (UTC) or None."""
    if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
        try:
            return datetime.fromtimestamp(float(v), tz=timezone.utc).strftime("%Y-%m-%d")
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(v, str):
        m = _DATE.match(v.strip())
        return m.group(1) if m else None
    return None


def _frontmatter_author(skill_md: Path) -> str | None:
    """Value of `author:` in the leading --- frontmatter block (nothing else is read)."""
    try:
        with skill_md.open(encoding="utf-8", errors="replace") as fh:
            if fh.readline().strip() != "---":
                return None
            for i, line in enumerate(fh):
                if line.strip() == "---" or i > 80:
                    return None
                m = re.match(r"^author\s*:\s*(.*)$", line)
                if m:
                    return m.group(1).strip().strip("\"'") or None
    except OSError:
        return None
    return None


def active_skills(skills_dir: Path) -> dict[str, Path]:
    """name (= parent dir) → SKILL.md for active skills.

    Skips anything under a hidden directory (.archive/, .curator*, .hub/ caches…),
    i.e. archived or not-installed copies."""
    out: dict[str, Path] = {}
    for root, dirs, files in os.walk(skills_dir):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        if "SKILL.md" in files and Path(root) != skills_dir:
            out.setdefault(Path(root).name, Path(root) / "SKILL.md")
    return out


def load_name_list(path: Path | None) -> set[str]:
    if not path or not path.is_file():
        return set()
    return {ln.strip() for ln in path.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.strip().startswith("#")}


def installed_plugins(plugins_dir: Path | None) -> list[str]:
    """Plugin directories, minus hidden ones and provider plugins (name contains directsdk/subscription)."""
    if not plugins_dir or not plugins_dir.is_dir():
        return []
    return sorted(p.name for p in plugins_dir.iterdir()
                  if p.is_dir() and not p.name.startswith(".")
                  and not any(m in p.name.lower() for m in PROVIDER_PLUGIN_MARKERS))


def classify_skill(name: str, *, hub: set, bundled: set, library: set,
                   created_by, author: str | None, nested: bool = False) -> str:
    """One bucket per active skill. Precedence (first match wins):
      1. installed — in .hub/lock.json or usage created_by == 'installed'
      2. bundled   — listed in .bundled_manifest (shipped with Hermes)
      3. library   — in the owner's library list (--library-list)
      4. agent     — usage created_by == 'agent'
      5. no created_by: author contains 'Hermes' → agent; an explicit external author →
         installed; no author → agent when the skill sits in a category directory
         (skills/<category>/<name>/, where Hermes files the skills it writes), otherwise
         installed (a top-level skill the owner brought in).
    """
    if name in hub or created_by == "installed":
        return "installed"
    if name in bundled:
        return "bundled"
    if name in library:
        return "library"
    if created_by == "agent":
        return "agent"
    if author:
        return "agent" if "hermes" in author.lower() else "installed"
    return "agent" if nested else "installed"


def skills_origin(skills_dir: Path | None, plugins_dir: Path | None = None,
                  library_list: Path | None = None,
                  extra_dirs: Sequence[Path] = ()) -> dict | None:
    """Who brought each active skill in: the owner (library/installed), Hermes itself
    (agent) or the Hermes release (bundled). None when the skills dir has no
    provenance files (.bundled_manifest, .hub/lock.json, .usage.json).

    Only counts, top-3 per bucket and the full list of consciously installed
    skills/plugins are returned — never the full library or agent name lists."""
    if not skills_dir or not skills_dir.is_dir():
        return None
    manifest, lock_f, usage_f = (skills_dir / ".bundled_manifest", skills_dir / ".hub" / "lock.json",
                                 skills_dir / ".usage.json")
    if not (manifest.is_file() or lock_f.is_file() or usage_f.is_file()):
        return None
    bundled = set()
    if manifest.is_file():
        for ln in manifest.read_text(encoding="utf-8", errors="replace").splitlines():
            n = ln.split(":", 1)[0].strip()
            if n and not n.startswith("#"):
                bundled.add(n)
    lock = _read_json(lock_f) if lock_f.is_file() else None
    hub_entries = (lock or {}).get("installed") if isinstance(lock, dict) else None
    hub_entries = hub_entries if isinstance(hub_entries, dict) else {}
    usage = _read_json(usage_f) if usage_f.is_file() else None
    usage = usage if isinstance(usage, dict) else {}
    library = load_name_list(library_list)

    def u(name):
        v = usage.get(name)
        return v if isinstance(v, dict) else {}

    buckets: dict[str, list[str]] = {"library": [], "installed": [], "agent": [], "bundled": []}
    seen: set[str] = set()
    for name, md in active_skills(skills_dir).items():
        nested = md.parent.parent != skills_dir
        b = classify_skill(name, hub=set(hub_entries), bundled=bundled, library=library,
                           created_by=u(name).get("created_by"), author=_frontmatter_author(md),
                           nested=nested)
        buckets[b].append(name)
        seen.add(name)
    # Extra skill roots (e.g. ~/.agents/skills, ~/.claude/skills filled by `npx … skills install`)
    # hold only skills the owner installed; one name counted once across all roots.
    extra_dates: dict[str, str | None] = {}
    for root in extra_dirs:
        if not root or not Path(root).is_dir():
            continue
        for name, md in active_skills(Path(root)).items():
            if name in seen:
                continue
            seen.add(name)
            b = classify_skill(name, hub=set(hub_entries), bundled=bundled, library=library,
                               created_by="installed", author=None)
            buckets[b].append(name)
            try:
                extra_dates[name] = datetime.fromtimestamp(md.parent.stat().st_mtime,
                                                           timezone.utc).strftime("%Y-%m-%d")
            except OSError:
                extra_dates[name] = None

    installed = []
    for name in buckets["installed"]:
        if name in hub_entries:
            e = hub_entries[name] if isinstance(hub_entries[name], dict) else {}
            installed.append({"name": name, "source": "hub", "installed_at": _date_only(e.get("installed_at"))})
        else:
            when = extra_dates[name] if name in extra_dates else _date_only(u(name).get("created_at"))
            installed.append({"name": name, "source": "external", "installed_at": when})
    plugins = installed_plugins(plugins_dir)
    installed += [{"name": p, "source": "plugin", "installed_at": None} for p in plugins]
    installed.sort(key=lambda r: (r["installed_at"] is None, r["installed_at"] or "", r["name"]))

    def top(names):
        rows = []
        for n in names:
            c = u(n).get("use_count")
            if isinstance(c, (int, float)) and not isinstance(c, bool) and c > 0:
                rows.append({"name": n, "use_count": int(c)})
        return sorted(rows, key=lambda r: (-r["use_count"], r["name"]))[:3]

    archived = sum(1 for v in usage.values() if isinstance(v, dict)
                   and v.get("created_by") == "agent" and v.get("state") == "archived")
    return {
        "counts": {"library": len(buckets["library"]), "installed": len(buckets["installed"]),
                   "installed_plugins": len(plugins), "agent": len(buckets["agent"]),
                   "bundled": len(buckets["bundled"])},
        "installed": installed,
        "top_used": {k: top(buckets[k]) for k in ("library", "installed", "agent")},
        "agent_archived": archived,
        "rule": PROVENANCE_RULE,
    }


def season_label(first: datetime | None, last: datetime | None) -> str:
    """'Sezon 1 · sierpień–listopad 2026' computed from the data range."""
    if not first or not last:
        return "Sezon 1"
    a, b = MONTHS_PL_NOM[first.month - 1], MONTHS_PL_NOM[last.month - 1]
    if (first.year, first.month) == (last.year, last.month):
        return f"Sezon 1 · {a} {last.year}"
    if first.year == last.year:
        return f"Sezon 1 · {a}–{b} {last.year}"
    return f"Sezon 1 · {a} {first.year} – {b} {last.year}"


def extract(db_path: str, skills_dir: Path | None = None,
            denylist: Sequence[str] = (), tz_name: str = "Europe/Warsaw",
            edition: str | None = None, synthetic: bool = False,
            plugins_dir: Path | None = None, library_list: Path | None = None,
            extra_skills_dirs: Sequence[Path] = ()) -> dict:
    tz = ZoneInfo(tz_name)
    uri = f"file:{Path(db_path).resolve()}?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    try:
        # metadata only: is this a synthetic fixture database?
        marker = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (MARKER_TABLE,)).fetchone() is not None
        rows = con.execute(
            f"SELECT {', '.join(SESSION_COLUMNS)} FROM sessions "
            "WHERE started_at IS NOT NULL").fetchall()
        sessions = [dict(zip(SESSION_COLUMNS, r)) for r in rows]

        role_counts = dict(con.execute(
            "SELECT role, COUNT(*) FROM messages GROUP BY role").fetchall())
        tool_counts = Counter(dict(con.execute(
            "SELECT tool_name, COUNT(*) FROM messages "
            "WHERE tool_name IS NOT NULL AND tool_name != '' "
            "GROUP BY tool_name").fetchall()))
        # user-message timestamps, split into human vs automated sessions
        ph = ",".join("?" * len(HUMAN_SOURCES))
        human_user_ts = [r[0] for r in con.execute(
            "SELECT m.timestamp FROM messages m JOIN sessions s "
            "ON s.id = m.session_id WHERE m.role = 'user' "
            f"AND m.timestamp IS NOT NULL AND s.source IN ({ph})",
            HUMAN_SOURCES)]
    finally:
        con.close()

    n = len(sessions)
    by_source = Counter(s["source"] or "inne" for s in sessions)

    per_month = Counter()
    per_day = Counter()
    weekdays = [0] * 7
    hours_all = [0] * 24
    for s in sessions:
        d = _local(s["started_at"], tz)
        per_month[d.strftime("%Y-%m")] += 1
        per_day[d.strftime("%Y-%m-%d")] += 1
        weekdays[d.weekday()] += 1
        hours_all[d.hour] += 1

    hours_human = [0] * 24
    for ts in human_user_ts:
        hours_human[_local(ts, tz).hour] += 1

    months = []
    for key in sorted(per_month):
        y, m = key.split("-")
        months.append({"key": key, "label": MONTHS_PL[int(m) - 1],
                       "count": per_month[key]})

    busiest = None
    if per_day:
        day, cnt = sorted(per_day.items(), key=lambda kv: (-kv[1], kv[0]))[0]
        dd = datetime.strptime(day, "%Y-%m-%d")
        busiest = {"date": day, "count": cnt,
                   "label": f"{dd.day} {MONTHS_PL_FULL[dd.month - 1]} {dd.year}",
                   "weekday": WEEKDAYS_PL[dd.weekday()]}

    top_tools = [{"name": k, "count": v} for k, v in
                 sorted(tool_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:8]]

    fam = Counter(model_family(s["model"]) for s in sessions)
    models = [{"family": k, "sessions": v,
               "share": round(v / n, 3) if n else 0}
              for k, v in sorted(fam.items(), key=lambda kv: (-kv[1], kv[0]))]

    tokens = {k: int(sum((s[k] or 0) for s in sessions))
              for k in ("input_tokens", "output_tokens", "cache_read_tokens")}

    human = [s for s in sessions if s["source"] in HUMAN_SOURCES]
    longest = None
    named = [s for s in human if s["title"] and not is_generic_title(s["title"])]
    if human:
        h = sorted(named or human, key=lambda s: (-(s["message_count"] or 0),
                                                  s["started_at"]))[0]
        safe = is_safe_title(h["title"], denylist)
        dur = None
        if h["ended_at"] and h["started_at"]:
            dur = max(0, int((h["ended_at"] - h["started_at"]) // 60))
        d = _local(h["started_at"], tz)
        longest = {
            "title": clean_title(h["title"]) if safe else "[akta utajnione]",
            "redacted": not safe,
            "messages": int(h["message_count"] or 0),
            "tool_calls": int(h["tool_call_count"] or 0),
            "source": h["source"],
            "date": f"{d.day} {MONTHS_PL_FULL[d.month - 1]} {d.year}",
            "minutes": dur,
        }

    seen, titles = set(), []
    for s in sorted(human, key=lambda s: (-(s["message_count"] or 0),
                                          s["started_at"])):
        t = s["title"]
        if not is_safe_title(t, denylist) or is_generic_title(t):
            continue
        ct = clean_title(t)
        if ct.lower() in seen:
            continue
        seen.add(ct.lower())
        d = _local(s["started_at"], tz)
        titles.append({"title": ct, "source": s["source"],
                       "messages": int(s["message_count"] or 0),
                       "date": f"{d.day:02d}.{d.month:02d}.{d.year}"})
        if len(titles) >= 8:
            break

    days_active = len(per_day)
    first = _local(min(s["started_at"] for s in sessions), tz) if n else None
    last = _local(max(s["started_at"] for s in sessions), tz) if n else None

    skill_manage = int(tool_counts.get("skill_manage", 0))
    top_tool = top_tools[0]["name"] if top_tools else None

    # quiz: correct answer + 2 deterministic decoys from the ranking
    quiz = None
    if len(top_tools) >= 3:
        opts = [top_tools[0]["name"], top_tools[2]["name"],
                top_tools[min(5, len(top_tools) - 1)]["name"]]
        # deterministic shuffle: rotate by number of sessions
        r = n % 3
        opts = opts[r:] + opts[:r]
        quiz = {"options": opts, "answer": top_tools[0]["name"],
                "answer_count": top_tools[0]["count"]}

    crews = {
        "human": sum(by_source.get(s, 0) for s in HUMAN_SOURCES),
        "cron": by_source.get("cron", 0),
        "subagent": by_source.get("subagent", 0),
        "other": n - sum(by_source.get(s, 0) for s in
                         HUMAN_SOURCES + ("cron", "subagent")),
    }

    out = {
        "synthetic": bool(synthetic or marker),
        "edition": edition or season_label(first, last),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "timezone": tz_name,
        "range": {"first": first.strftime("%Y-%m-%d") if first else None,
                  "last": last.strftime("%Y-%m-%d") if last else None},
        "totals": {
            "sessions": n,
            "days_active": days_active,
            "user_messages": int(role_counts.get("user", 0)),
            "assistant_messages": int(role_counts.get("assistant", 0)),
            "tool_calls": int(sum(tool_counts.values())),
            "human_sessions": crews["human"],
            "titled_sessions": sum(1 for s in sessions if s["title"]),
        },
        "by_source": [{"source": k, "label": SOURCE_LABELS.get(k, k),
                       "count": v} for k, v in
                      sorted(by_source.items(), key=lambda kv: (-kv[1], kv[0]))],
        "crews": crews,
        "per_month": months,
        "busiest_day": busiest,
        "hours_human": hours_human,
        "hours_all": hours_all,
        "peak_hour_human": max(range(24), key=lambda h: hours_human[h])
        if any(hours_human) else None,
        "weekdays": [{"label": WEEKDAYS_PL[i], "count": weekdays[i]}
                     for i in range(7)],
        "top_tools": top_tools,
        "models": models,
        "tokens": tokens,
        "longest_human": longest,
        "skill_manage_calls": skill_manage,
        "skills_count": count_skills(skills_dir),
        "case_titles": titles,
        "quiz": quiz,
        "archetype": derive_archetype(dict(by_source), top_tool, skill_manage),
    }
    origin = skills_origin(skills_dir, plugins_dir, library_list, extra_skills_dirs)
    if origin is not None:          # brak plików pochodzenia → brak klucza → brak slajdu
        out["skills_origin"] = origin
    return out


def hide_titles(data: dict) -> dict:
    """--hide-titles: every case title → „Sprawa nr N” (N = position in case_titles); the longest
    session gets the same number when it is one of them, otherwise the next one. Counts stay."""
    alias = {}
    for i, c in enumerate(data.get("case_titles") or [], 1):
        alias.setdefault(c["title"].lower(), f"Sprawa nr {i}")
        c["title"] = alias[c["title"].lower()]
    ls = data.get("longest_human")
    if ls and not ls.get("redacted"):
        ls["title"] = alias.get(str(ls.get("title", "")).lower(), f"Sprawa nr {len(alias) + 1}")
    data["titles_hidden"] = True
    return data


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Hermes Wrapped extractor")
    ap.add_argument("--db", required=True, help="Hermes state.db (opened read-only)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--skills-dir", default=None, help="count SKILL.md files here (optional)")
    ap.add_argument("--denylist", default=str(HERE / "title_denylist.txt"))
    ap.add_argument("--plugins-dir", default=None,
                    help="Hermes plugins dir: each subdir = a plugin you installed (provider plugins "
                         "whose name contains 'directsdk'/'subscription' are skipped); optional")
    ap.add_argument("--library-list", metavar="FILE", default=None,
                    help="private file, one skill name per line = skills from your own library; "
                         "keep it out of git (e.g. showcase/hermes_library.txt); optional")
    ap.add_argument("--extra-skills-dir", action="append", default=[], metavar="DIR",
                    help="additional skill root with skills you installed yourself (e.g. "
                         "~/.agents/skills); repeatable; optional")
    ap.add_argument("--tz", default="Europe/Warsaw")
    ap.add_argument("--edition", default=None, help="override the edition label")
    ap.add_argument("--synthetic", action="store_true", help="flag output as DANE TESTOWE")
    ap.add_argument("--exclude-titles", metavar="FILE", default=None,
                    help="extra private denylist (one phrase per line, case-insensitive substring, "
                         "# comments) added on top of --denylist; keep it outside the repo")
    ap.add_argument("--hide-titles", action="store_true",
                    help="replace every session title (case titles + longest session) with „Sprawa nr N”")
    a = ap.parse_args(argv)
    if not Path(a.db).is_file():
        print(f"BŁĄD: nie ma pliku bazy: {a.db}", file=sys.stderr)
        return 2
    deny = load_denylist(Path(a.denylist))
    if a.exclude_titles:
        if not Path(a.exclude_titles).is_file():
            print(f"BŁĄD: nie ma pliku listy wykluczeń: {a.exclude_titles}", file=sys.stderr)
            return 2
        deny += load_denylist(Path(a.exclude_titles))
    for flag, val, ok in (("--plugins-dir", a.plugins_dir, Path.is_dir),
                          ("--library-list", a.library_list, Path.is_file)):
        if val and not ok(Path(val)):
            print(f"BŁĄD: {flag}: nie ma {val}", file=sys.stderr)
            return 2
    data = extract(a.db, Path(a.skills_dir) if a.skills_dir else None,
                   deny, a.tz, a.edition, a.synthetic,
                   Path(a.plugins_dir) if a.plugins_dir else None,
                   Path(a.library_list) if a.library_list else None,
                   [Path(p) for p in a.extra_skills_dir])
    if a.hide_titles:
        hide_titles(data)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"zapisano {out} — {data['totals']['sessions']} sesji, "
          f"{len(data['case_titles'])} tytułów spraw")
    return 0


if __name__ == "__main__":
    sys.exit(main())
