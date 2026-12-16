#!/usr/bin/env python3
"""Wrapped Factory — buduje statyczną stronę: katalog + YouTube, Hermes i GitHub Wrapped + Dowolne akta.

Demo (dane fikcyjne, generowane w katalogu tymczasowym):
  python3 scripts/build_showcase.py --out dist

Publikacja (GitHub Pages): kuratorowane agregaty z showcase/ zamiast fixture'ów:
  python3 scripts/build_showcase.py --published showcase --out dist
  showcase/youtube.json, showcase/hermes.json, showcase/github.json — gotowe data.json z ekstraktorów;
  brak pliku → fixture.
  Każdy plik i cały wynik przechodzą scripts/publish_guard.py (fail-closed).

Własne dane (katalog wyjściowy POZA repozytorium, pusty albo nieistniejący):
  python3 scripts/build_showcase.py --youtube ~/takeout.zip --out ~/wrapped-prywatne
  python3 scripts/build_showcase.py --hermes-db ~/kopia/state.db [--hermes-skills-dir DIR] \
      [--hermes-plugins-dir DIR] [--hermes-library-list FILE] --out ~/hermes-prywatne
  python3 scripts/build_showcase.py --github-user LOGIN [--github-exclude-repos FILE] --out ~/github-prywatne
  python3 scripts/build_showcase.py --github-input ~/gh-zrzut --out ~/github-prywatne   # zrzut z extract.py --dump
  python3 scripts/build_showcase.py --any-file eksport.csv --any-mapping mapowanie.json [--any-slug treningi] \
      [--any-exclude-values FILE] --out ~/akta-prywatne      # Dowolne akta: OUT/any/ (strona jednej teczki)
  python3 scripts/build_showcase.py --events ~/akta/events.jsonl [--any-slug moj-tracker] --out ~/akta-strona
      # zdarzenia z konektora (Connector Kit) = --any-file z connectors/STANDARD.mapping.json

Wynik: OUT/index.html (katalog), OUT/make-*.html (instrukcje), OUT/youtube/, OUT/hermes/ i/lub OUT/github/
(index.html, app.js, style.css, data.json); demo i --published dodają OUT/any/ (teczka IV: strona + treningi/ i
zadania/ z data.json i oczyszczonym mapping.json z examples/any_file, zawsze --synthetic). Wyłącznie ścieżki względne, zero zewnętrznych
zasobów, CSP w <meta> — działa z GitHub Pages albo `python3 -m http.server`.

Zasady bezpieczeństwa:
  * tryb własnych danych odmawia zapisu wewnątrz repozytorium i nigdy nie nadpisuje niepustego katalogu;
  * tryb demo czyści katalog tylko wtedy, gdy zawiera znacznik poprzedniego builda demo.
Adaptery uruchamiane są jako osobne procesy `python3 -I` (bez dziedziczenia ścieżek importu).
"""
from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

if sys.version_info < (3, 11):
    sys.exit(f"BŁĄD: potrzebny Python 3.11 lub nowszy (masz {sys.version.split()[0]}). "
             "Pobierz aktualny z https://www.python.org/downloads/ i uruchom polecenie ponownie.")

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import publish_guard as guard  # noqa: E402
THEME = REPO / "themes" / "noir"
YT_ADAPTER = REPO / "adapters" / "youtube_takeout"
HERMES_ADAPTER = REPO / "adapters" / "hermes_state"
GH_ADAPTER = REPO / "adapters" / "github_public"
ANY_ADAPTER = REPO / "adapters" / "any_file"
ANY_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
STANDARD_MAPPING = REPO / "connectors" / "STANDARD.mapping.json"
# Strona własnej teczki: index.html z themes/noir/any z JEDNĄ zakładką (bez fikcyjnych przykładów i bez
# linku do katalogu, którego w tym buildzie nie ma). Każdy fragment musi wystąpić w szablonie dokładnie raz.
ANY_TABS_RE = re.compile(r'(<div class="tabs" role="tablist"[^>]*>)(.*?)(\n  </div>)', re.S)
ANY_HOME = '<a class="home" href="../index.html" aria-label="Wróć do katalogu akt">← akta</a>'
ANY_ENGINE = "Ten sam silnik, inny plik — zmień akta u góry."
ANY_ENGINE_OWN = "Ten sam silnik czyta każdy CSV i JSON — tę teczkę zbudowano z Twojego pliku."
KINDS = ("youtube", "hermes", "github")
ROMANS = ("I", "II", "III", "IV")
ANY_EXAMPLES = REPO / "examples" / "any_file"
# Teczka IV (Dowolne akta): zawsze fikcyjne przykłady — (slug, plik, mapowanie); etykiety zakładek w themes/noir/any.
ANY_SOURCES = (("treningi", "treningi.csv", "treningi.mapping.json"),
               ("zadania", "zadania.json", "zadania.mapping.json"))
# Plan slajdów strony Dowolnych akt — lustro SLIDES w themes/noir/any/app.js: (id, wszystkie z, choć jedna z).
# Slajd zostaje, gdy WSZYSTKIE sekcje z pierwszej krotki i (jeśli niepusta) CHOĆ JEDNA z drugiej są w `available`
# (rytuały dodatkowo: niepusta lista w danym oknie). Co jest „informatywne” (np. seria ≥ 2 dni, doba ≥ 2 wpisów,
# noc > 0, nowe grupy > 0) rozstrzyga wyłącznie adapters/any_file/extract.py → informative() przy liczeniu `available`.
ANY_SLIDE_PLAN = (
    ("s-cover", (), ()), ("s-map", (), ()),
    ("s-years", ("per_year",), ()), ("s-allgroups", ("top_groups",), ()), ("s-allsuspect", ("top_group",), ()),
    ("s-allritual", ("rituals",), ()), ("s-allrecords", (), ("all_streak", "all_busiest_day", "all_night")),
    ("s-allclock", ("clock", "weekdays"), ()),
    ("s-first", ("first_record",), ()),
    ("s-year", (), ()), ("s-total", (), ()), ("s-months", ("per_month",), ()), ("s-amount", ("amount",), ()),
    ("s-clock", ("clock",), ()),
    ("s-quiz", ("quiz",), ()), ("s-suspect", ("top_group",), ()), ("s-groups", ("top_groups",), ()),
    ("s-ritual", ("rituals",), ()),
    ("s-new", ("new_groups",), ()), ("s-gom", ("group_of_month",), ()), ("s-weekdays", ("weekdays",), ()),
    ("s-repeats", ("repeats",), ()), ("s-firstlast", ("first_record",), ()),
    ("s-night", (), ("streak", "busiest_day", "night")),
    ("s-finale", ("archetype",), ()),
)
MAPPING_KEYS = ("title", "subject", "records_path", "fields", "filters", "amount_unit", "when_format",
                "tz_of_input", "privacy", "delimiter")
BUILD_MARKER = ".wrapped-factory-demo"
DEMO_YEAR = 2026
PAGE_FILES = ("index.html", "app.js", "style.css")


class BuildError(Exception):
    pass


def run(args: list) -> str:
    r = subprocess.run([sys.executable, "-I", *map(str, args)], capture_output=True, text=True)
    if r.returncode != 0:
        raise BuildError(f"{Path(str(args[0])).name} zakończył się kodem {r.returncode}:\n{r.stderr.strip()}")
    return r.stdout.strip()


def fmt(n: int | float) -> str:
    return f"{int(n):,}".replace(",", "\u00a0")


def is_inside(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def prepare_out(out: Path, demo: bool) -> None:
    out = out.resolve()
    if not demo and is_inside(out, REPO):
        raise BuildError(f"Własne dane nie mogą trafić do repozytorium ({out}). Podaj katalog poza {REPO}.")
    if out.exists():
        if not out.is_dir():
            raise BuildError(f"{out} istnieje i nie jest katalogiem.")
        if any(out.iterdir()):
            if demo and (out / BUILD_MARKER).is_file():
                shutil.rmtree(out)          # poprzedni build demo — bezpiecznie do odtworzenia
            else:
                raise BuildError(f"{out} nie jest pusty — nie nadpisuję. Wskaż pusty albo nowy katalog.")
    out.mkdir(parents=True, exist_ok=True)


def copy_page(kind: str, dest: Path, data_json: Path) -> dict:
    dest.mkdir(parents=True, exist_ok=True)
    for f in PAGE_FILES:
        shutil.copyfile(THEME / kind / f, dest / f)
    shutil.copyfile(data_json, dest / "data.json")
    return json.loads(data_json.read_text(encoding="utf-8"))


def build_youtube(work: Path, out: Path, takeout: Path | None, year: int | None, tz: str,
                  excl: dict | None = None) -> dict:
    if takeout is None:
        takeout = work / "takeout-synthetic.zip"
        run([YT_ADAPTER / "make_fixture.py", "--out", takeout, "--history", "--ritual",
             "--locale", "pl", "--seed", "7"])
        year = DEMO_YEAR
    data = work / "youtube-data.json"
    args = [YT_ADAPTER / "extract.py", "--input", takeout, "--out", data, "--tz", tz]
    if year:
        args += ["--year", str(year)]
    for flag, key in (("--exclude-channels", "yt_channels"), ("--exclude-titles", "yt_titles")):
        if (excl or {}).get(key):
            args += [flag, excl[key]]
    print(run(args))
    return copy_page("youtube", out / "youtube", data)


def build_hermes(work: Path, out: Path, db: Path | None, skills: Path | None, tz: str,
                 excl: dict | None = None, plugins: Path | None = None, library: Path | None = None) -> dict:
    if db is None:
        fx = work / "hermes-fixture"
        db, skills, plugins, library = fx / "state.db", fx / "skills", fx / "plugins", fx / "library.txt"
        run([HERMES_ADAPTER / "make_fixture.py", "--out", db, "--skills-out", skills,
             "--plugins-out", plugins, "--library-out", library])
    data = work / "hermes-data.json"
    args = [HERMES_ADAPTER / "extract.py", "--db", db, "--out", data, "--tz", tz]
    for flag, val in (("--skills-dir", skills), ("--plugins-dir", plugins), ("--library-list", library)):
        if val:
            args += [flag, val]
    if (excl or {}).get("hermes_titles"):
        args += ["--exclude-titles", excl["hermes_titles"]]
    print(run(args))
    return copy_page("hermes", out / "hermes", data)


def build_github(work: Path, out: Path, user: str | None, dump: Path | None, year: int | None, tz: str,
                 excl: dict | None = None) -> dict:
    """Demo: syntetyczny zrzut z make_fixture.py; własne: --github-user (sieć) albo --github-input (zrzut)."""
    if user is None and dump is None:
        dump = work / "github-fixture"
        run([GH_ADAPTER / "make_fixture.py", "--out", dump])
        year = DEMO_YEAR
    data = work / "github-data.json"
    args = [GH_ADAPTER / "extract.py", *((["--user", user]) if user else ["--input", dump]), "--out", data, "--tz", tz]
    if year:
        args += ["--year", str(year)]
    if (excl or {}).get("github_repos"):
        args += ["--exclude-repos", excl["github_repos"]]
    print(run(args))
    return copy_page("github", out / "github", data)


def any_slides(d: dict) -> int:
    """Liczba slajdów strony Dowolnych akt dla danego data.json (ta sama reguła co w app.js)."""
    av = set(d.get("available") or [])
    n = 0
    for sid, needs, any_of in ANY_SLIDE_PLAN:
        if not all(k in av for k in needs) or (any_of and not any(k in av for k in any_of)):
            continue
        if sid == "s-allritual" and not (d.get("all_time") or {}).get("rituals"):
            continue
        if sid == "s-ritual" and not d.get("rituals"):
            continue
        n += 1
    return n


def _paths(obj, pre: str = "") -> list:
    """Kropkowane ścieżki kluczy rekordu JSON (bez wartości); listy = liść."""
    out = []
    for k, v in obj.items():
        path = f"{pre}{k}"
        if isinstance(v, dict) and v:
            out += _paths(v, path + ".")
        else:
            out.append(path)
    return out


def file_columns(src: Path, data: dict, mapping: dict) -> list:
    """Same nazwy kolumn (CSV: nagłówek) albo ścieżek (JSON: klucze rekordów) — nigdy wartości."""
    fmt = (data.get("source") or {}).get("format")
    raw = src.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:                       # CSV z polskiego Excela (extract.py też to akceptuje)
        text = raw.decode("cp1250", errors="replace")
    if fmt in ("csv", "tsv"):
        import csv
        delim = (data.get("source") or {}).get("delimiter") or ","
        header = next(csv.reader(text.splitlines()[:1], delimiter=delim), [])
        return [h.strip() for h in header]
    if fmt == "jsonl":
        recs = [json.loads(line) for line in text.splitlines()[:50] if line.strip()]
    else:
        recs = json.loads(text)
        for k in (mapping.get("records_path") or "").split(".") if mapping.get("records_path") else []:
            recs = recs[k]
    cols = []
    for r in recs[:50]:
        if isinstance(r, dict):
            for c in _paths(r):
                if c not in cols:
                    cols.append(c)
    return cols


def sanitized_mapping(src: Path, mapping_path: Path, data: dict) -> dict:
    """Kopia mapowania do dist: dozwolone klucze + typ pliku + nazwy kolumn. Zero wierszy, zero wartości."""
    raw = json.loads(mapping_path.read_text(encoding="utf-8"))
    s = data.get("source") or {}
    return {"file": {"name": src.name, "format": s.get("format"), "delimiter": s.get("delimiter")},
            "columns": file_columns(src, data, raw),
            "mapping": {k: raw[k] for k in MAPPING_KEYS if k in raw}}


def build_any_examples(work: Path, out: Path) -> dict:
    """Teczka IV: strona themes/noir/any + OUT/any/<slug>/{data,mapping}.json z examples/any_file (--synthetic)."""
    dest = out / "any"
    dest.mkdir(parents=True, exist_ok=True)
    for f in PAGE_FILES:
        shutil.copyfile(THEME / "any" / f, dest / f)
    sources = {}
    for slug, fname, mname in ANY_SOURCES:
        src, mp = ANY_EXAMPLES / fname, ANY_EXAMPLES / mname
        data_json = work / f"any-{slug}.json"
        print(run([ANY_ADAPTER / "extract.py", "--input", src, "--mapping", mp, "--out", data_json,
                   "--year", str(DEMO_YEAR), "--synthetic"]))
        data = json.loads(data_json.read_text(encoding="utf-8"))
        smap = sanitized_mapping(src, mp, data)
        for obj, name in ((data, "data.json"), (smap, "mapping.json")):
            hits = guard.check_json(obj, f"any/{slug}/{name}")
            if hits:
                raise BuildError("Dowolne akta nie przeszły strażnika publikacji:\n  " + "\n  ".join(hits[:20]))
        (dest / slug).mkdir(exist_ok=True)
        shutil.copyfile(data_json, dest / slug / "data.json")
        (dest / slug / "mapping.json").write_text(json.dumps(smap, ensure_ascii=False, indent=1) + "\n",
                                                  encoding="utf-8")
        sources[slug] = data
    return {"sources": sources, "synthetic": all(d.get("synthetic") for d in sources.values())}


def any_svg(sources: dict) -> str:
    """Dowód D: rekordy rok po roku — dwa pliki obok siebie, wspólna skala."""
    panels = [(slug, [r for r in (d.get("all_time") or {}).get("per_year") or d.get("per_year") or []
                      if isinstance(r, dict)]) for slug, d in sources.items()]
    panels = [(s, rows) for s, rows in panels if rows]
    if not panels:
        return ""
    top = max(r["count"] for _, rows in panels for r in rows) or 1
    step, bw, h, gap = 48, 32, 170, 40
    out, x0 = [], 0
    for slug, rows in panels:
        peak = max(rows, key=lambda r: (r["count"], -r["year"]))["year"]
        w = len(rows) * step
        out.append(f'<text class="pn" x="{x0}" y="-30">{html.escape(slug)}</text>'
                   f'<line class="axis" x1="{x0}" y1="{h}" x2="{x0 + w}" y2="{h}"/>')
        for i, r in enumerate(rows):
            bh = max(2, round(h * r["count"] / top))
            x = x0 + i * step + (step - bw) // 2
            out.append(f'<rect class="bar{" peak" if r["year"] == peak else ""}" x="{x}" y="{h - bh}" width="{bw}" height="{bh}"/>'
                       f'<text class="val" x="{x + bw / 2:g}" y="{h - bh - 7}">{short_num(r["count"])}</text>'
                       f'<text class="lbl" x="{x + bw / 2:g}" y="{h + 20}">\u2019{str(r["year"])[2:]}</text>')
        x0 += w + gap
    W = x0 - gap
    label = "Rekordy rok po roku: " + "; ".join(
        f"{s}: " + ", ".join(f"{r['year']} {r['count']}" for r in rows) for s, rows in panels)
    return (f'<svg class="years-svg any-svg" viewBox="0 -48 {W} {h + 78}" role="img" aria-label="{html.escape(label)}">'
            f'{"".join(out)}</svg>')


def short_num(n: int) -> str:
    return str(n) if n < 1000 else f"{n / 1000:.1f}k".replace(".", ",").replace(",0k", "k")


def years_svg(d: dict, rows: list | None = None, what: str = "Filmy") -> str:
    """Dowód A: filmy (albo commity) rok po roku (całe archiwum) — statyczny SVG, kolory w CSS."""
    rows = [r for r in (d.get("per_year") if rows is None else rows) or [] if isinstance(r, dict)]
    if not rows:
        return ""
    step, bw, h = 44, 30, 200
    if len(rows) <= 5:                     # mało lat (GitHub): szersze słupki, ta sama wysokość
        step, bw = 64, 40
    top = max(r["count"] for r in rows) or 1
    peak = max(rows, key=lambda r: (r["count"], -r["year"]))["year"]
    partial = (d.get("range") or {}).get("mode") == "year" and not str((d.get("range") or {}).get("last", "")).endswith("12-31")
    out = []
    for i, r in enumerate(rows):
        bh = max(2, round(h * r["count"] / top))
        x = i * step + (step - bw) // 2
        cls = "bar"
        if r["year"] == peak:
            cls += " peak"
        if i == len(rows) - 1 and partial:
            cls += " cur"
        out.append(f'<rect class="{cls}" x="{x}" y="{h - bh}" width="{bw}" height="{bh}"/>'
                   f'<text class="val" x="{x + bw / 2:g}" y="{h - bh - 7}">{short_num(r["count"])}</text>'
                   f'<text class="lbl" x="{x + bw / 2:g}" y="{h + 20}">\u2019{str(r["year"])[2:]}</text>')
    w = len(rows) * step
    label = f"{what} rok po roku, {rows[0]['year']}–{rows[-1]['year']}"
    return (f'<svg class="years-svg" viewBox="0 -24 {w} {h + 54}" role="img" aria-label="{html.escape(label)}">'
            f'<line class="axis" x1="0" y1="{h}" x2="{w}" y2="{h}"/>{"".join(out)}</svg>')


def clock_svg(d: dict) -> str:
    """Dowód B: zegar godzin przesłuchań (wiadomości wg godziny) — statyczny SVG."""
    hours = d.get("hours_human") or d.get("hours_all") or []
    if len(hours) != 24 or not any(hours):
        return ""
    top = max(hours)
    peak = d.get("peak_hour_human")
    if peak is None:
        peak = max(range(24), key=lambda i: hours[i])
    import math
    out = ['<circle class="ring" r="112"/>', '<circle class="ring inner" r="30"/>']
    for i, v in enumerate(hours):
        a = math.radians(i * 15 - 90)
        r0, r1 = 36, 36 + 68 * v / top
        out.append(f'<line class="spoke{" peak" if i == peak else ""}" x1="{r0 * math.cos(a):.1f}" '
                   f'y1="{r0 * math.sin(a):.1f}" x2="{r1 * math.cos(a):.1f}" y2="{r1 * math.sin(a):.1f}"/>')
    for lbl, x, y in (("00", 0, -124), ("06", 126, 0), ("12", 0, 126), ("18", -126, 0)):
        out.append(f'<text class="tick" x="{x}" y="{y}">{lbl}</text>')
    out.append(f'<text class="center" x="0" y="2">{peak:02d}</text>')
    return (f'<svg class="clock-svg" viewBox="-140 -140 280 280" role="img" '
            f'aria-label="Wiadomości według godziny, szczyt o {peak:02d}:00">{"".join(out)}</svg>')


STAMPS = {"synthetic": "Dane testowe", "published": "Ściśle jawne", "own": "Ściśle prywatne"}


def folder(*, anchor, roman, tab, paper, kicker, title, mode, desc, stats, meta, show, make, exhibit,
           ex_label, ex_caption, ex_stamp, tint=None) -> str:
    dl = "\n".join(f'          <div><dt>{html.escape(k)}</dt><dd class="num">{html.escape(v)}</dd></div>'
                    for k, v in stats)
    tint_attr = f' data-tint="{tint}"' if tint else ""
    return f"""  <section class="slide heavy case" id="{anchor}"{tint_attr} aria-label="Teczka {roman}: {html.escape(title)}">
    <p class="part mono">● Teczka {roman} · {html.escape(title)}</p>
    <article class="teczka {paper}">
      <p class="tab mono">{html.escape(tab)}</p>
      {'<p class="ribbon mono">Dane testowe · fikcyjne</p>' if mode == "synthetic" else ""}
      <div class="doc">
        <p class="mono kicker">{html.escape(kicker)}</p>
        <h2 class="film">{html.escape(title.split()[0])}<br><span class="acc">{html.escape(" ".join(title.split()[1:]))}</span></h2>
        <p class="stamp mono">{STAMPS[mode]}</p>
        <p class="mono desc">{desc}</p>
        <dl class="mono stats3">
{dl}
        </dl>
        <p class="mono meta">{html.escape(meta)}</p>
        <div class="actions">
          <a class="btn primary mono" href="{show}">Otwórz akta</a>
          <a class="btn mono" href="{make}">Zrób własne</a>
        </div>
      </div>
      <figure class="exhibit">
        <p class="mono ex-tab">{html.escape(ex_label)}</p>
        <span class="mono ex-stamp" aria-hidden="true">{html.escape(ex_stamp)}</span>
        {exhibit}
        <figcaption class="mono">{ex_caption}</figcaption>
      </figure>
    </article>
  </section>"""


def youtube_card(d: dict, mode: str, roman: str = "I") -> str:
    a = d.get("all_time") or {}
    y = d.get("yoy") or {}
    ch = y.get("change_same_period")
    yoy = "—" if ch is None else ("+" if ch >= 0 else "−") + f"{abs(round(ch * 100))}%"
    fy, ly = a.get("first_year", "?"), a.get("last_year", "?")
    per = html.escape(str(d.get("period_label", "")))
    py = a.get("peak_year") or {}
    span = f"{str(fy)[2:]}–{str(ly)[2:]}"
    return folder(
        anchor="yt", roman=roman, tab=f"Teczka {roman} · nr YT/{span}", paper="aged",
        kicker=f"Akta archiwalne · Google Takeout · {fy}–{ly}", title="YouTube Wrapped", mode=mode,
        desc=(f"Całe archiwum oglądania, a potem rok {per} rozebrany na czynniki: podejrzany nr 1, "
              f"kanał miesiąca, rytuały, nocna zmiana, quiz i typ widza."),
        stats=[("filmów w aktach", fmt((a.get("totals") or {}).get("videos", 0))),
               (f"w {d.get('period_label', '')}", fmt((d.get("totals") or {}).get("videos", 0))),
               ("rok do roku", yoy)],
        meta="25 slajdów · część I: całe akta · część II: rok",
        show="youtube/", make="make-youtube.html", exhibit=years_svg(d), tint="youtube",
        ex_label=f"Dowód A · filmy rok po roku", ex_stamp="Nr 1",
        ex_caption=(f"Rekordowy rok: <b>{html.escape(str(py.get('year', '—')))}</b> · "
                    f"{fmt(py.get('count', 0))} filmów.") if py else "")


def hermes_slides(d: dict) -> int:
    """Liczba slajdów strony Hermes: 12 stałych + slajd pochodzenia skilli, gdy są dane."""
    return 12 + (1 if d.get("skills_origin") else 0)


def hermes_card(d: dict, mode: str, roman: str = "II") -> str:
    t = d.get("totals") or {}
    b = d.get("busiest_day") or {}
    peak = d.get("peak_hour_human")
    return folder(
        anchor="hermes", roman=roman, tab=f"Teczka {roman} · nr 2026/H", paper="fresh",
        kicker=f"Akta sezonu · {d.get('edition', '')}", title="Hermes Wrapped", mode=mode,
        desc=("Sezon pracy z agentem Hermes z lokalnej bazy stanu: eskalacja spraw, godziny przesłuchań, "
              "arsenał narzędzi, informatorzy (modele), ty kontra automaty i typ detektywa."),
        stats=[("sesji", fmt(t.get("sessions", 0))), ("dni w terenie", fmt(t.get("days_active", 0))),
               ("użyć narzędzi", fmt(t.get("tool_calls", 0)))],
        meta=f"{hermes_slides(d)} slajdów · jeden sezon",
        show="hermes/", make="make-hermes.html", exhibit=clock_svg(d),
        ex_label="Dowód B · godziny przesłuchań", ex_stamp="22:00" if peak is None else f"{peak:02d}:00",
        ex_caption=(f"Najczęściej o <b>{peak:02d}:00</b>" if peak is not None else "Godziny wiadomości")
                   + (f" · rekord: {fmt(b['count'])} sesji jednego dnia." if b.get("count") else "."))


GITHUB_SLIDES = 12


def slides_of(kind: str, d: dict) -> int:
    if kind == "any":
        return sum(any_slides(x) for x in (d.get("sources") or {}).values())
    return {"youtube": 25, "github": GITHUB_SLIDES}.get(kind) or hermes_slides(d)


def github_card(d: dict, mode: str, roman: str = "III") -> str:
    a = d.get("all_time") or {}
    at, t = a.get("totals") or {}, d.get("totals") or {}
    fy, ly = a.get("first_year", "?"), a.get("last_year", "?")
    py = a.get("peak_year") or {}
    top = (a.get("top_repos") or [{}])[0]
    return folder(
        anchor="gh", roman=roman, tab=f"Teczka {roman} · nr GH/{str(fy)[2:]}–{str(ly)[2:]}", paper="fresh",
        kicker=f"Akta jawne · publiczne repozytoria · {fy}–{ly}", title="GitHub Wrapped", mode=mode,
        desc=(f"Wyłącznie publiczne repozytoria (bez prywatnych i forków): kronika commitów od {fy}, "
              f"podejrzany nr 1, języki zeznań, godziny i serie, repo miesiąca w {d.get('year', '')}, "
              "quiz i typ programisty."),
        stats=[("commitów w aktach", fmt(at.get("commits", 0))), ("publicznych repo", fmt(at.get("repos", 0))),
               (f"w {d.get('year', '')}", fmt(t.get("commits", 0)))],
        meta=f"{GITHUB_SLIDES} slajdów · całe jawne archiwum + rok {d.get('year', '')}",
        show="github/", make="make-github.html",
        exhibit=years_svg(d, a.get("per_year"), "Commity"), tint="github",
        ex_label="Dowód C · commity rok po roku", ex_stamp="Jawne",
        ex_caption=((f"Rekordowy rok: <b>{html.escape(str(py.get('year', '—')))}</b> · {fmt(py.get('count', 0))} commitów"
                     if py else "Commity rok po roku")
                    + (f" · najgrubsza teczka: <b>{html.escape(str(top['name']))}</b>." if top.get("name") else ".")))


def any_card(d: dict, mode: str, roman: str = "IV") -> str:
    src = d.get("sources") or {}
    t, z = src.get("treningi") or {}, src.get("zadania") or {}

    def at(x):
        return ((x.get("all_time") or {}).get("totals") or {}).get("records", 0)
    counts = " + ".join(str(any_slides(x)) for x in src.values())
    zs = z.get("source") or {}
    return folder(
        anchor="any", roman=roman, tab=f"Teczka {roman} · nr DA/CSV+JSON", paper="fresh",
        kicker="Akta dowolne · CSV · TSV · JSON · JSONL · jeden silnik", title="Dowolne akta", mode=mode,
        desc=("Jeden silnik dla każdego eksportu: CSV z arkusza albo JSON z Notion. Mały plik mapowania mówi, "
              "co jest datą, co pozycją, co grupą i co liczbą — slajdy powstają tylko z tego, co plik naprawdę "
              "zawiera. Na stronie przełączasz dwie fikcyjne teczki."),
        stats=[("plików w teczce", str(len(src))), ("treningów w aktach", fmt(at(t))), ("zadań w aktach", fmt(at(z)))],
        meta=f"{counts} slajdów · dwie teczki, przełącznik u góry strony",
        show="any/", make="make-any.html", exhibit=any_svg(src), tint="any",
        ex_label="Dowód D · dwa pliki rok po roku", ex_stamp="2 pliki",
        ex_caption=(f"Ten sam silnik, dwa formaty: <b>treningi.csv</b> ({fmt(at(t))} wierszy) i "
                    f"<b>zadania.json</b> ({fmt(at(z))} ukończonych z {fmt(zs.get('rows', 0))} rekordów)."))


CARDS = {"youtube": youtube_card, "hermes": hermes_card, "github": github_card, "any": any_card}
NAMES = {"youtube": "YouTube", "hermes": "Hermes", "github": "GitHub", "any": "Dowolne akta"}


def cover_stats(parts: dict) -> str:
    rows = [("teczek", str(len(parts))), ("slajdów", str(sum(slides_of(k, parts[k]) for k in parts)))]
    if "youtube" in parts:
        rows.append(("filmów w aktach", fmt(((parts["youtube"].get("all_time") or {}).get("totals") or {}).get("videos", 0))))
    if "hermes" in parts:
        rows.append(("sesji z agentem", fmt((parts["hermes"].get("totals") or {}).get("sessions", 0))))
    if "github" in parts:
        rows.append(("commitów jawnych", fmt(((parts["github"].get("all_time") or {}).get("totals") or {}).get("commits", 0))))
    return "\n".join(f'      <div><dt>{k}</dt><dd class="num">{v}</dd></div>' for k, v in rows)


def toc(parts: dict) -> str:
    out = []
    for roman, k in zip(ROMANS, parts):
        d = parts[k]
        if k == "any":
            out.append(f'      <li><a href="#any"><span>Teczka {roman}</span> Dowolne akta <b>CSV · JSON</b></a></li>')
        elif k in ("youtube", "github"):
            a = d.get("all_time") or {}
            out.append(f'      <li><a href="#{"yt" if k == "youtube" else "gh"}"><span>Teczka {roman}</span> '
                       f'{NAMES[k]} Wrapped <b>{a.get("first_year", "")}–{a.get("last_year", "")}</b></a></li>')
        else:
            out.append(f'      <li><a href="#hermes"><span>Teczka {roman}</span> Hermes Wrapped '
                       f'<b>{html.escape(str(d.get("edition", "")))}</b></a></li>')
    return "\n".join(out)


def write_catalog(out: Path, parts: dict, modes: dict) -> None:
    """parts: {"youtube": …, "hermes": …, "github": …} (kolejność = kolejność teczek); modes: klucz → synthetic|published|own."""
    tpl = (THEME / "catalog" / "index.html").read_text(encoding="utf-8")
    vals = set(modes.values())
    today = datetime.now().strftime("%Y-%m-%d")
    names = NAMES
    if vals == {"synthetic"}:
        stamp, kicker = STAMPS["synthetic"], "Archiwum WF · przykładowe akta"
        lede = ("Pełnoekranowe podsumowania w stylu filmu noir, slajd po slajdzie. Teczki poniżej to "
                "<b>przykład na fikcyjnych danych</b> — własne zbudujesz lokalnie z eksportu, nic nie wychodzi z komputera.")
        foot = ("Wszystkie liczby, kanały i tytuły w tych teczkach są <b>fikcyjne</b> — wygenerowane przez "
                f"adaptery fixture'ów. Zbudowano {today}.")
    elif "own" in vals:
        stamp, kicker = STAMPS["own"], "Archiwum prywatne · Twoje akta"
        lede = ("Twoje podsumowania w stylu filmu noir, zbudowane lokalnie z Twoich eksportów. "
                "Strona jest w pełni statyczna i nie wysyła niczego w świat.")
        foot = ("Ta kopia zawiera <b>Twoje prawdziwe dane</b>. Nie publikuj jej, jeśli nie chcesz ich pokazać. "
                f"Zbudowano {today}.")
    else:
        stamp, kicker = STAMPS["published"], "Archiwum WF · akta odtajnione"
        real_k = [k for k, m in modes.items() if m == "published"]
        real = [names[k] for k in real_k]
        fict = [names[k] for k, m in modes.items() if m == "synthetic"]
        lede = (f"Pełnoekranowe podsumowania w stylu filmu noir, slajd po slajdzie. "
                f"{'Teczki' if len(real) > 1 else 'Teczka'} {' i '.join(real)} "
                f"to <b>prawdziwe akta autora</b>")
        lede += (f"; {'teczki' if len(fict) > 1 else 'teczka'} {' i '.join(fict)} to przykład na "
                 "<b>fikcyjnych danych</b>." if fict else ".")
        lede += " Własne zbudujesz lokalnie, z własnego eksportu."
        foot_parts = []
        if "hermes" in real_k:
            foot_parts.append("Teczka Hermes: opublikowane są wyłącznie <b>agregaty</b> — liczby, nazwy narzędzi "
                              "i modeli, przefiltrowane tytuły spraw; bez treści rozmów, promptów i identyfikatorów. "
                              "Wybrane tytuły zostały świadomie utajnione.")
        if "github" in real_k:
            foot_parts.append("Teczka GitHub: wyłącznie <b>publiczne repozytoria</b> (bez prywatnych i forków) — "
                              "liczby commitów, daty, języki i nazwy repo; bez treści commitów.")
        if "youtube" in real_k:
            foot_parts.append("Teczka YouTube: wyłącznie <b>agregaty</b> z historii oglądania, po filtrach wykluczeń.")
        foot = " ".join(foot_parts)
        if fict:
            foot += (f" {'Teczki' if len(fict) > 1 else 'Teczka'} {' i '.join(fict)}: wszystkie liczby i nazwy są <b>fikcyjne</b> "
                     "(DANE TESTOWE) — wygenerowane przez adaptery fixture'ów.")
        foot += f" Zbudowano {today}."
    romans = dict(zip(parts, ROMANS))
    folders = [CARDS[k](parts[k], modes[k], romans[k]) for k in parts]
    synthetic_all = vals == {"synthetic"}
    page = (tpl.replace("{{FOLDERS}}", "\n".join(folders)).replace("{{STAMP}}", stamp)
            .replace("{{KICKER}}", kicker).replace("{{LEDE}}", lede).replace("{{FOOT}}", foot)
            .replace("{{COVERSTATS}}", cover_stats(parts)).replace("{{TOC}}", toc(parts))
            .replace("{{TESTDATA}}", '<p class="testdata mono">DANE TESTOWE · fikcyjne przykłady</p>'
                     if synthetic_all else "")
            .replace("{{BODYCLASS}}", "testdata-on" if synthetic_all else ""))
    (out / "index.html").write_text(page, encoding="utf-8")
    for f in ("style.css", "make-youtube.html", "make-hermes.html", "make-github.html", "make-any.html"):
        shutil.copyfile(THEME / "catalog" / f, out / f)


REQUIRED = {"youtube": ("all_time", "totals", "per_year"), "hermes": ("totals", "edition"),
            "github": ("all_time", "totals", "per_month", "user")}


def load_published(src: Path, kind: str) -> dict | None:
    """showcase/<kind>.json → dict po walidacji; None, gdy pliku nie ma (wtedy fixture)."""
    f = src / f"{kind}.json"
    if not f.is_file():
        return None
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise BuildError(f"{f}: niepoprawny JSON ({e})")
    missing = [k for k in REQUIRED[kind] if k not in data]
    if missing:
        raise BuildError(f"{f}: brak kluczy {missing} — to nie wygląda na data.json z ekstraktora {kind}.")
    excluded = guard.load_exclude(src / f"{kind}_exclude.txt")
    hits = guard.check_json(data, f.name, excluded)
    if hits:
        raise BuildError(f"{f} nie przeszedł strażnika publikacji:\n  " + "\n  ".join(hits[:20]))
    return data


def build(out: Path, youtube: Path | None = None, hermes_db: Path | None = None,
          hermes_skills: Path | None = None, year: int | None = None, tz: str = "Europe/Warsaw",
          published: Path | None = None, excl: dict | None = None,
          hermes_plugins: Path | None = None, hermes_library: Path | None = None,
          github_user: str | None = None, github_input: Path | None = None) -> dict:
    if published is not None and (youtube or hermes_db or github_user or github_input):
        raise BuildError("--published łączy się tylko z --out (bez --youtube/--hermes-db/--github-*).")
    if github_user and github_input:
        raise BuildError("Podaj --github-user albo --github-input, nie oba.")
    if published is not None and not Path(published).is_dir():
        raise BuildError(f"Nie ma katalogu showcase: {published}")
    demo = youtube is None and hermes_db is None and github_user is None and github_input is None
    for p in (youtube, hermes_db, *(excl or {}).values()):
        if p is not None and not Path(p).is_file():
            raise BuildError(f"Nie ma pliku wejściowego: {p}")
    if github_input is not None and not Path(github_input).is_dir():
        raise BuildError(f"Nie ma katalogu zrzutu GitHub: {github_input}")
    pub = {k: load_published(Path(published), k) for k in KINDS} if published else {}
    out = Path(out).resolve()
    prepare_out(out, demo)
    parts, modes = {}, {}
    summary = {"out": str(out), "demo": demo, "mode": "published" if published else ("demo" if demo else "own")}

    def mode_of(d: dict) -> str:
        return "synthetic" if d.get("synthetic") else ("published" if published else "own")

    with tempfile.TemporaryDirectory(prefix="wrapped-factory-") as tmp:
        work = Path(tmp)
        if demo or youtube:
            if pub.get("youtube") is not None:
                yd = pub["youtube"]
                copy_page("youtube", out / "youtube", Path(published) / "youtube.json")
            else:
                yd = build_youtube(work, out, Path(youtube) if youtube else None,
                                   year if year is not None else (None if demo else datetime.now().year), tz, excl)
            parts["youtube"] = yd
            modes["youtube"] = mode_of(yd)
            summary["youtube"] = {"all_time": yd["all_time"]["totals"]["videos"], "year": yd["totals"]["videos"],
                                  "yoy_same_period": (yd.get("yoy") or {}).get("change_same_period"),
                                  "synthetic": bool(yd.get("synthetic")), "source": modes["youtube"]}
        if demo or hermes_db:
            if pub.get("hermes") is not None:
                hd = pub["hermes"]
                copy_page("hermes", out / "hermes", Path(published) / "hermes.json")
            else:
                hd = build_hermes(work, out, Path(hermes_db) if hermes_db else None,
                                  Path(hermes_skills) if hermes_skills else None, tz, excl,
                                  Path(hermes_plugins) if hermes_plugins else None,
                                  Path(hermes_library) if hermes_library else None)
            parts["hermes"] = hd
            modes["hermes"] = mode_of(hd)
            summary["hermes"] = {"sessions": hd["totals"]["sessions"], "edition": hd.get("edition"),
                                 "synthetic": bool(hd.get("synthetic")), "source": modes["hermes"]}
        if demo or github_user or github_input:
            if pub.get("github") is not None:
                gd = pub["github"]
                copy_page("github", out / "github", Path(published) / "github.json")
            else:
                gd = build_github(work, out, github_user, Path(github_input) if github_input else None,
                                  year if not demo else None, tz, excl)
            parts["github"] = gd
            modes["github"] = mode_of(gd)
            summary["github"] = {"user": gd.get("user"), "repos": gd["all_time"]["totals"]["repos"],
                                 "commits": gd["all_time"]["totals"]["commits"], "year": gd.get("year"),
                                 "year_commits": gd["totals"]["commits"],
                                 "synthetic": bool(gd.get("synthetic")), "source": modes["github"]}
        if demo:                                  # demo i --published: teczka IV zawsze z fikcyjnych przykładów
            ad = build_any_examples(work, out)
            parts["any"] = ad
            modes["any"] = "synthetic"
            summary["any"] = {slug: {"records": d["totals"]["records"],
                                     "all_time": d["all_time"]["totals"]["records"],
                                     "slides": any_slides(d), "synthetic": bool(d.get("synthetic"))}
                              for slug, d in ad["sources"].items()}
    write_catalog(out, parts, modes)
    if demo:
        (out / BUILD_MARKER).write_text("build demo/showcase — katalog można bezpiecznie odtworzyć\n",
                                        encoding="utf-8")
        (out / ".nojekyll").write_text("", encoding="utf-8")   # GitHub Pages: serwuj pliki 1:1
        excluded = [n for k in KINDS if published
                    for n in guard.load_exclude(Path(published) / f"{k}_exclude.txt")]
        hits = guard.check_path(out, excluded)
        if hits:
            raise BuildError("Build nie przeszedł strażnika publikacji:\n  " + "\n  ".join(hits[:20]))
    return summary


def own_any_index(slug: str, data: dict) -> str:
    """index.html strony Dowolnych akt dla JEDNEJ własnej teczki (zakładka tylko dla niej)."""
    tpl = (THEME / "any" / "index.html").read_text(encoding="utf-8")
    fmt_ = str((data.get("source") or {}).get("format") or "").upper()
    label = html.escape(" · ".join(x for x in (str(data.get("title") or slug), fmt_) if x))
    tab = (f'\n    <button type="button" role="tab" id="tab-{slug}" data-src="{slug}" aria-selected="true" '
           f'aria-controls="deck" tabindex="0">{label}</button>')
    if len(ANY_TABS_RE.findall(tpl)) != 1 or tpl.count(ANY_HOME) != 1 or tpl.count(ANY_ENGINE) != 1 \
            or tpl.count('aria-labelledby="tab-treningi"') != 1:
        raise BuildError("themes/noir/any/index.html zmienił się — nie umiem zbudować strony jednej teczki.")
    page = ANY_TABS_RE.sub(lambda m: m.group(1) + tab + m.group(3), tpl)
    page = page.replace(ANY_HOME, "").replace(ANY_ENGINE, ANY_ENGINE_OWN)
    return page.replace('aria-labelledby="tab-treningi"', f'aria-labelledby="tab-{slug}"')


OWN_ROOT_INDEX = """<!doctype html>
<html lang="pl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'">
<meta http-equiv="refresh" content="0; url=any/">
<title>Twoje akta</title>
</head>
<body>
<p><a href="any/">Otwórz swoje akta →</a></p>
</body>
</html>
"""


def preview_hint(out: Path, sub: str) -> str:
    return (f"Podgląd: python3 -m http.server 8000 --directory {out}\n"
            f"  potem otwórz w przeglądarce: http://127.0.0.1:8000/{sub}")


def build_any(out: Path, src: Path, mapping: Path, slug: str = "akta", year: int | None = None,
              tz: str = "Europe/Warsaw", exclude_values: Path | None = None) -> dict:
    """Dowolne akta: dowolny CSV/JSON + mapowanie → OUT/any/ (strona jednej teczki) + OUT/any/<slug>/{data,mapping}.json."""
    if not ANY_SLUG_RE.fullmatch(slug or ""):
        raise BuildError(f"--any-slug „{slug}”: dozwolone małe litery, cyfry i myślniki (do 40 znaków).")
    for p in (src, mapping, exclude_values):
        if p is not None and not Path(p).is_file():
            raise BuildError(f"Nie ma pliku wejściowego: {p}")
    out = Path(out).resolve()
    prepare_out(out, demo=False)
    with tempfile.TemporaryDirectory(prefix="wrapped-factory-any-") as tmp:
        data_json = Path(tmp) / "data.json"
        args = [ANY_ADAPTER / "extract.py", "--input", src, "--mapping", mapping, "--out", data_json, "--tz", tz]
        if year:
            args += ["--year", str(year)]
        if exclude_values:
            args += ["--exclude-values", exclude_values]
        print(run(args))
        data = json.loads(data_json.read_text(encoding="utf-8"))
        smap = sanitized_mapping(Path(src), Path(mapping), data)
        for obj, name in ((data, "data.json"), (smap, "mapping.json")):
            hits = guard.check_json(obj, name)
            if hits:
                raise BuildError(f"{name} nie przeszedł strażnika publikacji:\n  " + "\n  ".join(hits[:20]))
        page = own_any_index(slug, data)
        dest = out / "any"
        (dest / slug).mkdir(parents=True, exist_ok=True)
        for f in ("app.js", "style.css"):
            shutil.copyfile(THEME / "any" / f, dest / f)
        (dest / "index.html").write_text(page, encoding="utf-8")
        shutil.copyfile(data_json, dest / slug / "data.json")
        (dest / slug / "mapping.json").write_text(json.dumps(smap, ensure_ascii=False, indent=1) + "\n",
                                                  encoding="utf-8")
        (out / "index.html").write_text(OWN_ROOT_INDEX, encoding="utf-8")
    hits = guard.check_path(out)
    if hits:
        shutil.rmtree(dest, ignore_errors=True)
        (out / "index.html").unlink(missing_ok=True)
        raise BuildError("Strona nie przeszła strażnika publikacji:\n  " + "\n  ".join(hits[:20]))
    t = data["totals"]
    hint = preview_hint(out, "any/")
    print(f"Strona: {dest / 'index.html'} ({any_slides(data)} slajdów)\n{hint}")
    return {"out": str(out), "mode": "synthetic" if data.get("synthetic") else "own",
            "any_file": {"slug": slug, "title": data.get("title"), "edition": data.get("edition"),
                         "records": t["records"], "all_time": data["all_time"]["totals"]["records"],
                         "available": data.get("available"), "synthetic": bool(data.get("synthetic")),
                         "slides": any_slides(data), "page": "any/index.html",
                         "preview": f"python3 -m http.server 8000 --directory {out}",
                         "url": "http://127.0.0.1:8000/any/"}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Wrapped Factory — statyczny build katalogu i showcase'ów")
    ap.add_argument("--out", required=True, help="katalog wyjściowy (dla własnych danych: poza repo, pusty)")
    ap.add_argument("--youtube", type=Path, help="Takeout .zip albo historia oglądania.json (własne dane)")
    ap.add_argument("--hermes-db", type=Path, help="Hermes state.db (własne dane, tylko odczyt)")
    ap.add_argument("--hermes-skills-dir", type=Path, help="katalog skilli do policzenia (opcjonalnie)")
    ap.add_argument("--hermes-plugins-dir", type=Path, help="katalog wtyczek Hermesa (pochodzenie skilli, opcjonalnie)")
    ap.add_argument("--hermes-library-list", type=Path, metavar="FILE",
                    help="prywatna lista nazw skilli z Twojej biblioteki (opcjonalnie, poza gitem)")
    ap.add_argument("--github-user", metavar="LOGIN",
                    help="login GitHub — pobiera WYŁĄCZNIE publiczne repo przez GitHub REST (token opcjonalnie w GH_TOKEN)")
    ap.add_argument("--github-input", type=Path, metavar="DIR",
                    help="zrzut z adapters/github_public/extract.py --dump (offline, zamiast --github-user)")
    ap.add_argument("--github-exclude-repos", type=Path, metavar="FILE",
                    help="przekazywane do ekstraktora GitHub jako --exclude-repos")
    ap.add_argument("--year", type=int, help="rok edycji YouTube/GitHub (domyślnie bieżący; demo: 2026)")
    ap.add_argument("--tz", default="Europe/Warsaw")
    ap.add_argument("--published", type=Path, metavar="DIR",
                    help="tryb publikacji: DIR/youtube.json, DIR/hermes.json, DIR/github.json (kuratorowane data.json) trafiają "
                         "do OUT zamiast fixture'ów; brakujący plik → fikcyjny przykład dla tej teczki")
    ap.add_argument("--youtube-exclude-channels", type=Path, metavar="FILE",
                    help="przekazywane do ekstraktora YouTube jako --exclude-channels")
    ap.add_argument("--youtube-exclude-titles", type=Path, metavar="FILE",
                    help="przekazywane do ekstraktora YouTube jako --exclude-titles")
    ap.add_argument("--hermes-exclude-titles", type=Path, metavar="FILE",
                    help="przekazywane do ekstraktora Hermes jako --exclude-titles")
    ap.add_argument("--any-file", type=Path, metavar="FILE",
                    help="Dowolne akta: eksport CSV/TSV/JSON/JSONL z dowolnego narzędzia (razem z --any-mapping)")
    ap.add_argument("--any-mapping", type=Path, metavar="FILE",
                    help="mapowanie kolumn dla --any-file (schemat: adapters/any_file/MAPPING.md)")
    ap.add_argument("--any-slug", default=None, metavar="NAZWA",
                    help="nazwa teczki: OUT/any/<NAZWA>/data.json (domyślnie: akta, dla --events: zdarzenia)")
    ap.add_argument("--events", type=Path, metavar="FILE",
                    help="events.jsonl z konektora (Connector Kit) — skrót dla --any-file FILE "
                         "--any-mapping connectors/STANDARD.mapping.json")
    ap.add_argument("--any-exclude-values", type=Path, metavar="FILE",
                    help="przekazywane do ekstraktora Dowolnych akt jako --exclude-values")
    a = ap.parse_args(argv)
    if a.events:
        if a.any_file:
            print("BŁĄD: podaj --events albo --any-file, nie oba.", file=sys.stderr)
            return 2
        a.any_file = a.events
        a.any_mapping = a.any_mapping or STANDARD_MAPPING
        a.any_slug = a.any_slug or "zdarzenia"
    a.any_slug = a.any_slug or "akta"
    if a.any_file or a.any_mapping:
        if not (a.any_file and a.any_mapping):
            print("BŁĄD: --any-file wymaga --any-mapping (i odwrotnie).", file=sys.stderr)
            return 2
        if a.youtube or a.hermes_db or a.github_user or a.github_input or a.published:
            print("BŁĄD: --any-file/--events buduje osobno (bez --youtube/--hermes-db/--github-*/--published).",
                  file=sys.stderr)
            return 2
        try:
            s = build_any(Path(a.out), a.any_file, a.any_mapping, a.any_slug, a.year, a.tz, a.any_exclude_values)
        except BuildError as e:
            print(f"BŁĄD: {e}", file=sys.stderr)
            return 2
        print(json.dumps(s, ensure_ascii=False))
        return 0
    excl = {k: v for k, v in (("yt_channels", a.youtube_exclude_channels), ("yt_titles", a.youtube_exclude_titles),
                              ("hermes_titles", a.hermes_exclude_titles), ("github_repos", a.github_exclude_repos)) if v}
    try:
        s = build(Path(a.out), a.youtube, a.hermes_db, a.hermes_skills_dir, a.year, a.tz, a.published, excl,
                  a.hermes_plugins_dir, a.hermes_library_list, a.github_user, a.github_input)
    except BuildError as e:
        print(f"BŁĄD: {e}", file=sys.stderr)
        return 2
    print(preview_hint(Path(s["out"]), ""))
    print(json.dumps(s, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
