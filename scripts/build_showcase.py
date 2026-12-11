#!/usr/bin/env python3
"""Wrapped Factory — buduje statyczną stronę: katalog + YouTube Wrapped + Hermes Wrapped.

Demo (dane fikcyjne, generowane w katalogu tymczasowym):
  python3 scripts/build_showcase.py --out dist

Własne dane (katalog wyjściowy POZA repozytorium, pusty albo nieistniejący):
  python3 scripts/build_showcase.py --youtube ~/takeout.zip --out ~/wrapped-prywatne
  python3 scripts/build_showcase.py --hermes-db ~/kopia/state.db [--hermes-skills-dir DIR] --out ~/hermes-prywatne

Wynik: OUT/index.html (katalog), OUT/make-*.html (instrukcje), OUT/youtube/ i/lub OUT/hermes/
(index.html, app.js, style.css, data.json). Wyłącznie ścieżki względne, zero zewnętrznych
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
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
THEME = REPO / "themes" / "noir"
YT_ADAPTER = REPO / "adapters" / "youtube_takeout"
HERMES_ADAPTER = REPO / "adapters" / "hermes_state"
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


def build_youtube(work: Path, out: Path, takeout: Path | None, year: int | None, tz: str) -> dict:
    if takeout is None:
        takeout = work / "takeout-synthetic.zip"
        run([YT_ADAPTER / "make_fixture.py", "--out", takeout, "--history", "--ritual",
             "--locale", "pl", "--seed", "7"])
        year = DEMO_YEAR
    data = work / "youtube-data.json"
    args = [YT_ADAPTER / "extract.py", "--input", takeout, "--out", data, "--tz", tz]
    if year:
        args += ["--year", str(year)]
    print(run(args))
    return copy_page("youtube", out / "youtube", data)


def build_hermes(work: Path, out: Path, db: Path | None, skills: Path | None, tz: str) -> dict:
    if db is None:
        db = work / "hermes-fixture" / "state.db"
        skills = work / "hermes-fixture" / "skills"
        run([HERMES_ADAPTER / "make_fixture.py", "--out", db, "--skills-out", skills])
    data = work / "hermes-data.json"
    args = [HERMES_ADAPTER / "extract.py", "--db", db, "--out", data, "--tz", tz]
    if skills:
        args += ["--skills-dir", skills]
    print(run(args))
    return copy_page("hermes", out / "hermes", data)


def youtube_card(d: dict) -> str:
    a, y = d["all_time"], d.get("yoy") or {}
    ch = y.get("change_same_period")
    yoy = "—" if ch is None else ("+" if ch >= 0 else "−") + f"{abs(round(ch * 100))}%"
    return f"""    <article class="card">
      <p class="mono tab">Teczka YT · {html.escape(str(a['first_year']))}–{html.escape(str(a['last_year']))}</p>
      <h2 class="film">YouTube <span class="acc">Wrapped</span></h2>
      <p class="mono desc">Całe archiwum oglądania z Google Takeout, a potem rok {html.escape(str(d['period_label']))} rozebrany na czynniki: podejrzany nr 1, kanał miesiąca, rytuały, nocna zmiana, quiz i typ widza.</p>
      <dl class="mono">
        <div><dt>filmów w aktach</dt><dd>{fmt(a['totals']['videos'])}</dd></div>
        <div><dt>w {html.escape(str(d['period_label']))}</dt><dd>{fmt(d['totals']['videos'])}</dd></div>
        <div><dt>r/r</dt><dd class="acc">{yoy}</dd></div>
      </dl>
      <p class="mono slides">25 slajdów · część I: całe akta · część II: rok</p>
      <div class="actions">
        <a class="btn primary mono" href="youtube/">Zobacz przykład</a>
        <a class="btn mono" href="make-youtube.html">Zrób własny</a>
      </div>
    </article>"""


def hermes_card(d: dict) -> str:
    t = d["totals"]
    return f"""    <article class="card">
      <p class="mono tab">Teczka H · {html.escape(d['edition'])}</p>
      <h2 class="film">Hermes <span class="acc">Wrapped</span></h2>
      <p class="mono desc">Sezon pracy z agentem Hermes z lokalnej bazy stanu: eskalacja spraw, godziny przesłuchań, arsenał narzędzi, informatorzy (modele), ty kontra automaty i typ detektywa.</p>
      <dl class="mono">
        <div><dt>sesji</dt><dd>{fmt(t['sessions'])}</dd></div>
        <div><dt>dni w terenie</dt><dd>{fmt(t['days_active'])}</dd></div>
        <div><dt>użyć narzędzi</dt><dd class="acc">{fmt(t['tool_calls'])}</dd></div>
      </dl>
      <p class="mono slides">12 slajdów · jeden sezon</p>
      <div class="actions">
        <a class="btn primary mono" href="hermes/">Zobacz przykład</a>
        <a class="btn mono" href="make-hermes.html">Zrób własny</a>
      </div>
    </article>"""


def write_catalog(out: Path, cards: list[str], synthetic: bool) -> None:
    tpl = (THEME / "catalog" / "index.html").read_text(encoding="utf-8")
    stamp = "Dane testowe" if synthetic else "Ściśle prywatne"
    foot = ("Wszystkie liczby, kanały i tytuły w przykładach są <b>fikcyjne</b> — wygenerowane przez "
            "adaptery fixture'ów. Zbudowano " + datetime.now().strftime("%Y-%m-%d") + ".") if synthetic else \
           ("Ta kopia zawiera <b>Twoje prawdziwe dane</b>. Nie publikuj jej, jeśli nie chcesz ich pokazać. "
            "Zbudowano " + datetime.now().strftime("%Y-%m-%d") + ".")
    page = (tpl.replace("{{CARDS}}", "\n".join(cards)).replace("{{STAMP}}", stamp).replace("{{FOOT}}", foot)
            .replace("{{TESTDATA}}", '<p class="testdata mono">DANE TESTOWE · fikcyjne przykłady</p>' if synthetic else ""))
    (out / "index.html").write_text(page, encoding="utf-8")
    for f in ("style.css", "make-youtube.html", "make-hermes.html"):
        shutil.copyfile(THEME / "catalog" / f, out / f)


def build(out: Path, youtube: Path | None = None, hermes_db: Path | None = None,
          hermes_skills: Path | None = None, year: int | None = None, tz: str = "Europe/Warsaw") -> dict:
    demo = youtube is None and hermes_db is None
    for p in (youtube, hermes_db):
        if p is not None and not Path(p).is_file():
            raise BuildError(f"Nie ma pliku wejściowego: {p}")
    out = Path(out).resolve()
    prepare_out(out, demo)
    cards, summary = [], {"out": str(out), "demo": demo}
    with tempfile.TemporaryDirectory(prefix="wrapped-factory-") as tmp:
        work = Path(tmp)
        if demo or youtube:
            yd = build_youtube(work, out, Path(youtube) if youtube else None,
                               year if year is not None else (None if demo else datetime.now().year), tz)
            cards.append(youtube_card(yd))
            summary["youtube"] = {"all_time": yd["all_time"]["totals"]["videos"], "year": yd["totals"]["videos"],
                                  "yoy_same_period": (yd.get("yoy") or {}).get("change_same_period"),
                                  "synthetic": yd["synthetic"]}
        if demo or hermes_db:
            hd = build_hermes(work, out, Path(hermes_db) if hermes_db else None,
                              Path(hermes_skills) if hermes_skills else None, tz)
            cards.append(hermes_card(hd))
            summary["hermes"] = {"sessions": hd["totals"]["sessions"], "edition": hd["edition"],
                                 "synthetic": hd["synthetic"]}
    synthetic = all(v.get("synthetic") for k, v in summary.items() if isinstance(v, dict))
    write_catalog(out, cards, synthetic)
    if demo:
        (out / BUILD_MARKER).write_text("demo build — fikcyjne dane, katalog można bezpiecznie odtworzyć\n",
                                        encoding="utf-8")
        (out / ".nojekyll").write_text("", encoding="utf-8")   # GitHub Pages: serwuj pliki 1:1
    return summary


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Wrapped Factory — statyczny build katalogu i showcase'ów")
    ap.add_argument("--out", required=True, help="katalog wyjściowy (dla własnych danych: poza repo, pusty)")
    ap.add_argument("--youtube", type=Path, help="Takeout .zip albo historia oglądania.json (własne dane)")
    ap.add_argument("--hermes-db", type=Path, help="Hermes state.db (własne dane, tylko odczyt)")
    ap.add_argument("--hermes-skills-dir", type=Path, help="katalog skilli do policzenia (opcjonalnie)")
    ap.add_argument("--year", type=int, help="rok edycji YouTube (domyślnie bieżący; demo: 2026)")
    ap.add_argument("--tz", default="Europe/Warsaw")
    a = ap.parse_args(argv)
    try:
        s = build(Path(a.out), a.youtube, a.hermes_db, a.hermes_skills_dir, a.year, a.tz)
    except BuildError as e:
        print(f"BŁĄD: {e}", file=sys.stderr)
        return 2
    print(json.dumps(s, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
