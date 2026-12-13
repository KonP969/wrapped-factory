"""scripts/build_showcase.py: statyczny build (katalog + 3 showcase'y), bezpieczne katalogi wyjściowe,
strona Hermes i katalog w headless Chromium bez wystających elementów (390×844 i 1440×900)."""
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
from wf_paths import ROOT, SCRIPTS, screenshots  # noqa: E402

CHROME = screenshots().find_chrome()
BUILD = SCRIPTS / "build_showcase.py"


def run_build(*args):
    return subprocess.run([sys.executable, "-I", str(BUILD), *map(str, args)], capture_output=True, text=True)


class DemoBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="wf-build-"))
        cls.out = cls.tmp / "dist"
        r = run_build("--out", cls.out)
        assert r.returncode == 0, r.stderr
        cls.summary = json.loads(r.stdout.strip().splitlines()[-1])
        cls.srv, cls.origin = serve_dir(cls.out)

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_layout(self):
        for rel in ("index.html", "style.css", "make-youtube.html", "make-hermes.html", "make-github.html", ".nojekyll",
                    "youtube/index.html", "youtube/app.js", "youtube/style.css", "youtube/data.json",
                    "hermes/index.html", "hermes/app.js", "hermes/style.css", "hermes/data.json",
                    "github/index.html", "github/app.js", "github/style.css", "github/data.json",
                    "make-any.html", "any/index.html", "any/app.js", "any/style.css",
                    "any/treningi/data.json", "any/zadania/mapping.json"):
            self.assertTrue((self.out / rel).is_file(), rel)

    def test_headline_numbers(self):
        y, h = self.summary["youtube"], self.summary["hermes"]
        self.assertTrue(y["synthetic"] and h["synthetic"])
        self.assertGreater(y["all_time"], 10 * y["year"] / 2)
        self.assertTrue(0.05 <= y["yoy_same_period"] <= 0.20)
        self.assertGreater(h["sessions"], 500)
        g = self.summary["github"]
        self.assertTrue(g["synthetic"])
        self.assertEqual((g["user"], g["repos"], g["year"]), ("detektyw-kodu", 9, 2026))
        self.assertGreater(g["commits"], g["year_commits"])
        self.assertGreater(g["year_commits"], 0)

    def test_static_relative_and_no_external_requests(self):
        for p in self.out.rglob("*"):
            if p.suffix not in (".html", ".css", ".js"):
                continue
            text = p.read_text(encoding="utf-8")
            for attr in re.findall(r'(?:href|src)="([^"]*)"', text):
                self.assertFalse(re.match(r"^(https?:)?//|^/", attr), f"{p.name}: {attr}")
            self.assertNotRegex(text, r"<script(?![^>]*\bsrc=)[^>]*>", p.name)
            self.assertNotRegex(text, r"\son[a-z]+=", p.name)
            self.assertNotRegex(text, r'\sstyle="', p.name)
            if p.suffix == ".html":
                self.assertIn('http-equiv="Content-Security-Policy"', text, p.name)
            if p.suffix in (".css", ".js"):
                bare = re.sub(r'url\("data:[^"]*"\)', "", text)       # tekstura ziarna to data: URL
                self.assertNotRegex(bare, r"url\(|@import|https?://(?!www\.w3\.org/2000/svg)", p.name)

    def test_catalog_cards(self):
        html = (self.out / "index.html").read_text(encoding="utf-8")
        self.assertEqual(html.count('<article class="teczka'), 4)
        for href in ("youtube/", "hermes/", "github/", "make-youtube.html", "make-hermes.html", "make-github.html",
                     "#yt", "#hermes", "#gh"):
            self.assertIn(f'href="{href}"', html)
        self.assertEqual(html.count("Otwórz akta"), 4)
        self.assertEqual(html.count("Zrób własne"), 4)
        self.assertIn("DANE TESTOWE", html)
        self.assertIn("fikcyjn", html)
        self.assertEqual(html.count('class="ribbon'), 4)
        self.assertEqual(html.count("<svg"), 4)                  # dowody: lata + zegar + commity + dwa pliki rok po roku
        self.assertNotIn("{{", html)
        self.assertNotIn("Ściśle jawne", html)
        self.assertIn("13 slajdów · jeden sezon", html)            # Hermes z pochodzeniem skilli
        self.assertIn("12 slajdów · całe jawne archiwum + rok 2026", html)
        self.assertRegex(html, r"<dt>slajdów</dt><dd[^>]*>99<")      # 25 + 13 + 12 + (25 + 24)
        self.assertRegex(html, r"<dt>commitów jawnych</dt><dd[^>]*>[\d\u00a0]+<")
        self.assertIn("Teczka III</span> GitHub Wrapped <b>2023–2026</b>", html)
        # odcienie: teczki YouTube i GitHub niosą swój tint, Hermes bez zmian
        self.assertRegex(html, r'<section class="slide heavy case" id="yt" data-tint="youtube"')
        self.assertRegex(html, r'<section class="slide heavy case" id="gh" data-tint="github"')
        self.assertRegex(html, r'<section class="slide heavy case" id="hermes" aria-label')

    @unittest.skipUnless(CHROME, "brak lokalnego Chromium")
    def test_catalog_and_howto_render(self):
        for page in ("index.html", "make-youtube.html", "make-hermes.html", "make-github.html", "make-any.html"):
            for size, w in (("390,844", 390), ("1440,900", 1440)):
                dom = dump_dom(CHROME, f"{self.origin}/{page}", size)
                self.assertIn("</html>", dom.lower(), page)
                self.assertNotIn("load-error", dom)

    def test_synthetic_data_has_no_real_links(self):
        for k in ("youtube", "hermes", "github"):
            text = (self.out / k / "data.json").read_text(encoding="utf-8")
            self.assertTrue(json.loads(text)["synthetic"])
            self.assertNotIn("youtube.com", text)
            self.assertNotRegex(text, r"https?://")

    def test_demo_rebuild_replaces_marked_dir(self):
        r = run_build("--out", self.out)
        self.assertEqual(r.returncode, 0, r.stderr)

    @unittest.skipUnless(CHROME, "brak lokalnego Chromium")
    def test_hermes_page_renders_without_overflow(self):
        for size, w in (("390,844", 390), ("1440,900", 1440)):
            dom = dump_dom(CHROME, f"{self.origin}/hermes/?static=1&check=1", size)
            self.assertNotIn("load-error", dom)
            overflow_report(self, dom, w)
            self.assertEqual(dom.count('class="slide'), 13)
            self.assertIn('id="s-origin"', dom)
            self.assertIn("pod nakazem", dom)
            self.assertRegex(dom, r'id="origin-tags"><li class="(hub|external|plugin)"')
            # różne instalacje (różne daty / wtyczki) nie są sklejane w jeden tag „×N”
            self.assertNotRegex(dom, r'<b>(obcy|hub|wtyczka)[^<]*×')
            self.assertRegex(dom, r'id="origin-bar"[^>]*><span class="library"')
            self.assertIn("DANE TESTOWE", dom)
            self.assertNotRegex(dom, r'id="testdata"[^>]*hidden')
            self.assertRegex(dom, r'id="tools"><li')
            self.assertIn("Sezon 1 · sierpień–listopad 2026", dom)

    @unittest.skipUnless(CHROME, "brak lokalnego Chromium")
    def test_github_page_from_dist(self):
        for size, w in (("390,844", 390), ("1440,900", 1440)):
            dom = dump_dom(CHROME, f"{self.origin}/github/?static=1&check=1", size)
            self.assertNotIn("load-error", dom)
            overflow_report(self, dom, w)
            self.assertEqual(dom.count('class="slide'), 12)
            self.assertNotRegex(dom, r'id="testdata"[^>]*hidden')
            self.assertNotRegex(dom, r'href="https?://')

    @unittest.skipUnless(CHROME, "brak lokalnego Chromium")
    def test_youtube_page_from_dist(self):
        dom = dump_dom(CHROME, f"{self.origin}/youtube/?static=1&check=1", "1440,900")
        self.assertNotIn("load-error", dom)
        overflow_report(self, dom, 1440)
        self.assertNotIn('<a class="ch"', dom)


class OutputSafety(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wf-safety-"))
        self.zip = self.tmp / "takeout.zip"
        self.zip.write_bytes(b"PK\x05\x06" + b"\0" * 18)   # pusty, ale istniejący plik

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_own_data_refuses_output_inside_repo(self):
        target = ROOT / "private-test-output"
        r = run_build("--youtube", self.zip, "--out", target)
        self.assertEqual(r.returncode, 2)
        self.assertIn("repozytorium", r.stderr)
        self.assertFalse(target.exists())

    def test_never_overwrites_non_empty_dir(self):
        out = self.tmp / "out"
        out.mkdir()
        (out / "keep.txt").write_text("moje")
        for args in (["--youtube", self.zip], []):
            r = run_build(*args, "--out", out)
            self.assertEqual(r.returncode, 2, args)
            self.assertIn("nie jest pusty", r.stderr)
        self.assertEqual([p.name for p in out.iterdir()], ["keep.txt"])

    def test_missing_input(self):
        r = run_build("--hermes-db", self.tmp / "brak.db", "--out", self.tmp / "o")
        self.assertEqual(r.returncode, 2)
        self.assertFalse((self.tmp / "o").exists())

    def test_own_youtube_build_from_real_like_export(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from wf_paths import yt_fixture
        z = yt_fixture().write(self.tmp / "real.zip", "en", n=400, marker=False)   # bez znacznika = „prawdziwy”
        out = self.tmp / "private"
        r = run_build("--youtube", z, "--year", "2026", "--out", out)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((out / "youtube" / "data.json").is_file())
        self.assertFalse((out / "hermes").exists())
        self.assertFalse((out / "github").exists())
        html = (out / "index.html").read_text(encoding="utf-8")
        self.assertEqual(html.count('<article class="teczka'), 1)
        self.assertIn("Ściśle prywatne", html)
        self.assertNotIn("DANE TESTOWE", html)
        self.assertIn("youtube.com/channel/UC", (out / "youtube" / "data.json").read_text(encoding="utf-8"))


    def test_own_github_build_from_dump(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from wf_paths import gh_fixture
        dump = gh_fixture().write(self.tmp / "dump")
        m = json.loads((dump / "manifest.json").read_text(encoding="utf-8"))
        (dump / "manifest.json").write_text(json.dumps(dict(m, synthetic=False)), encoding="utf-8")  # „prawdziwy”
        excl = self.tmp / "ex.txt"
        excl.write_text("kartoteka\n", encoding="utf-8")
        out = self.tmp / "gh-private"
        r = run_build("--github-input", dump, "--github-exclude-repos", excl, "--year", "2026", "--out", out)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(sorted(p.name for p in out.iterdir() if p.is_dir()), ["github"])
        text = (out / "github" / "data.json").read_text(encoding="utf-8")
        self.assertIn("https://github.com/detektyw-kodu/", text)
        self.assertNotIn("kartoteka", text)
        html = (out / "index.html").read_text(encoding="utf-8")
        self.assertEqual(html.count('<article class="teczka'), 1)
        self.assertIn("Ściśle prywatne", html)
        r = run_build("--github-input", dump, "--out", ROOT / "private-gh-test")
        self.assertEqual(r.returncode, 2)
        self.assertFalse((ROOT / "private-gh-test").exists())
        r = run_build("--github-input", dump, "--github-user", "x", "--out", self.tmp / "both")
        self.assertEqual(r.returncode, 2)


def published_github(dir_: Path) -> dict:
    """Symulacja kuratorowanego showcase/github.json: fixture GitHub oznaczony jako prawdziwy (z linkami)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from wf_paths import gh_extract, gh_fixture
    ex = gh_extract()
    dump = gh_fixture().write(dir_ / "ghfx")
    data = ex.aggregate(dict(ex.load_dump(dump), synthetic=False), year=2026)
    (dir_ / "showcase").mkdir(parents=True, exist_ok=True)
    (dir_ / "showcase" / "github.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def published_hermes(dir_: Path) -> dict:
    """Symulacja kuratorowanego showcase/hermes.json: fixture Hermes oznaczony jako prawdziwy."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from wf_paths import HERMES
    db, js = dir_ / "fx" / "state.db", dir_ / "fx" / "h.json"
    for args in (["make_fixture.py", "--out", db, "--skills-out", dir_ / "fx" / "skills"],
                 ["extract.py", "--db", db, "--out", js]):
        r = subprocess.run([sys.executable, "-I", str(HERMES / args[0]), *map(str, args[1:])],
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
    data = json.loads(js.read_text(encoding="utf-8"))
    data["synthetic"] = False
    data["edition"] = "Sezon 1 · próbny"
    (dir_ / "showcase").mkdir(parents=True, exist_ok=True)
    (dir_ / "showcase" / "hermes.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


class PublishedBuild(unittest.TestCase):
    """--published DIR: Hermes z kuratorowanego JSON-a (prawdziwy), YouTube z fixture'a (fikcyjny)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="wf-pub-"))
        cls.data = published_hermes(cls.tmp)
        cls.gh = published_github(cls.tmp)
        cls.show = cls.tmp / "showcase"
        cls.out = cls.tmp / "dist"
        r = run_build("--published", cls.show, "--out", cls.out)
        assert r.returncode == 0, r.stderr
        cls.summary = json.loads(r.stdout.strip().splitlines()[-1])
        cls.html = (cls.out / "index.html").read_text(encoding="utf-8")
        cls.srv, cls.origin = serve_dir(cls.out)

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def section(self, anchor):
        m = re.search(rf'<section class="slide heavy case" id="{anchor}".*?</section>', self.html, re.S)
        self.assertIsNotNone(m, anchor)
        return m.group(0)

    def test_summary_sources(self):
        self.assertEqual(self.summary["mode"], "published")
        self.assertEqual(self.summary["hermes"]["source"], "published")
        self.assertEqual(self.summary["youtube"]["source"], "synthetic")
        self.assertEqual(self.summary["github"]["source"], "published")

    def test_hermes_json_copied_verbatim(self):
        self.assertEqual((self.out / "hermes" / "data.json").read_bytes(), (self.show / "hermes.json").read_bytes())
        self.assertTrue(json.loads((self.out / "youtube" / "data.json").read_text(encoding="utf-8"))["synthetic"])

    def test_labels_per_folder(self):
        yt, h = self.section("yt"), self.section("hermes")
        self.assertIn("Dane testowe", yt)
        self.assertIn('class="ribbon', yt)
        self.assertNotIn("Dane testowe", h)
        self.assertNotIn("ribbon", h)
        self.assertNotIn("fikcyjn", h.lower())
        self.assertIn("Ściśle jawne", h)
        self.assertIn("Sezon 1 · próbny", h)
        self.assertIn("12 slajdów · jeden sezon", h)
        self.assertNotIn('class="testdata', self.html)          # globalny pasek tylko gdy wszystko fikcyjne
        self.assertIn("prawdziwe akta autora", self.html)
        self.assertIn("fikcyjnych danych", self.html)            # lede mówi, że YouTube jest przykładem
        gh = self.section("gh")
        self.assertIn("Ściśle jawne", gh)
        self.assertNotIn("ribbon", gh)
        self.assertIn("Teczka GitHub: wyłącznie <b>publiczne repozytoria</b>", self.html)
        self.assertEqual((self.out / "github" / "data.json").read_bytes(), (self.show / "github.json").read_bytes())

    @unittest.skipUnless(CHROME, "brak lokalnego Chromium")
    def test_github_published_page_links_repos(self):
        dom = dump_dom(CHROME, f"{self.origin}/github/?static=1&check=1", "390,844")
        self.assertNotIn("load-error", dom)
        overflow_report(self, dom, 390)
        self.assertRegex(dom, r'id="testdata"[^>]*hidden')
        links = re.findall(r'href="(https?://[^"]+)"', dom)
        self.assertTrue(links)
        for u in links:
            self.assertRegex(u, r"^https://github\.com/detektyw-kodu/[a-z-]+$")

    def test_guard_rejects_foreign_github_url(self):
        bad = self.tmp / "badgh"
        bad.mkdir(exist_ok=True)
        leak = json.loads(json.dumps(self.gh))
        leak["all_time"]["top_repos"][0]["url"] = "https://github.com/ktos-inny/repo"
        (bad / "github.json").write_text(json.dumps(leak), encoding="utf-8")
        r = run_build("--published", bad, "--out", self.tmp / "never3")
        self.assertEqual(r.returncode, 2)
        self.assertIn("niedozwolony url", r.stderr)

    @unittest.skipUnless(CHROME, "brak lokalnego Chromium")
    def test_hermes_page_not_marked_as_test_data(self):
        dom = dump_dom(CHROME, f"{self.origin}/hermes/?static=1&check=1", "390,844")
        self.assertNotIn("load-error", dom)
        overflow_report(self, dom, 390)
        self.assertRegex(dom, r'id="testdata"[^>]*hidden')
        # showcase bez skills_origin → slajd pochodzenia znika, zostaje 12 slajdów
        self.assertNotIn('id="s-origin"', dom)
        self.assertEqual(dom.count('class="slide'), 12)
        dom = dump_dom(CHROME, f"{self.origin}/youtube/?static=1", "390,844")
        self.assertNotRegex(dom, r'id="testdata"[^>]*hidden')

    def test_missing_file_falls_back_to_fixture(self):
        empty = self.tmp / "pusty"
        empty.mkdir(exist_ok=True)
        out = self.tmp / "d2"
        r = run_build("--published", empty, "--out", out)
        self.assertEqual(r.returncode, 0, r.stderr)
        s = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual((s["youtube"]["source"], s["hermes"]["source"]), ("synthetic", "synthetic"))
        self.assertIn('class="testdata', (out / "index.html").read_text(encoding="utf-8"))

    def test_guard_rejects_leaky_json(self):
        for leak in ({"case_titles": [{"title": "napisz na jan@example.com"}]},
                     {"tokens": {"note": "chat 1234567890"}},
                     {"url": "https://example.org/x"}):
            bad = self.tmp / "bad"
            shutil.rmtree(bad, ignore_errors=True)
            bad.mkdir()
            (bad / "hermes.json").write_text(json.dumps(dict(self.data, **leak)), encoding="utf-8")
            r = run_build("--published", bad, "--out", self.tmp / "never")
            self.assertEqual(r.returncode, 2, leak)
            self.assertIn("strażnika", r.stderr)
            self.assertFalse((self.tmp / "never").exists())

    def test_exclude_list_enforced(self):
        bad = self.tmp / "excl"
        bad.mkdir(exist_ok=True)
        (bad / "hermes.json").write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
        tool = self.data["top_tools"][0]["name"]
        (bad / "hermes_exclude.txt").write_text(f"# prywatne\n{tool}\n", encoding="utf-8")
        r = run_build("--published", bad, "--out", self.tmp / "never2")
        self.assertEqual(r.returncode, 2)
        self.assertIn("wykluczona nazwa", r.stderr)

    def test_published_not_combined_with_own_inputs(self):
        z = self.tmp / "t.zip"
        z.write_bytes(b"PK\x05\x06" + b"\0" * 18)
        r = run_build("--published", self.show, "--youtube", z, "--out", self.tmp / "x")
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
