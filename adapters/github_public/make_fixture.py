#!/usr/bin/env python3
"""Syntetyczny zrzut GitHub (format `extract.py --dump`) do podglądu i testów GitHub Wrapped.

NIE są to prawdziwe dane. Fikcyjny użytkownik „detektyw-kodu”, 9 publicznych repo z lat 2023–2026
o noirowych nazwach (Python / TypeScript / Jupyter Notebook), wieczorno-nocny rytm commitów z falami
aktywności. Dodatkowo — celowo — jeden fork i jedno repo prywatne (z commitami!), które ekstraktor
musi zignorować. manifest.json ma `synthetic: true` → wynik jest oznaczany jako DANE TESTOWE.

Użycie:
  python3 adapters/github_public/make_fixture.py --out /tmp/gh-dump [--seed 13] [--until 2026-12-10]
"""
from __future__ import annotations

import argparse
import json
import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

USER = "detektyw-kodu"
TZ = ZoneInfo("Europe/Warsaw")

# (nazwa, język główny, utworzone, koniec aktywności, archiwum, waga aktywności, {język: bajty})
REPOS = [
    ("kartoteka", "Python", date(2023, 2, 11), date(2024, 6, 30), True, 1.0,
     {"Python": 184_220, "Shell": 6_410}),
    ("nocny-patrol", "TypeScript", date(2023, 9, 3), date(2025, 3, 31), False, 1.3,
     {"TypeScript": 241_890, "CSS": 31_200, "HTML": 9_870}),
    ("dym-nad-dokami", "Jupyter Notebook", date(2024, 1, 20), date(2024, 11, 30), False, 0.6,
     {"Jupyter Notebook": 412_600, "Python": 22_140}),
    ("ostatni-swiadek", "Python", date(2024, 7, 14), date(2026, 12, 10), False, 1.6,
     {"Python": 298_430, "Dockerfile": 1_210, "Shell": 3_900}),
    ("deszczowe-miasto", "TypeScript", date(2025, 2, 2), date(2026, 8, 31), False, 1.2,
     {"TypeScript": 187_350, "CSS": 24_480, "HTML": 6_330}),
    ("szyfr-z-bocznej-ulicy", "Python", date(2025, 10, 5), date(2026, 4, 30), False, 0.7,
     {"Python": 76_900}),
    ("neon-i-mgla", "TypeScript", date(2026, 1, 9), date(2026, 12, 10), False, 1.4,
     {"TypeScript": 132_700, "CSS": 18_050}),
    ("alibi-o-polnocy", "Jupyter Notebook", date(2026, 3, 22), date(2026, 9, 15), False, 0.5,
     {"Jupyter Notebook": 205_300, "Python": 9_420}),
    ("akta-zamkniete", "Python", date(2026, 6, 6), date(2026, 11, 20), True, 0.8,
     {"Python": 54_100, "Makefile": 900}),
]
# celowo nieuprawnione: muszą zniknąć w ekstraktorze
FORK = ("cudzy-trop", "Go", date(2024, 5, 1), {"Go": 99_000})
PRIVATE = ("tajna-skrytka", "Python", date(2025, 5, 5), {"Python": 77_000})

HOUR_W = [3, 2, 1, .5, .3, .2, .3, .8, 2, 3, 3, 3, 2, 3, 3, 3, 3, 4, 5, 7, 8, 9, 8, 5]
WEEKDAY_W = [.75, .75, .7, .75, .65, 1.6, 1.7]


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def commits_for(rng: random.Random, start: date, end: date, weight: float, until: date) -> list[str]:
    out, d = [], start
    end = min(end, until)
    while d <= end:
        age = (d - start).days
        burst = 1.6 if age < 45 else 1.0                          # zapał na starcie projektu
        wave = 0.55 + 0.45 * abs(((d.toordinal() // 23) % 4) - 1.5) / 1.5   # fale aktywności
        p = min(0.85, 0.15 * weight * burst * wave * WEEKDAY_W[d.weekday()])
        if rng.random() < p:
            for _ in range(1 + int(rng.expovariate(0.55))):
                h = rng.choices(range(24), weights=HOUR_W)[0]
                t = datetime(d.year, d.month, d.day, h, rng.randrange(60), rng.randrange(60), tzinfo=TZ)
                out.append(iso(t))
        d += timedelta(days=1)
    return sorted(out, reverse=True)                              # API zwraca od najnowszych


def write(out: Path, seed: int = 13, until: date = date(2026, 12, 10)) -> Path:
    rng = random.Random(seed)
    out = Path(out)
    (out / "languages").mkdir(parents=True, exist_ok=True)
    (out / "commits").mkdir(parents=True, exist_ok=True)
    repos = []

    def created(d: date) -> str:
        return iso(datetime(d.year, d.month, d.day, 20, 14, tzinfo=TZ))

    for name, lang, c0, c1, arch, w, langs in REPOS:
        repos.append({"name": name, "private": False, "fork": False, "archived": arch, "language": lang,
                      "created_at": created(c0), "pushed_at": created(min(c1, until)), "owner": USER})
        (out / "languages" / f"{name}.json").write_text(json.dumps(langs), encoding="utf-8")
        (out / "commits" / f"{name}.json").write_text(
            json.dumps([{"date": t} for t in commits_for(rng, c0, c1, w, until)], indent=0), encoding="utf-8")
    for (name, lang, c0, langs), private, fork in ((FORK, False, True), (PRIVATE, True, False)):
        repos.append({"name": name, "private": private, "fork": fork, "archived": False, "language": lang,
                      "created_at": created(c0), "pushed_at": created(until), "owner": USER})
        (out / "languages" / f"{name}.json").write_text(json.dumps(langs), encoding="utf-8")
        (out / "commits" / f"{name}.json").write_text(
            json.dumps([{"date": t} for t in commits_for(rng, c0, until, 3.0, until)]), encoding="utf-8")
    (out / "repos.json").write_text(json.dumps(repos, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "user.json").write_text(json.dumps({"login": USER, "created_at": "2022-11-02T19:00:00Z",
                                               "public_repos": len(REPOS) + 1}), encoding="utf-8")
    (out / "manifest.json").write_text(json.dumps({
        "format": "wrapped-factory-github-dump", "version": 1, "user": USER, "synthetic": True,
        "fetched_at": f"{until.isoformat()}T21:00:00Z", "commit_cap": 5000, "capped_repos": [],
        "skipped": {}, "note": "DANE TESTOWE — fikcyjny użytkownik i repozytoria"}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Syntetyczny zrzut GitHub dla GitHub Wrapped")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--seed", type=int, default=13)
    ap.add_argument("--until", default="2026-12-10", help="data „pobrania” zrzutu (RRRR-MM-DD)")
    a = ap.parse_args(argv)
    p = write(a.out, a.seed, date.fromisoformat(a.until))
    print(p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
