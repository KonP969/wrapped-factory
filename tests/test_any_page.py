"""Dowolne akta — ogólna strona noir (themes/noir/any) z przełącznikiem teczek treningi/zadania.

Jeden build demo (fikcyjne przykłady z examples/any_file, --synthetic) i jeden w trybie --published:
  * dist/any/ = strona + treningi/{data,mapping}.json + zadania/{data,mapping}.json;
  * mapping.json to oczyszczona kopia mapowania + same nazwy kolumn (zero wierszy);
  * slajdy budowane tylko z sekcji `available` — liczba = any_slides(data.json);
  * ?src=zadania i przełączenie zakładką zmieniają treść; tytuły zadań nie trafiają nigdzie do dist;
  * brak wystających elementów przy 390×844 i 1440×900, ścisłe CSP.
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_youtube_page import dump_dom, overflow_report, serve_dir  # noqa: E402
from wf_paths import ROOT, SCRIPTS, THEME, build_showcase, load, screenshots  # noqa: E402

CHROME = screenshots().find_chrome()
BS = build_showcase()
guard = load("wf_publish_guard", SCRIPTS / "publish_guard.py")
EX = ROOT / "examples" / "any_file"
SHOWCASE = ROOT / "showcase"


def run_build(*args):
    return subprocess.run([sys.executable, "-I", str(SCRIPTS / "build_showcase.py"), *map(str, args)],
                          capture_output=True, text=True)


def task_titles():
    """Bazowe tytuły zadań z fikcyjnego eksportu (bez sufiksu „ (N)”) — nie mogą trafić do dist."""
    d = json.loads((EX / "zadania.json").read_text(encoding="utf-8"))
    names = {r["properties"]["Nazwa"] for r in d["results"]}
    return sorted({re.sub(r" \(\d+\)$", "", n) for n in names} | names)


def text_files(root: Path):
    for p in root.rglob("*"):
        if p.is_file() and p.suffix in (".html", ".css", ".js", ".json", ".txt", ".md", ".svg"):
            yield p


class AnyBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="wf-any-"))
        cls.out = cls.tmp / "dist"
        r = run_build("--out", cls.out)
        assert r.returncode == 0, r.stderr
        cls.summary = json.loads(r.stdout.strip().splitlines()[-1])
        cls.data = {s: json.loads((cls.out / "any" / s / "data.json").read_text(encoding="utf-8"))
                    for s in ("treningi", "zadania")}
        cls.srv, cls.origin = serve_dir(cls.out)

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_layout(self):
        for rel in ("any/index.html", "any/app.js", "any/style.css", "make-any.html",
                    "any/treningi/data.json", "any/treningi/mapping.json",
                    "any/zadania/data.json", "any/zadania/mapping.json"):
            self.assertTrue((self.out / rel).is_file(), rel)
        for s, d in self.data.items():
            self.assertTrue(d["synthetic"], s)
            self.assertEqual(d["kind"], "any_file")
        self.assertEqual(self.data["treningi"]["totals"]["records"], 206)
        self.assertEqual(self.data["zadania"]["totals"]["records"], 220)
        self.assertEqual(self.summary["any"]["treningi"]["slides"], 24)      # bez „0 nowych grup”
        self.assertEqual(self.summary["any"]["zadania"]["slides"], 24)

    def test_slide_plan_follows_available(self):
        self.assertEqual(BS.any_slides(self.data["treningi"]), 24)       # new_groups.count = 0 → bez s-new
        self.assertEqual(BS.any_slides(self.data["zadania"]), 24)        # bez sekcji „amount”
        d = json.loads(json.dumps(self.data["treningi"]))
        d["available"] = [a for a in d["available"] if a not in ("quiz", "rituals", "clock")]
        self.assertEqual(BS.any_slides(d), 24 - 1 - 2 - 2)           # quiz; rytuał ×2; zegar roku + archiwum

    def test_js_slide_plan_mirrors_python(self):
        js = (THEME / "any" / "app.js").read_text(encoding="utf-8")
        body = js[js.index("const SLIDES = ["):js.index("];", js.index("const SLIDES = ["))]
        rx = r'\["(s-[a-z]+)", \[([^\]]*)\], \[([^\]]*)\]\]'
        lst = lambda x: tuple(re.findall(r'"([a-z_]+)"', x))  # noqa: E731
        plan = tuple((sid, lst(a), lst(b)) for sid, a, b in re.findall(rx, body))
        self.assertEqual(plan, BS.ANY_SLIDE_PLAN)

    def test_uninformative_sections_absent(self):
        t, z = (set(self.data[s]["available"]) for s in ("treningi", "zadania"))
        # treningi: 0 nowych grup, 0 odsianych, doba max 1 trening, 0 nocy
        for k in ("new_groups", "filtered", "busiest_day", "all_busiest_day", "night", "all_night"):
            self.assertNotIn(k, t, k)
        for k in ("streak", "all_streak", "yoy", "repeats", "rituals"):
            self.assertIn(k, t, k)
        # zadania: 89 odsianych, doba z 4 zadaniami, 2 nowe grupy; nocy też brak
        for k in ("new_groups", "filtered", "busiest_day", "all_busiest_day", "streak", "all_streak", "yoy"):
            self.assertIn(k, z, k)
        self.assertNotIn("night", z)
        self.assertNotIn("all_night", z)

    def test_combined_slides_survive_while_any_fact_left(self):
        d = json.loads(json.dumps(self.data["zadania"]))
        d["available"] = sorted(set(d["available"]) | {"night", "all_night"})
        base = BS.any_slides(d)
        d["available"] = [a for a in d["available"] if a not in ("streak", "busiest_day")]
        self.assertEqual(BS.any_slides(d), base)                     # s-night trzyma się na nocnej zmianie
        d["available"] = [a for a in d["available"] if a != "night"]
        self.assertEqual(BS.any_slides(d), base - 1)                 # s-night: wszystkie trzy fakty puste
        d["available"] = [a for a in d["available"] if a not in ("all_streak", "all_busiest_day")]
        self.assertEqual(BS.any_slides(d), base - 1)                 # s-allrecords: została noc archiwum
        d["available"] = [a for a in d["available"] if a != "all_night"]
        self.assertEqual(BS.any_slides(d), base - 2)                 # s-allrecords też znika

    def test_mapping_is_sanitized(self):
        t = json.loads((self.out / "any" / "treningi" / "mapping.json").read_text(encoding="utf-8"))
        self.assertEqual(t["file"], {"name": "treningi.csv", "format": "csv", "delimiter": ";"})
        header = (EX / "treningi.csv").read_text(encoding="utf-8").splitlines()[0].split(";")
        self.assertEqual(t["columns"], header)
        self.assertEqual(t["mapping"]["fields"]["when"], ["data", "godzina"])
        self.assertEqual(set(t), {"file", "columns", "mapping"})
        raw = (self.out / "any" / "treningi" / "mapping.json").read_text(encoding="utf-8")
        for cell in ("04.01.2024", "Poranna pętla", "Siłownia", "20:51"):
            self.assertNotIn(cell, raw)
        z = json.loads((self.out / "any" / "zadania" / "mapping.json").read_text(encoding="utf-8"))
        self.assertEqual(z["file"]["format"], "json")
        self.assertIn("properties.Nazwa", z["columns"])
        self.assertIn("created_time", z["columns"])
        self.assertEqual(z["mapping"]["records_path"], "results")
        zraw = (self.out / "any" / "zadania" / "mapping.json").read_text(encoding="utf-8")
        self.assertNotIn("2026-", zraw)
        for path in ("any/treningi/mapping.json", "any/zadania/mapping.json"):
            self.assertEqual(guard.check_json(json.loads((self.out / path).read_text(encoding="utf-8"))), [])

    def test_task_titles_absent_from_dist(self):
        titles = task_titles()
        self.assertGreater(len(titles), 20)
        for p in text_files(self.out):
            text = p.read_text(encoding="utf-8")
            hits = [t for t in titles if t in text]
            self.assertEqual(hits, [], p.relative_to(self.out))

    def test_guard_passes(self):
        self.assertEqual(guard.check_path(self.out), [])

    def test_catalog_has_fourth_folder(self):
        html = (self.out / "index.html").read_text(encoding="utf-8")
        self.assertEqual(html.count('<article class="teczka'), 4)
        self.assertRegex(html, r'<section class="slide heavy case" id="any" data-tint="any"')
        self.assertIn("● Teczka IV · Dowolne akta", html)
        for href in ("any/", "make-any.html", "#any"):
            self.assertIn(f'href="{href}"', html)
        self.assertEqual(html.count("Otwórz akta"), 4)
        self.assertIn("Teczka IV</span> Dowolne akta", html)
        self.assertRegex(html, r"<dt>slajdów</dt><dd[^>]*>98<")          # 25 + 13 + 12 + (24 + 24)
        self.assertIn('any-svg"', html)
        self.assertIn("treningi", html)
        self.assertIn("zadania", html)
        howto = (self.out / "make-any.html").read_text(encoding="utf-8")
        self.assertIn("MAPPING.md", howto)
        self.assertIn("--any-file", howto)

    @unittest.skipUnless(CHROME, "brak lokalnego Chromium")
    def test_page_default_treningi(self):
        for size, w in (("390,844", 390), ("1440,900", 1440)):
            dom = dump_dom(CHROME, f"{self.origin}/any/?static=1&check=1", size)
            self.assertNotIn("load-error", dom)
            overflow_report(self, dom, w)
            self.assertEqual(dom.count('<section class="slide'), 24, size)
            self.assertIn('data-src="treningi" aria-selected="true"', dom)
            # puste fakty znikają: 0 nowych grup, 0 odsianych, doba max 1, 0% nocy
            self.assertNotIn('id="s-new"', dom)
            for gone in ("odsianych filtrem", "nowych grup", "dziennie", "Rekordowa doba", "rekordowa doba",
                         "nocna zmiana · 00–05", "Nocna zmiana (00:00", 'id="nightstrip"', 'id="all-nightstrip"'):
                self.assertNotIn(gone, dom, gone)
            # …a slajdy z resztą faktów zostają (seria 9 dni, porównanie z 2025)
            self.assertIn('id="s-night"', dom)
            self.assertIn('id="s-allrecords"', dom)
            self.assertIn('id="streak"', dom)
            self.assertIn("vs 2025", dom)
            self.assertIn("206 treningów", dom)
            self.assertIn("Rozdział 0 · Jak czytamy plik", dom)
            self.assertIn("Ten sam silnik, inny plik — zmień akta u góry", dom)
            self.assertRegex(dom, r'<section class="slide[^"]*" id="s-map"')
            # slajd mapowania jest drugi
            ids = re.findall(r'<section class="slide[^"]*" id="([^"]+)"', dom)
            self.assertEqual(ids[:2], ["s-cover", "s-map"])
            self.assertIn("s-amount", ids)
            self.assertIn("Poranna pętla", dom)                          # publish_items: true
            self.assertIn("DANE TESTOWE", dom)
            self.assertNotRegex(dom, r'id="testdata"[^>]*hidden')
            self.assertNotRegex(dom, r'href="https?://')

    @unittest.skipUnless(CHROME, "brak lokalnego Chromium")
    def test_page_src_zadania(self):
        titles = task_titles()
        for size, w in (("390,844", 390), ("1440,900", 1440)):
            dom = dump_dom(CHROME, f"{self.origin}/any/?src=zadania&static=1&check=1", size)
            self.assertNotIn("load-error", dom)
            overflow_report(self, dom, w)
            self.assertEqual(dom.count('<section class="slide'), 24, size)
            self.assertIn('data-src="zadania" aria-selected="true"', dom)
            self.assertIn('id="s-new"', dom)
            self.assertIn("odsianych filtrem", dom)
            self.assertIn("Rekordowa doba", dom)
            self.assertIn("rekordowa doba", dom)
            self.assertNotIn("Nocna zmiana (00:00", dom)
            self.assertNotIn("nocna zmiana · 00–05", dom)
            self.assertIn("220 zadań", dom)
            self.assertNotIn("206 treningów", dom)
            self.assertNotIn('id="s-amount"', dom)
            self.assertIn("properties.Nazwa", dom)                       # mapowanie: ścieżka JSON
            self.assertIn("Pozycja nr", dom)
            self.assertEqual([t for t in titles if t in dom], [])

    @unittest.skipUnless(CHROME, "brak lokalnego Chromium")
    def test_switch_tab_rerenders(self):
        dom = dump_dom(CHROME, f"{self.origin}/any/?static=1&switch=zadania", "1440,900")
        self.assertNotIn("load-error", dom)
        self.assertIn('data-src="zadania" aria-selected="true"', dom)
        self.assertIn('data-src="treningi" aria-selected="false"', dom)
        self.assertIn("220 zadań", dom)
        self.assertNotIn("206 treningów", dom)
        self.assertEqual(dom.count('<section class="slide'), 24)
        self.assertEqual(dom.count('id="s-map"'), 1)

    @unittest.skipUnless(CHROME, "brak lokalnego Chromium")
    def test_unknown_src_falls_back(self):
        dom = dump_dom(CHROME, f"{self.origin}/any/?src=..%2Fhermes&static=1", "390,844")
        self.assertNotIn("load-error", dom)
        self.assertIn("206 treningów", dom)

    def test_no_inline_script_or_style(self):
        html = (THEME / "any" / "index.html").read_text(encoding="utf-8")
        self.assertIn('http-equiv="Content-Security-Policy"', html)
        self.assertIn("script-src 'self'", html)
        self.assertNotRegex(html, r"<script(?![^>]*\bsrc=)[^>]*>")
        self.assertNotRegex(html, r"<style")
        self.assertNotRegex(html, r'\sstyle="|\son[a-z]+=')
        self.assertIn('role="tablist"', html)
        self.assertEqual(html.count('role="tab"'), 2)


class OwnAnyPage(unittest.TestCase):
    """Własny plik (bez znacznika fixture'u = tryb „own”) → OUT/any/ ze stroną JEDNEJ teczki."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="wf-ownany-"))
        inp = cls.tmp / "wejscie"
        inp.mkdir()
        shutil.copyfile(EX / "treningi.csv", inp / "moje.csv")
        m = json.loads((EX / "treningi.mapping.json").read_text(encoding="utf-8"))
        del m["privacy"]                                     # domyślna prywatność: grupy i pozycje ukryte
        (inp / "moje.mapping.json").write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
        cls.out = cls.tmp / "strona"
        cls.r = run_build("--any-file", inp / "moje.csv", "--any-mapping", inp / "moje.mapping.json",
                          "--any-slug", "moje-treningi", "--out", cls.out)
        assert cls.r.returncode == 0, cls.r.stderr
        events = inp / "events.jsonl"
        lines = [{"when": f"2026-{1 + i % 11:02d}-{1 + i % 27:02d}T{7 + i % 12:02d}:15:00+01:00",
                  "item": f"poz-{i % 7:08x}", "group": ("alfa", "beta", "gamma")[i % 3], "amount": i % 5,
                  "source": "test"} for i in range(120)]
        events.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
        cls.ev_out = cls.tmp / "zdarzenia"
        cls.rev = run_build("--events", events, "--out", cls.ev_out)
        assert cls.rev.returncode == 0, cls.rev.stderr
        cls.srv, cls.origin = serve_dir(cls.tmp)

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_layout_guard_and_preview_hint(self):
        for rel in ("index.html", "any/index.html", "any/app.js", "any/style.css",
                    "any/moje-treningi/data.json", "any/moje-treningi/mapping.json"):
            self.assertTrue((self.out / rel).is_file(), rel)
        self.assertFalse((self.out / "any" / "treningi").exists())
        self.assertEqual(guard.check_path(self.out), [])
        self.assertIn(f"python3 -m http.server 8000 --directory {self.out}", self.r.stdout)
        d = json.loads((self.out / "any" / "moje-treningi" / "data.json").read_text(encoding="utf-8"))
        self.assertFalse(d["synthetic"])
        self.assertEqual(d["privacy"], {"items": "hidden", "groups": "hidden"})

    @unittest.skipUnless(CHROME, "brak lokalnego Chromium")
    def test_own_page_renders_one_dossier(self):
        for size, w in (("390,844", 390), ("1440,900", 1440)):
            dom = dump_dom(CHROME, f"{self.origin}/strona/any/?static=1&check=1", size)
            self.assertNotIn("load-error", dom)
            overflow_report(self, dom, w)
            self.assertGreater(dom.count('<section class="slide'), 3, size)
            self.assertEqual(re.findall(r'role="tab"[^>]*data-src="([^"]+)"', dom), ["moje-treningi"])
            self.assertNotIn("zadania", dom.lower())
            self.assertNotIn("zmień akta u góry", dom)
            self.assertIn("Sprawa nr 1", dom)
            for hidden in ("Siłownia", "Poranna pętla", "Bieg"):
                self.assertNotIn(hidden, dom)
            self.assertRegex(dom, r'id="testdata"[^>]*hidden')       # własne dane: bez plakietki testowej

    @unittest.skipUnless(CHROME, "brak lokalnego Chromium")
    def test_events_page_renders(self):
        self.assertTrue((self.ev_out / "any" / "zdarzenia" / "data.json").is_file())
        self.assertEqual(guard.check_path(self.ev_out), [])
        dom = dump_dom(CHROME, f"{self.origin}/zdarzenia/any/?static=1&check=1", "1440,900")
        self.assertNotIn("load-error", dom)
        self.assertGreater(dom.count('<section class="slide'), 3)
        self.assertEqual(re.findall(r'role="tab"[^>]*data-src="([^"]+)"', dom), ["zdarzenia"])
        for g in ("alfa", "beta", "gamma"):                   # STANDARD: grupy ukryte domyślnie
            self.assertNotIn(g, dom)

    def test_events_conflicts_with_any_file(self):
        r = run_build("--events", EX / "zadania.json", "--any-file", EX / "zadania.json",
                      "--out", self.tmp / "x")
        self.assertEqual(r.returncode, 2)


class AnyPublished(unittest.TestCase):
    """Tak budują GitHub Pages: --published showcase → teczka IV zawsze fikcyjna (examples/any_file)."""

    def test_published_build_has_any(self):
        with tempfile.TemporaryDirectory(prefix="wf-anypub-") as t:
            out = Path(t) / "p"
            r = run_build("--published", SHOWCASE, "--out", out)
            self.assertEqual(r.returncode, 0, r.stderr)
            for s in ("treningi", "zadania"):
                d = json.loads((out / "any" / s / "data.json").read_text(encoding="utf-8"))
                self.assertTrue(d["synthetic"])
                self.assertTrue((out / "any" / s / "mapping.json").is_file())
            html = (out / "index.html").read_text(encoding="utf-8")
            self.assertEqual(html.count('<article class="teczka'), 4)
            self.assertIn("Dowolne akta", html)
            self.assertEqual(guard.check_path(out), [])
            titles = task_titles()
            for p in text_files(out):
                text = p.read_text(encoding="utf-8")
                self.assertEqual([x for x in titles if x in text], [], p.name)


if __name__ == "__main__":
    unittest.main()
