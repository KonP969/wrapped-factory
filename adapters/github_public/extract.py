#!/usr/bin/env python3
"""GitHub Wrapped — ekstraktor statystyk WYŁĄCZNIE z publicznych repozytoriów użytkownika.

Użycie (wrapped-factory):
  # sieć (GitHub REST, sam urllib) → zrzut do katalogu i/lub data.json
  python3 -I adapters/github_public/extract.py --user LOGIN --out data.json \\
      [--dump DIR] [--year 2026] [--tz Europe/Warsaw] [--token-env GH_TOKEN] \\
      [--exclude-repos repos.txt] [--synthetic]
  # offline: ten sam wynik z zapisanego wcześniej zrzutu (testy nigdy nie dotykają sieci)
  python3 -I adapters/github_public/extract.py --input DIR --out data.json [--year …] [--tz …]

Źródła (tylko publiczne endpointy, tylko odczyt):
  GET /users/{u}                                  → login, data założenia konta, liczba publicznych repo
  GET /users/{u}/repos?type=owner&per_page=100    → lista repo (paginacja po nagłówku Link)
  GET /repos/{u}/{r}/languages                    → bajty kodu per język
  GET /repos/{u}/{r}/commits?author={u}&per_page=100 → daty commitów (paginacja, limit COMMIT_CAP/repo)
NIGDY: /user, /search, /events, GraphQL contributionsCollection (sumy obejmują prywatne repo).

Filtr (fail-closed, dwa razy: przy pobieraniu i przy agregacji): repo trafia do akt tylko, gdy
private == false, fork == false i właścicielem jest LOGIN. Archiwalne zostają, ale z flagą `archived`.
`--exclude-repos FILE` (jedna nazwa na linię, bez wielkości liter, # = komentarz) usuwa repo przed
pobraniem i przed agregacją — jakby nie istniało.

Co zapisujemy: z commitów WYŁĄCZNIE datę autora (commit.author.date). Treści commitów (message),
autorów, e-maili, SHA ani zmian w plikach nie zapisujemy ani w zrzucie, ani w wyniku. Token (opcjonalny,
tylko na limit zapytań) czytany jest ze zmiennej środowiskowej i trafia wyłącznie do nagłówka
Authorization — nigdy do pliku ani na ekran.

Format zrzutu (DIR): manifest.json, user.json, repos.json, languages/<repo>.json, commits/<repo>.json
(lista {"date": ISO}). Czytnik akceptuje też surowy kształt API ({"commit": {"author": {"date"}}}),
ale i wtedy bierze tylko datę.

Dwa okna, jak w YouTube Wrapped: `all_time` (całe publiczne archiwum) i klucze najwyższego poziomu
(rok edycji; bez commitów w tym roku → ostatni rok z commitami, `year_fallback: true`).
Typ programisty — patrz `derive_archetype` (reguły w kolejności priorytetu, pierwsza spełniona wygrywa).
DANE TESTOWE (`synthetic`): repo są wymyślone, więc klucze `url` są usuwane — strona nie linkuje do github.com.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

API = "https://api.github.com"
DUMP_FORMAT = "wrapped-factory-github-dump"
COMMIT_CAP = 5000            # maks. commitów na repo (50 stron po 100)
NIGHT_HOURS = range(0, 5)    # 00:00–04:59 czasu lokalnego
LOGIN_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
REPO_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
MONTHS_SHORT = ["sty", "lut", "mar", "kwi", "maj", "cze", "lip", "sie", "wrz", "paź", "lis", "gru"]
MONTHS_GEN = ["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca", "sierpnia",
              "września", "października", "listopada", "grudnia"]
MONTHS_NOM = ["styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec", "lipiec", "sierpień",
              "wrzesień", "październik", "listopad", "grudzień"]
WEEKDAYS = ["pon", "wt", "śr", "czw", "pt", "sob", "nd"]
REPO_FIELDS = ("name", "private", "fork", "archived", "language", "created_at", "pushed_at", "owner")


class InputError(Exception):
    pass


# ---------------------------------------------------------------- sieć (tylko publiczne endpointy)

class GitHub:
    def __init__(self, token: str | None = None, opener=None):
        self._token = token or None
        self._open = opener or urllib.request.urlopen
        self.calls = 0

    def _request(self, path: str):
        url = path if path.startswith(API + "/") else API + path
        if not url.startswith(API + "/"):
            raise InputError(f"Odmowa: adres spoza api.github.com ({url[:60]})")
        req = urllib.request.Request(url, headers={
            "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "wrapped-factory-github-public"})
        if self._token:
            req.add_header("Authorization", f"Bearer {self._token}")
        self.calls += 1
        try:
            with self._open(req, timeout=30) as r:
                body = r.read()
                return json.loads(body.decode("utf-8") or "null"), r.headers.get("Link") or ""
        except urllib.error.HTTPError as e:
            if e.code == 409:          # puste repo: commity nie istnieją
                return [], ""
            remaining = e.headers.get("X-RateLimit-Remaining") if e.headers else None
            if e.code in (403, 429) and (remaining == "0" or e.code == 429):
                reset = e.headers.get("X-RateLimit-Reset")
                when = (datetime.fromtimestamp(int(reset)).strftime("%H:%M") if reset and reset.isdigit() else "?")
                raise InputError(f"Przekroczono limit zapytań GitHub API (odnowienie ok. {when}). Bez tokenu "
                                 "limit to 60 zapytań/h — ustaw token w zmiennej środowiskowej (domyślnie GH_TOKEN) "
                                 "i spróbuj ponownie.") from None
            if e.code == 404:
                raise FileNotFoundError(url) from None
            raise InputError(f"GitHub API odpowiedział kodem {e.code} dla {urllib.parse.urlsplit(url).path}.") from None
        except urllib.error.URLError as e:
            raise InputError(f"Brak połączenia z api.github.com ({e.reason}). Sprawdź sieć albo użyj --input "
                             "z zapisanym zrzutem.") from None
        except TimeoutError:
            raise InputError("Przekroczono czas oczekiwania na api.github.com. Spróbuj ponownie.") from None

    def get(self, path: str):
        return self._request(path)[0]

    def paged(self, path: str, cap: int | None = None) -> tuple[list, bool]:
        out, url = [], path
        while url:
            page, link = self._request(url)
            if not isinstance(page, list):
                raise InputError(f"Nieoczekiwana odpowiedź GitHub API dla {urllib.parse.urlsplit(url).path}.")
            out.extend(page)
            if cap and len(out) >= cap:
                return out[:cap], True
            m = re.search(r'<([^>]+)>;\s*rel="next"', link)
            url = m.group(1) if m else None
        return out, False


def eligible(repo: dict, user: str) -> bool:
    """Publiczne, nie-fork, właściciel = user, sensowna nazwa. Wszystko inne odpada."""
    owner = (repo.get("owner") or {}).get("login") if isinstance(repo.get("owner"), dict) else repo.get("owner")
    return (repo.get("private") is False and repo.get("fork") is False
            and isinstance(repo.get("name"), str) and REPO_RE.fullmatch(repo["name"]) is not None
            and (owner is None or str(owner).lower() == user.lower()))


def fetch_dump(user: str, dest: Path, token: str | None = None, excluded=(), gh: GitHub | None = None) -> dict:
    """Pobiera publiczne dane użytkownika i zapisuje zrzut (bez treści commitów, bez tokenu)."""
    if not LOGIN_RE.fullmatch(user or ""):
        raise InputError(f"Niepoprawny login GitHub: {user!r}")
    gh = gh or GitHub(token)
    try:
        u = gh.get(f"/users/{user}")
    except FileNotFoundError:
        raise InputError(f"Nie ma użytkownika GitHub „{user}”.") from None
    if not isinstance(u, dict) or u.get("type") not in (None, "User", "Organization"):
        raise InputError("Nieoczekiwana odpowiedź /users.")
    login = u.get("login") or user
    repos_raw, _ = gh.paged(f"/users/{login}/repos?type=owner&per_page=100&sort=created&direction=asc")
    ex = {e.lower() for e in excluded}
    repos, skipped = [], Counter()
    for r in repos_raw:
        if not eligible(r, login):
            skipped["fork" if r.get("fork") else "other"] += 1
            continue
        if r["name"].lower() in ex:
            skipped["excluded"] += 1
            continue
        repos.append({k: (r[k]["login"] if k == "owner" and isinstance(r.get(k), dict) else r.get(k))
                      for k in REPO_FIELDS})
    dest = Path(dest)
    (dest / "languages").mkdir(parents=True, exist_ok=True)
    (dest / "commits").mkdir(parents=True, exist_ok=True)
    capped = []
    for r in repos:
        name = r["name"]
        try:
            langs = gh.get(f"/repos/{login}/{name}/languages") or {}
        except FileNotFoundError:
            langs = {}
        try:
            raw, cut = gh.paged(f"/repos/{login}/{name}/commits?author={urllib.parse.quote(login)}&per_page=100",
                                cap=COMMIT_CAP)
        except FileNotFoundError:
            raw, cut = [], False
        if cut:
            capped.append(name)
        dates = [{"date": d} for d in (commit_date(c) for c in raw) if d]
        _write(dest / "languages" / f"{name}.json", {k: int(v) for k, v in langs.items()
                                                     if isinstance(v, (int, float))})
        _write(dest / "commits" / f"{name}.json", dates)
    _write(dest / "user.json", {"login": login, "created_at": u.get("created_at"),
                                "public_repos": u.get("public_repos")})
    _write(dest / "repos.json", repos)
    manifest = {"format": DUMP_FORMAT, "version": 1, "user": login, "synthetic": False,
                "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "commit_cap": COMMIT_CAP, "capped_repos": capped, "skipped": dict(skipped),
                "api_calls": gh.calls}
    _write(dest / "manifest.json", manifest)
    return manifest


def _write(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def commit_date(c) -> str | None:
    """Data autora commita — z formy zrzutu ({"date"}) albo surowej odpowiedzi API. Nic więcej."""
    if not isinstance(c, dict):
        return None
    if isinstance(c.get("date"), str):
        return c["date"]
    a = ((c.get("commit") or {}).get("author") or {}) if isinstance(c.get("commit"), dict) else {}
    return a.get("date") if isinstance(a.get("date"), str) else None


# ---------------------------------------------------------------- zrzut → rekordy

def load_dump(src: Path) -> dict:
    src = Path(src)
    if not src.is_dir():
        raise InputError(f"Nie ma katalogu zrzutu: {src}")
    try:
        manifest = json.loads((src / "manifest.json").read_text(encoding="utf-8"))
        user = json.loads((src / "user.json").read_text(encoding="utf-8"))
        repos = json.loads((src / "repos.json").read_text(encoding="utf-8"))
    except FileNotFoundError as e:
        raise InputError(f"Niekompletny zrzut ({Path(e.filename).name}) — utwórz go przez --dump DIR.") from None
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise InputError(f"Uszkodzony zrzut: {e}") from None
    if manifest.get("format") != DUMP_FORMAT:
        raise InputError("To nie jest zrzut wrapped-factory GitHub (brak formatu w manifest.json).")
    login = manifest.get("user") or user.get("login")
    if not login or not LOGIN_RE.fullmatch(login):
        raise InputError("Zrzut nie ma poprawnego loginu.")
    out = []
    for r in repos if isinstance(repos, list) else []:
        if not isinstance(r, dict) or not eligible(r, login):
            continue                      # druga linia obrony: prywatne / forki / obce odpadają tu też
        name = r["name"]
        langs, commits = {}, []
        lf, cf = src / "languages" / f"{name}.json", src / "commits" / f"{name}.json"
        if lf.is_file():
            langs = {k: int(v) for k, v in json.loads(lf.read_text(encoding="utf-8")).items()
                     if isinstance(k, str) and isinstance(v, (int, float))}
        if cf.is_file():
            commits = [d for d in (commit_date(c) for c in json.loads(cf.read_text(encoding="utf-8"))) if d]
        out.append({"name": name, "archived": bool(r.get("archived")), "language": r.get("language"),
                    "created_at": r.get("created_at"), "languages": langs, "commits": commits})
    skipped_forks = sum(1 for r in repos if isinstance(r, dict) and r.get("fork")) + \
        int((manifest.get("skipped") or {}).get("fork", 0))
    return {"user": login, "account_created": user.get("created_at"), "repos": out,
            "synthetic": bool(manifest.get("synthetic")), "fetched_at": manifest.get("fetched_at"),
            "capped_repos": [c for c in manifest.get("capped_repos") or [] if any(r["name"] == c for r in out)],
            "skipped_forks": skipped_forks}


def parse_time(s: str) -> datetime | None:
    try:
        t = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------- agregacja

def fmt_day(d: date) -> str:
    return f"{d.day} {MONTHS_GEN[d.month - 1]} {d.year}"


def fmt_range(a: date, b: date) -> str:
    if a.year == b.year:
        return f"{a.day} {MONTHS_SHORT[a.month - 1]} – {b.day} {MONTHS_SHORT[b.month - 1]} {b.year}"
    return f"{a.day} {MONTHS_SHORT[a.month - 1]} {a.year} – {b.day} {MONTHS_SHORT[b.month - 1]} {b.year}"


def longest_streak(days) -> dict:
    best, cur, best_end, prev = 0, 0, None, None
    for d in sorted(days):
        cur = cur + 1 if prev and d - prev == timedelta(days=1) else 1
        if cur > best:
            best, best_end = cur, d
        prev = d
    if not best:
        return {"days": 0, "from": None, "to": None}
    return {"days": best, "from": (best_end - timedelta(days=best - 1)).isoformat(), "to": best_end.isoformat()}


def repo_url(user: str, name: str) -> str:
    return f"https://github.com/{user}/{name}"


def window_block(commits: list, repos: dict, user: str) -> dict:
    """commits: [(local_datetime, repo_name)] w oknie. Wspólne agregaty dla all_time i roku."""
    per_day = Counter(t.date() for t, _ in commits)
    hours = [0] * 24
    wd = [0] * 7
    per_repo = Counter(r for _, r in commits)
    for t, _ in commits:
        hours[t.hour] += 1
        wd[t.weekday()] += 1
    n = len(commits)
    peak = max(range(24), key=lambda h: (hours[h], -h)) if n else None
    bd = max(per_day.items(), key=lambda kv: (kv[1], kv[0])) if per_day else None
    top = []
    for name, c in sorted(per_repo.items(), key=lambda kv: (-kv[1], kv[0].lower()))[:8]:
        r = repos[name]
        top.append({"name": name, "commits": c, "share": round(c / n, 4), "language": r["language"],
                    "created_year": r["created"].year if r["created"] else None,
                    "archived": r["archived"], "url": repo_url(user, name)})
    return {
        "totals": {"commits": n, "active_days": len(per_day), "repos_touched": len(per_repo),
                   "languages_touched": len({repos[r]["language"] for r in per_repo if repos[r]["language"]})},
        "hours": hours, "peak_hour": peak,
        "weekdays": [{"label": WEEKDAYS[i], "count": wd[i]} for i in range(7)],
        "night_share": round(sum(hours[h] for h in NIGHT_HOURS) / n, 4) if n else 0.0,
        "weekend_share": round((wd[5] + wd[6]) / n, 4) if n else 0.0,
        "longest_streak": longest_streak(per_day),
        "busiest_day": ({"date": bd[0].isoformat(), "label": fmt_day(bd[0]), "count": bd[1],
                         "repos": sorted({r for t, r in commits if t.date() == bd[0]}, key=str.lower)[:3]}
                        if bd else None),
        "top_repos": top,
    }


PEAK_EPITHETS = [(range(0, 5), "z nocnej zmiany"), (range(5, 12), "z porannej zmiany"),
                 (range(12, 18), "z popołudniowej zmiany"), (range(18, 24), "z wieczornej zmiany")]

ARCHETYPES = {
    "night": ("Nocny commiter", "Kiedy miasto śpi, terminal świeci. Najlepsze poprawki wychodzą po północy."),
    "weekend": ("Detektyw po godzinach", "W tygodniu etat, w weekend własne śledztwa. Kod pisany z pasji."),
    "marathon": ("Maratończyk z repozytorium", "Commit za commitem, dzień za dniem. Ta kartoteka nie zna urlopu."),
    "monogamist": ("Detektyw jednej sprawy", "Jedno repozytorium, cała uwaga. Nie odpuszczasz, póki sprawa otwarta."),
    "polyglot": ("Poliglota z kartoteki", "Każda sprawa w innym języku — przesłuchujesz świadków bez tłumacza."),
    "founder": ("Zakładacz teczek", "Nowy pomysł, nowe repo. Szuflady pełne otwartych spraw."),
    "default": ("Śledczy na etacie", "Bez fajerwerków, bez przerw na legendę. Robota wykonana, akta podpisane."),
}


def derive_archetype(s: dict) -> dict:
    """Deterministyczny „Typ programisty” z okna roku — reguły w kolejności priorytetu:

    1. night      — commity 00:00–04:59 ≥ 20% (min. 20 commitów w roku)
    2. weekend    — sobota + niedziela ≥ 40% commitów (min. 20)
    3. marathon   — najdłuższa seria ≥ 21 dni ALBO aktywność w ≥ 50% dni okresu
    4. monogamist — repo nr 1 ma ≥ 60% commitów roku (min. 20)
    5. polyglot   — ≥ 4 różne główne języki w repo z commitami w roku
    6. founder    — ≥ 4 nowe publiczne repo w roku
    7. default    — „Śledczy na etacie”
    Pozostałe spełnione reguły → odznaki. Epitet = pora szczytu (godzina z najwyższym słupkiem).
    """
    enough = s["commits"] >= 20
    rules = [
        ("night", enough and s["night_share"] >= 0.20, f"{s['night_share']:.0%} commitów między 00:00 a 04:59 (próg 20%)"),
        ("weekend", enough and s["weekend_share"] >= 0.40, f"{s['weekend_share']:.0%} commitów w weekendy (próg 40%)"),
        ("marathon", s["streak"] >= 21 or s["active_ratio"] >= 0.50,
         f"seria {s['streak']} dni z rzędu, aktywność w {s['active_ratio']:.0%} dni (progi 21 dni / 50%)"),
        ("monogamist", enough and s["top1_share"] >= 0.60, f"repo nr 1 ma {s['top1_share']:.0%} commitów (próg 60%)"),
        ("polyglot", s["languages"] >= 4, f"{s['languages']} główne języki w aktywnych repo (próg 4)"),
        ("founder", s["new_repos"] >= 4, f"{s['new_repos']} nowych publicznych repo (próg 4)"),
    ]
    hit = [(k, why) for k, ok, why in rules if ok]
    key, why = hit[0] if hit else ("default", "żadna z reguł specjalnych nie zadziałała")
    name, tagline = ARCHETYPES[key]
    epithet = next((e for hrs, e in PEAK_EPITHETS if s["peak_hour"] in hrs), "") if s["peak_hour"] is not None else ""
    return {"key": key, "name": name, "full_name": f"{name} {epithet}".strip(), "tagline": tagline,
            "badges": [ARCHETYPES[k][0] for k, _ in hit[1:]], "rule": why}


def build_quiz(top: list) -> dict | None:
    """Które repo miało najwięcej commitów? 3 opcje (nr 1 + kolejne), kolejność deterministyczna."""
    if len(top) < 3:
        return None
    names = [t["name"] for t in top[:3]]
    if len(top) >= 5:
        names = [top[0]["name"], top[2]["name"], top[4]["name"]]
    rot = sum(t["commits"] for t in top) % 3
    names = names[rot:] + names[:rot]
    return {"question": "Które repozytorium miało najwięcej commitów?", "options": names,
            "answer": top[0]["name"], "answer_count": top[0]["commits"]}


def aggregate(dump: dict, tz_name: str = "Europe/Warsaw", year: int | None = None,
              synthetic: bool = False, excluded=()) -> dict:
    tz = ZoneInfo(tz_name)
    user = dump["user"]
    ex = {e.lower() for e in excluded}
    repos = {}
    for r in dump["repos"]:
        if r["name"].lower() in ex:
            continue
        created = parse_time(r["created_at"]) if r.get("created_at") else None
        repos[r["name"]] = {"name": r["name"], "archived": r["archived"], "language": r["language"],
                            "created": created.astimezone(tz).date() if created else None,
                            "languages": r["languages"], "commits": r["commits"]}
    if not repos:
        raise InputError(f"Użytkownik {user} nie ma publicznych repozytoriów (poza forkami) — nie ma czego podsumować.")
    commits = []
    for name, r in repos.items():
        for s in r["commits"]:
            t = parse_time(s)
            if t:
                commits.append((t.astimezone(tz), name))
    commits.sort()
    fetched = parse_time(dump.get("fetched_at") or "") or datetime.now(timezone.utc)
    today = fetched.astimezone(tz).date()
    year = year or today.year
    years_with = sorted({t.year for t, _ in commits})
    fallback = False
    if commits and year not in years_with:
        year, fallback = years_with[-1], True
    # ---- all-time
    all_blk = window_block(commits, repos, user)
    first_year = min([r["created"].year for r in repos.values() if r["created"]] + years_with) if repos else year
    last_year = max(years_with + [year])
    pyc = Counter(t.year for t, _ in commits)
    per_year = [{"year": y, "count": pyc.get(y, 0)} for y in range(first_year, last_year + 1)]
    lang_bytes = Counter()
    for r in repos.values():
        lang_bytes.update(r["languages"])
    total_b = sum(lang_bytes.values())
    languages = [{"name": k, "bytes": v, "share": round(v / total_b, 4)}
                 for k, v in sorted(lang_bytes.items(), key=lambda kv: (-kv[1], kv[0]))[:8]] if total_b else []
    by_created = sorted((r for r in repos.values() if r["created"]), key=lambda r: (r["created"], r["name"].lower()))
    first_repo = by_created[0] if by_created else None
    all_time = dict(all_blk, first_year=first_year, last_year=last_year, years=last_year - first_year + 1,
                    per_year=per_year,
                    peak_year=max(per_year, key=lambda y: (y["count"], -y["year"])) if per_year else None,
                    languages=languages,
                    first_repo=({"name": first_repo["name"], "date": first_repo["created"].isoformat(),
                                 "label": fmt_day(first_repo["created"]), "language": first_repo["language"],
                                 "url": repo_url(user, first_repo["name"])} if first_repo else None),
                    first_commit=({"date": commits[0][0].date().isoformat(), "label": fmt_day(commits[0][0].date()),
                                   "repo": commits[0][1]} if commits else None))
    all_time["totals"].update(repos=len(repos), languages=len(lang_bytes),
                              archived=sum(1 for r in repos.values() if r["archived"]))
    # ---- rok
    ycommits = [(t, r) for t, r in commits if t.year == year]
    blk = window_block(ycommits, repos, user)
    first_d = date(year, 1, 1)
    last_d = min(date(year, 12, 31), today) if year == today.year else date(year, 12, 31)
    window_days = (last_d - first_d).days + 1
    per_month = []
    for m in range(1, 13):
        mc = Counter(r for t, r in ycommits if t.month == m)
        top = sorted(mc.items(), key=lambda kv: (-kv[1], kv[0].lower()))
        per_month.append({"month": m, "label": MONTHS_SHORT[m - 1], "name": MONTHS_NOM[m - 1],
                          "count": sum(mc.values()), "repo": top[0][0] if top else None,
                          "repo_commits": top[0][1] if top else 0,
                          "future": date(year, m, 1) > last_d})
    ycount = Counter(r for _, r in ycommits)
    new_repos = [{"name": r["name"], "date": r["created"].isoformat(), "label": fmt_day(r["created"]),
                  "language": r["language"], "commits": ycount.get(r["name"], 0), "archived": r["archived"],
                  "url": repo_url(user, r["name"])}
                 for r in by_created if r["created"].year == year]
    stats = {"commits": len(ycommits), "night_share": blk["night_share"], "weekend_share": blk["weekend_share"],
             "streak": blk["longest_streak"]["days"], "active_ratio": blk["totals"]["active_days"] / window_days,
             "top1_share": blk["top_repos"][0]["share"] if blk["top_repos"] else 0.0,
             "languages": blk["totals"]["languages_touched"], "new_repos": len(new_repos),
             "peak_hour": blk["peak_hour"]}
    data = {
        "schema": 1, "kind": "github", "synthetic": bool(synthetic or dump.get("synthetic")),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tz": tz_name, "user": user, "year": year, "year_fallback": fallback,
        "edition": f"Rok {year} · {fmt_range(first_d, last_d)}",
        "period_label": str(year),
        "range": {"mode": "year", "first": first_d.isoformat(), "last": last_d.isoformat(),
                  "days": window_days, "label": fmt_range(first_d, last_d)},
        "source": {"api": "GitHub REST (publiczne repozytoria)", "public_only": True, "forks_excluded": True,
                   "skipped_forks": dump.get("skipped_forks", 0), "commit_cap": COMMIT_CAP,
                   "capped_repos": len(dump.get("capped_repos") or [])},
        "all_time": all_time,
        "per_month": per_month,
        "new_repos": new_repos,
        "quiz": build_quiz(blk["top_repos"]) or build_quiz(all_blk["top_repos"]),
        "archetype": derive_archetype(stats),
        "notes": {"commits": "Liczone są commity z publicznych repozytoriów użytkownika (bez forków), "
                             "przypisane do jego konta; prywatne repo i cudze projekty nie wchodzą do akt."},
    }
    data["quiz_scope"] = "year" if build_quiz(blk["top_repos"]) else "all_time"
    data.update(blk)
    data["totals"].update(new_repos=len(new_repos))
    if data["synthetic"]:
        data = drop_urls(data)
    assert_safe(data, user)
    return data


def drop_urls(obj):
    if isinstance(obj, dict):
        return {k: drop_urls(v) for k, v in obj.items() if k != "url"}
    if isinstance(obj, list):
        return [drop_urls(v) for v in obj]
    return obj


URLISH = re.compile(r"https?:|www\.|github\.com|@[A-Za-z0-9-]+\.[A-Za-z]{2,}", re.I)


def assert_safe(obj, user: str, path: str = "$") -> None:
    """Fail-closed: jedyny dozwolony adres to `url` == https://github.com/<user>/<repo>."""
    rx = re.compile(rf"^https://github\.com/{re.escape(user)}/[A-Za-z0-9._-]{{1,100}}$")
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "url":
                if not (isinstance(v, str) and rx.fullmatch(v)):
                    raise ValueError(f"Niedozwolony url w wyniku: {path}.{k}")
                continue
            if k in ("message", "author", "email", "sha"):
                raise ValueError(f"Niedozwolony klucz w wyniku: {path}.{k}")
            assert_safe(v, user, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            assert_safe(v, user, f"{path}[{i}]")
    elif isinstance(obj, str) and URLISH.search(obj):
        raise ValueError(f"URL w wyniku: {path}")


def load_list(path) -> list[str]:
    out = []
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.append(line)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="GitHub Wrapped — ekstraktor (tylko publiczne repozytoria)")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--user", help="login GitHub (pobieranie z sieci przez GitHub REST)")
    src.add_argument("--input", type=Path, metavar="DIR", help="zrzut zapisany wcześniej przez --dump (offline)")
    ap.add_argument("--out", type=Path, help="plik data.json")
    ap.add_argument("--dump", type=Path, metavar="DIR", help="zapisz surowy zrzut (bez treści commitów) do DIR")
    ap.add_argument("--year", type=int, default=None, help="rok edycji (domyślnie bieżący)")
    ap.add_argument("--tz", default="Europe/Warsaw")
    ap.add_argument("--token-env", default="GH_TOKEN", metavar="VAR",
                    help="nazwa zmiennej środowiskowej z tokenem (opcjonalnie, tylko na limit zapytań)")
    ap.add_argument("--exclude-repos", type=Path, metavar="FILE",
                    help="plik: jedna nazwa repo na linię — repo jest pomijane przed pobraniem i agregacją")
    ap.add_argument("--synthetic", action="store_true", help="oznacz wynik jako DANE TESTOWE")
    a = ap.parse_args(argv)
    if not a.out and not a.dump:
        ap.error("podaj --out i/lub --dump")
    if a.input and a.dump:
        ap.error("--dump działa tylko z --user (pobieranie z sieci)")
    try:
        excluded = []
        if a.exclude_repos:
            if not a.exclude_repos.is_file():
                raise InputError(f"Nie ma pliku listy wykluczeń: {a.exclude_repos}")
            excluded = load_list(a.exclude_repos)
        if a.user:
            if a.dump:
                dump_dir = a.dump
                if dump_dir.exists() and any(dump_dir.iterdir()) and not (dump_dir / "manifest.json").is_file():
                    raise InputError(f"{dump_dir} nie jest pusty i nie jest zrzutem — nie nadpisuję.")
                m = fetch_dump(a.user, dump_dir, os.environ.get(a.token_env) or None, excluded)
                print(f"zrzut: {dump_dir} · repo {len(json.loads((dump_dir / 'repos.json').read_text()))} · "
                      f"zapytań API {m['api_calls']}", file=sys.stderr)
                src_dir = dump_dir
            else:
                import tempfile
                tmp = tempfile.TemporaryDirectory(prefix="wf-gh-")
                fetch_dump(a.user, Path(tmp.name), os.environ.get(a.token_env) or None, excluded)
                src_dir = Path(tmp.name)
        else:
            src_dir = a.input
        if not a.out:
            return 0
        dump = load_dump(src_dir)
        data = aggregate(dump, a.tz, a.year, synthetic=a.synthetic, excluded=excluded)
    except InputError as e:
        print(f"BŁĄD: {e}", file=sys.stderr)
        return 2
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    t, at = data["totals"], data["all_time"]["totals"]
    print(f"{a.out}: {data['user']} · publicznych repo {at['repos']} · commitów {at['commits']} "
          f"(w {data['year']}: {t['commits']}) · typ: {data['archetype']['full_name']}"
          + (" · DANE TESTOWE" if data["synthetic"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
