"""scripts/build_showcase.py: statyczny build (katalog + 2 showcase'y), bezpieczne katalogi wyjściowe,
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
        for rel in ("index.html", "style.css", "make-youtube.html", "make-hermes.html", ".nojekyll",
                    "youtube/index.html", "youtube/app.js", "youtube/style.css", "youtube/data.json",
                    "hermes/index.html", "hermes/app.js", "hermes/style.css", "hermes/data.json"):
            self.assertTrue((self.out / rel).is_file(), rel)

    def test_headline_numbers(self):
        y, h = self.summary["youtube"], self.summary["hermes"]
        self.assertTrue(y["synthetic"] and h["synthetic"])
        self.assertGreater(y["all_time"], 10 * y["year"] / 2)
        self.assertTrue(0.05 <= y["yoy_same_period"] <= 0.20)
        self.assertGreater(h["sessions"], 500)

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
        self.assertEqual(html.count('class="card"'), 2)
        for href in ("youtube/", "hermes/", "make-youtube.html", "make-hermes.html"):
            self.assertIn(f'href="{href}"', html)
        self.assertEqual(html.count("Zobacz przykład"), 2)
        self.assertEqual(html.count("Zrób własny"), 2)
        self.assertIn("DANE TESTOWE", html)
        self.assertNotIn("{{", html)

    def test_synthetic_data_has_no_real_links(self):
        for k in ("youtube", "hermes"):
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
            self.assertEqual(dom.count('class="slide'), 12)
            self.assertIn("DANE TESTOWE", dom)
            self.assertNotRegex(dom, r'id="testdata"[^>]*hidden')
            self.assertRegex(dom, r'id="tools"><li')
            self.assertIn("Sezon 1 · sierpień–listopad 2026", dom)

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
        html = (out / "index.html").read_text(encoding="utf-8")
        self.assertEqual(html.count('class="card"'), 1)
        self.assertNotIn("DANE TESTOWE", html)
        self.assertIn("youtube.com/channel/UC", (out / "youtube" / "data.json").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
