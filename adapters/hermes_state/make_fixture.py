#!/usr/bin/env python3
"""Syntetyczna baza Hermes (state.db) do podglądu i testów Hermes Wrapped.

NIE są to prawdziwe dane. Baza ma wyłącznie kolumny, które czyta
adapters/hermes_state/extract.py, plus pustą tabelę-znacznik
`wrapped_fixture_marker` (ekstraktor oznacza wtedy wynik jako DANE TESTOWE).
Tytuły sesji są wymyślone, po polsku; „sezon” trwa ~4 miesiące (sierpień–listopad).

Użycie:
  python3 adapters/hermes_state/make_fixture.py --out /tmp/hermes-fixture/state.db \
      [--skills-out /tmp/hermes-fixture/skills] [--seed 11]
"""
from __future__ import annotations

import argparse
import random
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

MARKER_TABLE = "wrapped_fixture_marker"

SCHEMA = f"""
CREATE TABLE sessions (
  id TEXT PRIMARY KEY, source TEXT, model TEXT, parent_session_id TEXT,
  started_at REAL, ended_at REAL, message_count INTEGER, tool_call_count INTEGER,
  input_tokens INTEGER, output_tokens INTEGER, cache_read_tokens INTEGER, title TEXT);
CREATE TABLE messages (
  id INTEGER PRIMARY KEY, session_id TEXT, role TEXT, tool_name TEXT, timestamp REAL);
CREATE TABLE {MARKER_TABLE} (note TEXT);
"""

# sesje na miesiąc (sezon rośnie: agent wchodzi w kolejne nawyki)
MONTHS = [(2026, 8, 170), (2026, 9, 260), (2026, 10, 360), (2026, 11, 450)]
SOURCES = [("discord", 38), ("telegram", 11), ("cli", 6), ("tui", 3),
           ("cron", 24), ("subagent", 16), ("oneshot", 2)]
MODELS = [("claude-opus-5-5", 41), ("gpt-6.1-sol", 24), ("claude-sonnet-5-5", 14),
          ("gpt-5.6-terra", 12), ("z-ai/glm-5.3-flash", 9)]
TOOLS = [("terminal", 25), ("read_file", 21), ("patch", 12), ("search_files", 9),
         ("execute_code", 8), ("browser_exec", 6), ("web_search", 5), ("write_file", 5),
         ("skill_view", 4), ("delegate_task", 3), ("skill_manage", 2)]

# Wymyślone, bezpieczne tytuły rozmów (przechodzą filtr is_safe_title).
TITLES = [
    "Plan przeprowadzki domowego serwera", "Szkic newslettera o kawie", "Porządki w bibliotece zdjęć",
    "Budżet domowy na zimę", "Przepis na żurek dla ośmiu osób", "Lista lektur na długie wieczory",
    "Plan treningowy na półmaraton", "Refaktor skryptu kopii zapasowych", "Trasa rowerowa wokół jeziora",
    "Notatki z książki o nawykach", "Prezenty świąteczne dla rodziny", "Porównanie czajników elektrycznych",
    "Kalendarz podlewania kwiatów", "Zgłoszenie usterki w bloku", "Scenariusz sesji planszówkowej",
    "Inwentaryzacja piwnicy", "Plan nauki hiszpańskiego", "Lista zakupów na grilla",
    "Przegląd starych notatek z wykładów", "Strona dla klubu szachowego", "Wycieczka do Krakowa w listopadzie",
    "Tłumaczenie instrukcji ekspresu", "Porządki w skrzynce z rachunkami", "Mapa wspomnień z wakacji",
    "Raport z pomiarów wilgotności", "Pomysły na jesienne zupy", "Ankieta dla sąsiadów o parkingu",
    "Remont łazienki krok po kroku", "Analiza rachunków za prąd", "Opis zdjęć do albumu dziadków",
    "Plan imprezy urodzinowej", "Słowniczek pojęć z ogrodnictwa", "Ranking filmów noir na weekend",
    "Archiwum przepisów babci", "Skrypt do sortowania plików", "Dziennik czytelniczy sezonu",
]
LONGEST_TITLE = "Wielkie porządki w domowym archiwum zdjęć"
UNSAFE_TITLES = ["Hasło do routera w piwnicy", "Napisz do sasiad@example.com"]  # filtr ma je odrzucić
GENERIC_TITLES = ["Nowa rozmowa", "Wznów poprzednią rozmowę", "Kontynuacja"]

HUMAN_HOURS = [1.2, 0.7, 0.3, 0.1, 0.1, 0.2, 0.6, 1.5, 2.6, 3.0, 3.2, 3.0, 2.6, 2.4, 2.6, 2.8,
               3.0, 3.2, 3.6, 4.6, 5.4, 6.0, 4.8, 2.6]


def pick(rng, pairs):
    return rng.choices([k for k, _ in pairs], weights=[w for _, w in pairs])[0]


def build(out: Path, seed: int = 11, skills_out: Path | None = None, n_skills: int = 37) -> Path:
    out = Path(out)
    if out.exists():
        raise SystemExit(f"{out} już istnieje — nie nadpisuję")
    out.parent.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    tz = ZoneInfo("Europe/Warsaw")
    con = sqlite3.connect(out)
    con.executescript(SCHEMA)
    con.execute(f"INSERT INTO {MARKER_TABLE} VALUES (?)",
                ("Syntetyczna baza z make_fixture.py — nie są to prawdziwe dane.",))
    titles = list(TITLES)
    rng.shuffle(titles)
    sid = 0
    longest_done = False
    sessions, messages = [], []
    for y, m, n in MONTHS:
        days = (datetime(y + (m == 12), m % 12 + 1, 1) - datetime(y, m, 1)).days
        for _ in range(n):
            sid += 1
            src = pick(rng, SOURCES)
            human = src in ("discord", "telegram", "cli", "tui")
            day = rng.randrange(days)
            if src == "cron":
                hour = rng.choice([3, 4, 4, 5, 6, 7, 7, 8, 21])
            else:
                hour = rng.choices(range(24), weights=HUMAN_HOURS)[0]
            local = datetime(y, m, day + 1, hour, rng.randrange(60), rng.randrange(60), tzinfo=tz)
            start = local.astimezone(timezone.utc).timestamp()
            if human:
                msgs = max(4, int(rng.lognormvariate(2.6, 0.75)))
            elif src == "subagent":
                msgs = rng.randint(8, 46)
            else:
                msgs = rng.randint(3, 9)
            title = None
            if human:
                r = rng.random()
                if not longest_done and m == 10 and day > 10:
                    msgs, title, longest_done = 412, LONGEST_TITLE, True
                elif r < 0.55:
                    title = titles[sid % len(titles)]
                elif r < 0.62:
                    title = rng.choice(GENERIC_TITLES)
                elif r < 0.64:
                    title = rng.choice(UNSAFE_TITLES)
            elif src == "cron":
                title = rng.choice(["Poranny przegląd skrzynki", "Nocny raport z kopii", None])
            elif src == "subagent":
                title = rng.choice(["Zadanie podwładnego", None])
            n_user = max(1, msgs // 4) if human else 1
            n_tool = int((msgs - n_user) * rng.uniform(0.45, 0.6))
            n_asst = msgs - n_user - n_tool
            dur = msgs * rng.uniform(25, 70)
            sessions.append((f"fx-{sid:05d}", src, pick(rng, MODELS), None, start, start + dur, msgs, n_tool,
                             msgs * rng.randint(2500, 4200), msgs * rng.randint(250, 520),
                             msgs * rng.randint(14000, 26000), title))
            roles = ["user"] * n_user + ["assistant"] * n_asst + ["tool"] * n_tool
            rng.shuffle(roles)
            roles[0] = "user" if n_user else roles[0]
            for i, role in enumerate(roles):
                messages.append((f"fx-{sid:05d}", role, pick(rng, TOOLS) if role == "tool" else None,
                                 start + dur * i / max(1, len(roles))))
    con.executemany("INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", sessions)
    con.executemany("INSERT INTO messages (session_id, role, tool_name, timestamp) VALUES (?,?,?,?)", messages)
    con.commit()
    con.close()
    if skills_out:
        skills_out = Path(skills_out)
        for i in range(n_skills):
            d = skills_out / f"fixture-skill-{i:02d}"
            d.mkdir(parents=True, exist_ok=True)
            (d / "SKILL.md").write_text("---\nname: fixture\n---\nSyntetyczny skill (fixture).\n", encoding="utf-8")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--skills-out", default=None, help="katalog na syntetyczne SKILL.md (liczone na slajdzie)")
    ap.add_argument("--seed", type=int, default=11)
    a = ap.parse_args(argv)
    p = build(Path(a.out), a.seed, Path(a.skills_out) if a.skills_out else None)
    print(f"zapisano {p} (syntetyczna baza Hermes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
