"""GitHub Wrapped: ekstraktor (tylko publiczne repo, bez treści commitów), sieć przez atrapę urlopen,
strażnik publikacji dla adresów github.com i strona w headless Chromium (12 slajdów, bez wystających
elementów przy 390×844 i 1440×900, ścisłe CSP). Testy nigdy nie łączą się z siecią."""
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
import urllib.error
from email.message import Message
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_youtube_page import dump_dom, overflow_report, serve_dir  # noqa: E402
from wf_paths import SCRIPTS, THEME, gh_extract, gh_fixture, load, screenshots  # noqa: E402

extract = gh_extract()
fixture = gh_fixture()
guard = load("wf_publish_guard", SCRIPTS / "publish_guard.py")
CHROME = screenshots().find_chrome()
REPO_URL = re.compile(r"^https://github\.com/detektyw-kodu/[A-Za-z0-9._-]+$")
PUBLIC = [r[0] for r in fixture.REPOS]


def walk(obj, key=None):
    """(klucz, wartość) dla każdego liścia."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from walk(v, k)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk(v, key)
    else:
        yield key, obj


class Extractor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="wf-gh-"))
        cls.dump = fixture.write(cls.tmp / "dump")
        cls.data = extract.aggregate(extract.load_dump(cls.dump), year=2026)
        cls.real = extract.aggregate(dict(extract.load_dump(cls.dump), synthetic=False), year=2026)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_private_and_fork_repos_ignored(self):
        blob = json.dumps(self.real, ensure_ascii=False)
        for name in (fixture.FORK[0], fixture.PRIVATE[0]):
            self.assertNotIn(name, blob)
        self.assertNotIn("Go", [lang["name"] for lang in self.real["all_time"]["languages"]])
        # suma commitów = wyłącznie publiczne, nie-forkowe repo ze zrzutu
        n = sum(len(json.loads((self.dump / "commits" / f"{r}.json").read_text())) for r in PUBLIC)
        self.assertEqual(self.real["all_time"]["totals"]["commits"], n)
        self.assertEqual(self.real["all_time"]["totals"]["repos"], len(PUBLIC))
        self.assertEqual(self.real["source"]["skipped_forks"], 1)

    def test_aggregates_on_fixture(self):
        d, a = self.data, self.data["all_time"]
        self.assertTrue(d["synthetic"])
        self.assertEqual((a["first_year"], a["last_year"]), (2023, 2026))
        self.assertEqual([y["year"] for y in a["per_year"]], [2023, 2024, 2025, 2026])
        self.assertEqual(sum(y["count"] for y in a["per_year"]), a["totals"]["commits"])
        self.assertGreater(a["totals"]["commits"], 800)
        self.assertEqual(a["first_repo"]["name"], "kartoteka")
        self.assertEqual(a["totals"]["archived"], 2)
        self.assertAlmostEqual(sum(lang["share"] for lang in a["languages"]), 1.0, delta=0.01)
        self.assertEqual({lang["name"] for lang in a["languages"][:3]}, {"Python", "TypeScript", "Jupyter Notebook"})
        self.assertEqual(len(d["hours"]), 24)
        self.assertEqual(sum(d["hours"]), d["totals"]["commits"])
        self.assertEqual(sum(w["count"] for w in d["weekdays"]), d["totals"]["commits"])
        self.assertEqual(len(d["per_month"]), 12)
        self.assertEqual(sum(m["count"] for m in d["per_month"]), d["totals"]["commits"])
        self.assertTrue(d["per_month"][11]["count"] < d["per_month"][5]["count"])     # grudzień niepełny
        self.assertEqual([r["name"] for r in d["new_repos"]], ["neon-i-mgla", "alibi-o-polnocy", "akta-zamkniete"])
        self.assertEqual(d["range"]["last"], "2026-12-10")
        self.assertGreaterEqual(d["longest_streak"]["days"], 2)
        self.assertTrue(d["busiest_day"]["date"].startswith("2026-"))
        self.assertGreaterEqual(d["busiest_day"]["count"], 3)
        q = d["quiz"]
        self.assertEqual(q["answer"], d["top_repos"][0]["name"])
        self.assertIn(q["answer"], q["options"])
        self.assertEqual(len(set(q["options"])), 3)
        self.assertEqual(d["archetype"]["key"], "weekend")
        self.assertIn("próg 40%", d["archetype"]["rule"])

    def test_deterministic(self):
        again = extract.aggregate(extract.load_dump(self.dump), year=2026)
        for k in ("all_time", "per_month", "archetype", "quiz", "hours"):
            self.assertEqual(again[k], self.data[k], k)

    def test_url_policy(self):
        urls = [v for k, v in walk(self.real) if k == "url"]
        self.assertGreater(len(urls), 10)
        for u in urls:
            self.assertRegex(u, REPO_URL)
        self.assertEqual([v for k, v in walk(self.data) if k == "url"], [])      # syntetyczne: zero linków
        for k, v in walk(self.real):
            if k != "url" and isinstance(v, str):
                self.assertNotRegex(v, r"https?:|github\.com", k)
        self.assertEqual(guard.check_json(self.real), [])
        self.assertEqual(guard.check_json(self.data), [])

    def test_no_commit_messages_even_from_raw_api_shape(self):
        d2 = self.tmp / "raw"
        shutil.copytree(self.dump, d2)
        raw = [{"sha": "a" * 40, "commit": {"message": "TAJNA-WIADOMOSC hasło=xyz",
                                            "author": {"name": "Jan", "email": "jan@example.com",
                                                       "date": "2026-05-05T21:00:00Z"}}}] * 5
        (d2 / "commits" / "kartoteka.json").write_text(json.dumps(raw), encoding="utf-8")
        out = extract.aggregate(dict(extract.load_dump(d2), synthetic=False), year=2026)
        blob = json.dumps(out, ensure_ascii=False)
        for needle in ("TAJNA", "example.com", "Jan", "a" * 40, '"message"', '"email"', '"sha"'):
            self.assertNotIn(needle, blob)
        self.assertIn({"name": "kartoteka", "commits": 5}, [{"name": r["name"], "commits": r["commits"]}
                                                           for r in out["top_repos"]])   # daty z API policzone

    def test_exclude_repos(self):
        top = self.real["all_time"]["top_repos"][0]["name"]
        out = extract.aggregate(dict(extract.load_dump(self.dump), synthetic=False), year=2026, excluded=[top.upper()])
        self.assertNotIn(top, json.dumps(out, ensure_ascii=False))
        self.assertEqual(out["all_time"]["totals"]["repos"], len(PUBLIC) - 1)

    def test_cli_offline_and_year_fallback(self):
        out = self.tmp / "o.json"
        excl = self.tmp / "ex.txt"
        excl.write_text("# prywatne\nkartoteka\n", encoding="utf-8")
        self.assertEqual(extract.main(["--input", str(self.dump), "--out", str(out), "--year", "2031",
                                       "--exclude-repos", str(excl)]), 0)
        d = json.loads(out.read_text(encoding="utf-8"))
        self.assertTrue(d["year_fallback"])
        self.assertEqual(d["year"], 2026)
        self.assertNotIn("kartoteka", out.read_text(encoding="utf-8"))
        self.assertEqual(extract.main(["--input", str(self.tmp / "brak"), "--out", str(out)]), 2)

    def test_only_private_or_forks_fails_clearly(self):
        d2 = self.tmp / "empty"
        fixture.write(d2)
        repos = json.loads((d2 / "repos.json").read_text())
        (d2 / "repos.json").write_text(json.dumps([r for r in repos if r["private"] or r["fork"]]))
        with self.assertRaisesRegex(extract.InputError, "nie ma publicznych"):
            extract.aggregate(extract.load_dump(d2))


class FakeResp:
    def __init__(self, body, link=""):
        self._b = json.dumps(body).encode()
        self.headers = {"Link": link}

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Network(unittest.TestCase):
    """fetch_dump przez atrapę urlopen: tylko dozwolone endpointy, filtr publiczne/nie-fork, bez treści."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wf-ghnet-"))
        self.seen = []

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def opener(self, req, timeout=None):
        url = req.full_url
        self.seen.append((url, req.get_header("Authorization")))
        path = url.split("api.github.com", 1)[1]
        commit = {"sha": "f" * 40, "commit": {"message": "SEKRETNA TREŚĆ", "author": {
            "email": "x@example.com", "date": "2026-03-03T22:10:00Z"}}}
        if path == "/users/ktos":
            return FakeResp({"login": "ktos", "type": "User", "created_at": "2020-01-01T00:00:00Z",
                             "public_repos": 3, "email": "ktos@example.com", "bio": "prywatne"})
        if path.startswith("/users/ktos/repos") and "page=2" not in path:
            return FakeResp([
                {"name": "jawne", "private": False, "fork": False, "archived": False, "language": "Python",
                 "created_at": "2025-01-01T00:00:00Z", "owner": {"login": "ktos"}},
                {"name": "ukryte", "private": True, "fork": False, "owner": {"login": "ktos"}},
            ], link='<https://api.github.com/users/ktos/repos?type=owner&per_page=100&page=2>; rel="next"')
        if path.startswith("/users/ktos/repos"):
            return FakeResp([{"name": "widelec", "private": False, "fork": True, "owner": {"login": "ktos"}},
                             {"name": "drugie", "private": False, "fork": False, "archived": True,
                              "language": "TypeScript", "created_at": "2026-02-01T00:00:00Z",
                              "owner": {"login": "ktos"}}])
        if path.endswith("/languages"):
            return FakeResp({"Python": 1000})
        if "/commits" in path:
            if "/drugie/" in path:
                raise urllib.error.HTTPError(req.full_url, 409, "Git Repository is empty.", Message(), io.BytesIO())
            return FakeResp([commit] * 3)
        raise AssertionError(f"niedozwolony endpoint: {path}")

    def test_fetch_dump_public_only_no_messages_no_token(self):
        gh = extract.GitHub("tok_SEKRET123", opener=self.opener)
        m = extract.fetch_dump("ktos", self.tmp / "d", gh=gh)
        paths = [u.split("api.github.com", 1)[1] for u, _ in self.seen]
        for p in paths:
            self.assertRegex(p, r"^/(users/ktos(/repos\?.*)?|repos/ktos/(jawne|drugie)/(languages|commits\?author=ktos.*))$")
            self.assertNotRegex(p, r"^/(user|search|events)(/|\?|$)|graphql|ukryte|widelec")
        self.assertTrue(all(a == "Bearer tok_SEKRET123" for _, a in self.seen))
        blob = "".join(p.read_text(encoding="utf-8") for p in (self.tmp / "d").rglob("*.json"))
        for needle in ("tok_SEKRET", "SEKRETNA", "example.com", "f" * 40, "ukryte", "widelec", "prywatne"):
            self.assertNotIn(needle, blob)
        self.assertEqual(m["skipped"], {"other": 1, "fork": 1})
        data = extract.aggregate(extract.load_dump(self.tmp / "d"), year=2026)
        self.assertEqual(data["all_time"]["totals"]["repos"], 2)
        self.assertEqual(data["all_time"]["totals"]["commits"], 3)
        self.assertEqual(data["source"]["skipped_forks"], 1)
        self.assertEqual({v for k, v in walk(data) if k == "url"},
                         {"https://github.com/ktos/jawne", "https://github.com/ktos/drugie"})
        self.assertEqual(guard.check_json(data), [])

    def test_rate_limit_message(self):
        def limited(req, timeout=None):
            h = Message()
            h["X-RateLimit-Remaining"] = "0"
            h["X-RateLimit-Reset"] = "1893456000"
            raise urllib.error.HTTPError(req.full_url, 403, "rate limit", h, io.BytesIO())
        with self.assertRaisesRegex(extract.InputError, "limit zapytań"):
            extract.fetch_dump("ktos", self.tmp / "d", gh=extract.GitHub(opener=limited))

    def test_network_error_and_missing_user(self):
        def down(req, timeout=None):
            raise urllib.error.URLError("brak sieci")

        def nf(req, timeout=None):
            raise urllib.error.HTTPError(req.full_url, 404, "nf", Message(), io.BytesIO())
        with self.assertRaisesRegex(extract.InputError, "Brak połączenia"):
            extract.fetch_dump("ktos", self.tmp / "d", gh=extract.GitHub(opener=down))
        with self.assertRaisesRegex(extract.InputError, "Nie ma użytkownika"):
            extract.fetch_dump("ktos", self.tmp / "d", gh=extract.GitHub(opener=nf))
        with self.assertRaisesRegex(extract.InputError, "Niepoprawny login"):
            extract.fetch_dump("../user", self.tmp / "d", gh=extract.GitHub(opener=down))


class GuardGithub(unittest.TestCase):
    def test_repo_urls(self):
        ok = {"kind": "github", "user": "Ktos-1", "top": [{"name": "a.b", "url": "https://github.com/Ktos-1/a.b"}]}
        self.assertEqual(guard.check_json(ok), [])
        for bad in ("https://github.com/obcy/a", "https://github.com/Ktos-1", "https://github.com/Ktos-1/a/issues",
                    "http://github.com/Ktos-1/a", "https://gist.github.com/Ktos-1/a", "https://github.com/Ktos-1/a?x=1"):
            d = {"kind": "github", "user": "Ktos-1", "top": [{"url": bad}]}
            self.assertTrue(guard.check_json(d), bad)
        # bez znanego użytkownika: dowolny poprawny kształt repo, ale nadal nic więcej
        self.assertEqual(guard.check_json({"url": "https://github.com/x/y"}), [])
        self.assertTrue(guard.check_json({"note": "https://github.com/x/y"}))          # URL w zwykłym napisie
        self.assertTrue(guard.check_json({"github_url": "https://github.com/x/y"}))    # tylko klucz `url`
        self.assertEqual(guard.check_json({"url": "https://www.youtube.com/channel/UC" + "a" * 22}), [])

    def test_excluded_repo_name_in_url(self):
        d = {"kind": "github", "user": "k", "r": {"name": "x", "url": "https://github.com/k/tajny-projekt"}}
        self.assertTrue(any("wykluczona" in h for h in guard.check_json(d, excluded=["tajny-projekt"])))


@unittest.skipUnless(CHROME, "brak lokalnego Chromium")
class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="wf-ghpage-"))
        dump = fixture.write(cls.tmp / "dump")
        cls.srvs, cls.origins = [], {}
        for name, synth in (("synthetic", True), ("real", False)):
            web = cls.tmp / name
            shutil.copytree(THEME / "github", web)
            data = extract.aggregate(dict(extract.load_dump(dump), synthetic=synth), year=2026)
            (web / "data.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            srv, origin = serve_dir(web)
            cls.srvs.append(srv)
            cls.origins[name] = origin

    @classmethod
    def tearDownClass(cls):
        for s in cls.srvs:
            s.shutdown()
            s.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_renders_12_slides_without_overflow(self):
        for size, w in (("390,844", 390), ("1440,900", 1440)):
            dom = dump_dom(CHROME, f"{self.origins['synthetic']}/?static=1&check=1", size)
            self.assertNotIn("load-error", dom)
            overflow_report(self, dom, w)
            self.assertEqual(dom.count('class="slide'), 12)
            self.assertIn("DANE TESTOWE", dom)
            self.assertNotRegex(dom, r'id="testdata"[^>]*hidden')
            self.assertNotRegex(dom, r'href="https?://')            # fikcyjne repo bez linków
            self.assertRegex(dom, r'id="repos"><li')
            self.assertEqual(len(re.findall(r'<li class="reveal[^"]*"[^>]*><span class="m">', dom)), 12)
            self.assertRegex(dom, r'id="langstack"[^>]*><span')
            self.assertIn("Detektyw po godzinach", dom)
            self.assertIn("ostatni-swiadek", dom)

    def test_real_data_links_only_to_repo_pages(self):
        dom = dump_dom(CHROME, f"{self.origins['real']}/?static=1", "1440,900")
        self.assertNotIn("load-error", dom)
        links = re.findall(r'href="(https?://[^"]+)"', dom)
        self.assertGreater(len(links), 5)
        for u in links:
            self.assertRegex(u, REPO_URL)
        self.assertRegex(dom, r'id="testdata"[^>]*hidden')

    def test_quiz_reveal(self):
        dom = dump_dom(CHROME, f"{self.origins['synthetic']}/?static=1&reveal=1")
        self.assertIn('class="right"', dom)
        self.assertRegex(dom, r'id="quiz-out"[^>]*>(Trafione|Pudło)\.')

    def test_no_inline_script_or_style_in_html(self):
        html = (THEME / "github" / "index.html").read_text(encoding="utf-8")
        self.assertNotRegex(html, r"<script(?![^>]*\bsrc=)[^>]*>")
        self.assertNotRegex(html, r"\sstyle=")
        self.assertNotRegex(html, r"\son[a-z]+=")
        self.assertNotRegex(html, r"https?://")
        self.assertIn('http-equiv="Content-Security-Policy"', html)
        js = (THEME / "github" / "app.js").read_text(encoding="utf-8")
        self.assertNotRegex(js, r"https?://(?!www\.w3\.org/2000/svg)")


class Hues(unittest.TestCase):
    """Hermes bez zmian; YouTube i GitHub — subtelnie inne odcienie, ta sama reszta tokenów."""

    def root(self, kind):
        css = (THEME / kind / "style.css").read_text(encoding="utf-8")
        return dict(re.findall(r"--(ink|paper|mid|acc|film|mono|pad):\s*([^;]+);", css.split("}")[0]))

    def test_palettes(self):
        h, y, g, n = self.root("hermes"), self.root("youtube"), self.root("github"), self.root("any")
        self.assertEqual((h["acc"], h["paper"]), ("#d8262f", "#eeeae2"))
        self.assertNotEqual(y["acc"], h["acc"])
        self.assertNotEqual(g["acc"], h["acc"])
        self.assertNotEqual(g["acc"], y["acc"])
        for k in ("ink", "mid", "film", "mono", "pad"):
            self.assertEqual(h[k], y[k], k)
        for k in ("ink", "film", "mono", "pad"):   # GitHub: szarość może być chłodniejsza
            self.assertEqual(h[k], g[k], k)

        def rgb(x):
            return [int(x[i:i + 2], 16) for i in (1, 3, 5)]
        # YouTube subtelnie; GitHub z wyraźną domieszką błękitu (nawiązanie do portalu)
        self.assertLess(max(abs(a - b) for a, b in zip(rgb(y["paper"]), rgb(h["paper"]))), 10)
        self.assertLess(max(abs(a - b) for a, b in zip(rgb(g["paper"]), rgb(h["paper"]))), 16)
        r, _, b = rgb(g["acc"])
        self.assertGreater(b, r + 40, "akcent GitHub ma być niebieski")
        pr, _, pb = rgb(g["paper"])
        self.assertGreater(pb, pr, "papier GitHub chłodniejszy (niebieskawy)")
        cat = (THEME / "catalog" / "style.css").read_text(encoding="utf-8")
        self.assertIn(f'[data-tint="youtube"] {{ --acc: {y["acc"]}; --paper: {y["paper"]};', cat)
        self.assertIn(f'[data-tint="github"]  {{ --acc: {g["acc"]}; --paper: {g["paper"]};', cat)
        # Dowolne akta: przygaszona oliwka — zielony dominuje, papier o włos zielonkawy; reszta tokenów 1:1
        for k in ("ink", "mid", "film", "mono", "pad"):
            self.assertEqual(h[k], n[k], k)
        self.assertNotIn(n["acc"], (h["acc"], y["acc"], g["acc"]))
        nr, ng, nb = rgb(n["acc"])
        self.assertGreater(ng, nr, "akcent Dowolnych akt ma być oliwkowy (zieleń > czerwień)")
        self.assertGreater(ng, nb + 40, "akcent Dowolnych akt ma być oliwkowy (zieleń > błękit)")
        self.assertLess(max(abs(a - b) for a, b in zip(rgb(n["paper"]), rgb(h["paper"]))), 10)
        self.assertIn(f'[data-tint="any"]     {{ --acc: {n["acc"]}; --paper: {n["paper"]};', cat)


if __name__ == "__main__":
    unittest.main()
