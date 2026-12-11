"""Strona YouTube Wrapped w prawdziwym headless Chromium, na loopbacku, pod ścisłym CSP (bez 'unsafe-inline').

Skopiowane z youtube-wrapped i dopasowane do wrapped-factory (themes/noir/youtube):
  * dane się renderują, 25 slajdów, brak elementów wystających poza slajd przy 390×844 i 1440×900;
  * DANE TESTOWE przy fixturze, a nazwy (wymyślonych) kanałów NIE są linkami do youtube.com;
  * te same dane bez znacznika fixture'a (jak prawdziwy eksport) → nazwy kanałów są linkami do /channel/UC….
Pomijany, gdy brak lokalnego Chromium.
"""
import functools
import http.server
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wf_paths import THEME, screenshots, yt_extract, yt_fixture  # noqa: E402

extract = yt_extract()
make_fixture = yt_fixture()
CHROME = screenshots().find_chrome()
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class CSPHandler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *a):
        pass


def dump_dom(chrome, url, size="390,844"):
    prof = tempfile.mkdtemp(prefix="wf-chrome-")
    try:
        mode = [] if "headless-shell" in chrome else ["--headless=new"]
        res = subprocess.run([chrome, *mode, "--no-sandbox", "--disable-gpu", f"--user-data-dir={prof}",
                              f"--window-size={size}", "--virtual-time-budget=4000", "--dump-dom", url],
                             capture_output=True, text=True, timeout=90)
        return res.stdout
    finally:
        shutil.rmtree(prof, ignore_errors=True)


def overflow_report(test, dom, width):
    m = re.search(r'data-overflow="([^"]+)"', dom)
    test.assertTrue(m, "brak raportu ?check=1 (JS nie wystartował — CSP?)")
    rep = json.loads(m.group(1).replace("&quot;", '"'))
    test.assertEqual(rep["vw"], width)
    test.assertLessEqual(rep["docScrollW"], width)
    test.assertLessEqual(rep["deckScrollW"], width)
    test.assertEqual(rep["bad"], [])


def serve_dir(directory):
    handler = functools.partial(CSPHandler, directory=str(directory))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


@unittest.skipUnless(CHROME, "brak lokalnego Chromium")
class PageSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="wf-ytpage-"))
        cls.srvs = []
        cls.origin = cls.serve("synthetic", marker=True)
        cls.origin_real = cls.serve("real", marker=False)

    @classmethod
    def serve(cls, name, marker):
        web = cls.tmp / name
        shutil.copytree(THEME / "youtube", web)
        z = make_fixture.write(cls.tmp / f"{name}.zip", "pl", n=3000, seed=7, history=True, ritual=True, marker=marker)
        assert extract.main(["--input", str(z), "--out", str(web / "data.json"), "--year", "2026"]) == 0
        srv, origin = serve_dir(web)
        cls.srvs.append(srv)
        return origin

    @classmethod
    def tearDownClass(cls):
        for srv in cls.srvs:
            srv.shutdown()
            srv.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_renders_under_strict_csp_without_overflow(self):
        dom = dump_dom(CHROME, f"{self.origin}/?static=1&check=1")
        self.assertNotIn("load-error", dom)
        self.assertRegex(dom, r'<span data-k="edition">Edycja 2026 · [^<]+</span>')
        overflow_report(self, dom, 390)
        # część I: 9 slajdów (w tym rytuał), przerywnik + 14 slajdów roku + rytuał roku
        self.assertEqual(dom.count('class="slide'), 25)
        self.assertEqual(len(re.findall(r'class="slide[^"]*\bpart1\b', dom)), 9)
        self.assertEqual(len(re.findall(r'class="slide[^"]*\bpart2\b', dom)), 16)
        self.assertEqual(dom.count('data-k="part1">Część I · Całe akta 2016–2026<'), 9)
        self.assertEqual(dom.count('data-k="part2">Część II · Rok 2026<'), 15)
        for sel in ("all-clock", "all-weekdays", "all-nightstrip", "all-cases", "all-suspect"):
            self.assertRegex(dom, rf'id="{sel}"[^>]*>\s*\S', sel)   # wypełnione (SVG/lista/tekst)
        # rytuał: slajd w obu częściach + pieczątka w rankingach
        self.assertEqual(len(re.findall(r'<section[^>]*data-ritual=', dom)), 2)
        self.assertIn("Poranny trening 7 minut", dom)
        self.assertIn('rit-head">Rytuał poranny<', dom)
        self.assertGreaterEqual(dom.count('class="rit-stamp"'), 2)
        # DANE TESTOWE: wymyślone kanały bez linków do prawdziwego youtube.com
        self.assertNotIn('<a class="ch"', dom)
        self.assertNotRegex(dom, r'href="https?://')
        self.assertIn("Trąbka Bez Świadków", dom)
        self.assertRegex(dom, r'<h1 class="film[^"]*"><span class="small">Rok</span><span data-k="year">2026</span>')
        self.assertRegex(dom, r'id="all-channels"><li')
        self.assertRegex(dom, r'id="new-channels"><li')
        self.assertEqual(len(re.findall(r'<li[^>]*><span class="m"[^>]*>[a-ząćęłńóśźż]{3}\*?</span>', dom)), 12)
        self.assertRegex(dom, r'id="loyal"><li')
        self.assertIn("DANE TESTOWE", dom)
        self.assertNotRegex(dom, r'id="testdata"[^>]*hidden')

    def test_desktop_1440_without_overflow(self):
        dom = dump_dom(CHROME, f"{self.origin}/?static=1&check=1", "1440,900")
        self.assertNotIn("load-error", dom)
        overflow_report(self, dom, 1440)

    def test_real_data_keeps_channel_links(self):
        dom = dump_dom(CHROME, f"{self.origin_real}/?static=1")
        self.assertNotIn("load-error", dom)
        links = re.findall(r'<a class="ch" href="([^"]+)" target="_blank" rel="noopener noreferrer">', dom)
        self.assertGreater(len(links), 30)
        for u in links:
            self.assertRegex(u, r"^https://www\.youtube\.com/channel/UC[A-Za-z0-9_-]{22}$")
        self.assertNotRegex(dom, r'href="https://[^"]*(watch|youtu\.be|/post/)')
        self.assertRegex(dom, r'id="testdata"[^>]*hidden')

    def test_quiz_reveal(self):
        dom = dump_dom(CHROME, f"{self.origin}/?static=1&reveal=1")
        self.assertIn('class="right"', dom)
        self.assertRegex(dom, r'id="quiz-out"[^>]*>(Trafione|Pudło)\.')

    def test_no_inline_script_or_style_in_html(self):
        html = (THEME / "youtube" / "index.html").read_text(encoding="utf-8")
        self.assertNotRegex(html, r"<script(?![^>]*\bsrc=)[^>]*>")
        self.assertNotRegex(html, r"\sstyle=")
        self.assertNotRegex(html, r"\son[a-z]+=")
        self.assertNotRegex(html, r"https?://")  # zero CDN / zewnętrznych zasobów
        self.assertIn('<meta name="referrer" content="no-referrer">', html)
        self.assertIn('http-equiv="Content-Security-Policy"', html)


if __name__ == "__main__":
    unittest.main()
