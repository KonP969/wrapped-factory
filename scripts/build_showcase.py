#!/usr/bin/env python3
"""Wrapped Factory — buduje statyczną stronę: katalog + YouTube Wrapped + Hermes Wrapped.

Demo (dane fikcyjne, generowane w katalogu tymczasowym):
  python3 scripts/build_showcase.py --out dist

Publikacja (GitHub Pages): kuratorowane agregaty z showcase/ zamiast fixture'ów:
  python3 scripts/build_showcase.py --published showcase --out dist
  showcase/youtube.json, showcase/hermes.json — gotowe data.json z ekstraktorów; brak pliku → fixture.
  Każdy plik i cały wynik przechodzą scripts/publish_guard.py (fail-closed).

Własne dane (katalog wyjściowy POZA repozytorium, pusty albo nieistniejący):
  python3 scripts/build_showcase.py --youtube ~/takeout.zip --out ~/wrapped-prywatne
  python3 scripts/build_showcase.py --hermes-db ~/kopia/state.db [--hermes-skills-dir DIR] \
      [--hermes-plugins-dir DIR] [--hermes-library-list FILE] --out ~/hermes-prywatne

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
sys.path.insert(0, str(Path(__file__).resolve().parent))
import publish_guard as guard  # noqa: E402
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


def short_num(n: int) -> str:
    return str(n) if n < 1000 else f"{n / 1000:.1f}k".replace(".", ",").replace(",0k", "k")


def years_svg(d: dict) -> str:
    """Dowód A: filmy rok po roku (całe archiwum) — statyczny SVG, kolory w CSS."""
    rows = [r for r in d.get("per_year") or [] if isinstance(r, dict)]
    if not rows:
        return ""
    step, bw, h = 44, 30, 200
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
    label = f"Filmy rok po roku, {rows[0]['year']}–{rows[-1]['year']}"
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
           ex_label, ex_caption, ex_stamp) -> str:
    dl = "\n".join(f'          <div><dt>{html.escape(k)}</dt><dd class="num">{html.escape(v)}</dd></div>'
                    for k, v in stats)
    return f"""  <section class="slide heavy case" id="{anchor}" aria-label="Teczka {roman}: {html.escape(title)}">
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
        show="youtube/", make="make-youtube.html", exhibit=years_svg(d),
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


def cover_stats(parts: dict) -> str:
    rows = [("teczek", str(len(parts))), ("slajdów", str(sum(25 if k == "youtube" else hermes_slides(parts[k]) for k in parts)))]
    if "youtube" in parts:
        rows.append(("filmów w aktach", fmt(((parts["youtube"].get("all_time") or {}).get("totals") or {}).get("videos", 0))))
    if "hermes" in parts:
        rows.append(("sesji z agentem", fmt((parts["hermes"].get("totals") or {}).get("sessions", 0))))
    return "\n".join(f'      <div><dt>{k}</dt><dd class="num">{v}</dd></div>' for k, v in rows)


def toc(parts: dict) -> str:
    out = []
    for roman, k in zip(("I", "II"), parts):
        d = parts[k]
        if k == "youtube":
            a = d.get("all_time") or {}
            out.append(f'      <li><a href="#yt"><span>Teczka {roman}</span> YouTube Wrapped '
                       f'<b>{a.get("first_year", "")}–{a.get("last_year", "")}</b></a></li>')
        else:
            out.append(f'      <li><a href="#hermes"><span>Teczka {roman}</span> Hermes Wrapped '
                       f'<b>{html.escape(str(d.get("edition", "")))}</b></a></li>')
    return "\n".join(out)


def write_catalog(out: Path, parts: dict, modes: dict) -> None:
    """parts: {"youtube": data, "hermes": data} (kolejność = kolejność teczek); modes: klucz → synthetic|published|own."""
    tpl = (THEME / "catalog" / "index.html").read_text(encoding="utf-8")
    vals = set(modes.values())
    today = datetime.now().strftime("%Y-%m-%d")
    names = {"youtube": "YouTube", "hermes": "Hermes"}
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
        real = [names[k] for k, m in modes.items() if m == "published"]
        fict = [names[k] for k, m in modes.items() if m == "synthetic"]
        lede = (f"Pełnoekranowe podsumowania w stylu filmu noir, slajd po slajdzie. Teczka {' i '.join(real)} "
                f"to <b>prawdziwe akta autora</b>")
        lede += (f"; teczka {' i '.join(fict)} to przykład na <b>fikcyjnych danych</b>." if fict else ".")
        lede += " Własne zbudujesz lokalnie, z własnego eksportu."
        foot = (f"Teczka {' i '.join(real)}: opublikowane są wyłącznie <b>agregaty</b> — liczby, nazwy narzędzi "
                "i modeli, przefiltrowane tytuły spraw; bez treści rozmów, promptów i identyfikatorów. "
                "Wybrane tytuły zostały świadomie utajnione.")
        if fict:
            foot += (f" Teczka {' i '.join(fict)}: wszystkie liczby, kanały i tytuły są <b>fikcyjne</b> "
                     "(DANE TESTOWE) — wygenerowane przez adaptery fixture'ów.")
        foot += f" Zbudowano {today}."
    romans = dict(zip(parts, ("I", "II")))
    folders = [youtube_card(parts[k], modes[k], romans[k]) if k == "youtube" else hermes_card(parts[k], modes[k], romans[k])
               for k in parts]
    synthetic_all = vals == {"synthetic"}
    page = (tpl.replace("{{FOLDERS}}", "\n".join(folders)).replace("{{STAMP}}", stamp)
            .replace("{{KICKER}}", kicker).replace("{{LEDE}}", lede).replace("{{FOOT}}", foot)
            .replace("{{COVERSTATS}}", cover_stats(parts)).replace("{{TOC}}", toc(parts))
            .replace("{{TESTDATA}}", '<p class="testdata mono">DANE TESTOWE · fikcyjne przykłady</p>'
                     if synthetic_all else "")
            .replace("{{BODYCLASS}}", "testdata-on" if synthetic_all else ""))
    (out / "index.html").write_text(page, encoding="utf-8")
    for f in ("style.css", "make-youtube.html", "make-hermes.html"):
        shutil.copyfile(THEME / "catalog" / f, out / f)


REQUIRED = {"youtube": ("all_time", "totals", "per_year"), "hermes": ("totals", "edition")}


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
          hermes_plugins: Path | None = None, hermes_library: Path | None = None) -> dict:
    if published is not None and (youtube or hermes_db):
        raise BuildError("--published łączy się tylko z --out (bez --youtube/--hermes-db).")
    if published is not None and not Path(published).is_dir():
        raise BuildError(f"Nie ma katalogu showcase: {published}")
    demo = youtube is None and hermes_db is None
    for p in (youtube, hermes_db, *(excl or {}).values()):
        if p is not None and not Path(p).is_file():
            raise BuildError(f"Nie ma pliku wejściowego: {p}")
    pub = {k: load_published(Path(published), k) for k in ("youtube", "hermes")} if published else {}
    out = Path(out).resolve()
    prepare_out(out, demo)
    parts, modes = {}, {}
    summary = {"out": str(out), "demo": demo, "mode": "published" if published else ("demo" if demo else "own")}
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
            modes["youtube"] = "synthetic" if yd.get("synthetic") else ("published" if published else "own")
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
            modes["hermes"] = "synthetic" if hd.get("synthetic") else ("published" if published else "own")
            summary["hermes"] = {"sessions": hd["totals"]["sessions"], "edition": hd.get("edition"),
                                 "synthetic": bool(hd.get("synthetic")), "source": modes["hermes"]}
    write_catalog(out, parts, modes)
    if demo:
        (out / BUILD_MARKER).write_text("build demo/showcase — katalog można bezpiecznie odtworzyć\n",
                                        encoding="utf-8")
        (out / ".nojekyll").write_text("", encoding="utf-8")   # GitHub Pages: serwuj pliki 1:1
        excluded = [n for k in ("youtube", "hermes") if published
                    for n in guard.load_exclude(Path(published) / f"{k}_exclude.txt")]
        hits = guard.check_path(out, excluded)
        if hits:
            raise BuildError("Build nie przeszedł strażnika publikacji:\n  " + "\n  ".join(hits[:20]))
    return summary


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Wrapped Factory — statyczny build katalogu i showcase'ów")
    ap.add_argument("--out", required=True, help="katalog wyjściowy (dla własnych danych: poza repo, pusty)")
    ap.add_argument("--youtube", type=Path, help="Takeout .zip albo historia oglądania.json (własne dane)")
    ap.add_argument("--hermes-db", type=Path, help="Hermes state.db (własne dane, tylko odczyt)")
    ap.add_argument("--hermes-skills-dir", type=Path, help="katalog skilli do policzenia (opcjonalnie)")
    ap.add_argument("--hermes-plugins-dir", type=Path, help="katalog wtyczek Hermesa (pochodzenie skilli, opcjonalnie)")
    ap.add_argument("--hermes-library-list", type=Path, metavar="FILE",
                    help="prywatna lista nazw skilli z Twojej biblioteki (opcjonalnie, poza gitem)")
    ap.add_argument("--year", type=int, help="rok edycji YouTube (domyślnie bieżący; demo: 2026)")
    ap.add_argument("--tz", default="Europe/Warsaw")
    ap.add_argument("--published", type=Path, metavar="DIR",
                    help="tryb publikacji: DIR/youtube.json i DIR/hermes.json (kuratorowane data.json) trafiają "
                         "do OUT zamiast fixture'ów; brakujący plik → fikcyjny przykład dla tej teczki")
    ap.add_argument("--youtube-exclude-channels", type=Path, metavar="FILE",
                    help="przekazywane do ekstraktora YouTube jako --exclude-channels")
    ap.add_argument("--youtube-exclude-titles", type=Path, metavar="FILE",
                    help="przekazywane do ekstraktora YouTube jako --exclude-titles")
    ap.add_argument("--hermes-exclude-titles", type=Path, metavar="FILE",
                    help="przekazywane do ekstraktora Hermes jako --exclude-titles")
    a = ap.parse_args(argv)
    excl = {k: v for k, v in (("yt_channels", a.youtube_exclude_channels), ("yt_titles", a.youtube_exclude_titles),
                              ("hermes_titles", a.hermes_exclude_titles)) if v}
    try:
        s = build(Path(a.out), a.youtube, a.hermes_db, a.hermes_skills_dir, a.year, a.tz, a.published, excl,
                  a.hermes_plugins_dir, a.hermes_library_list)
    except BuildError as e:
        print(f"BŁĄD: {e}", file=sys.stderr)
        return 2
    print(json.dumps(s, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
