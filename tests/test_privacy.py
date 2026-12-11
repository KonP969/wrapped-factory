"""Strażnik publikacji: reguły STRUKTURALNE dla showcase/ i dist/ + wąska lista prywatnych nazw YouTube.

Publiczna strona może zawierać prawdziwe agregaty autora (showcase/hermes.json), więc nie szukamy jego
liczb. Szukamy kształtów, które nigdy nie mogą wyciec (scripts/publish_guard.py): linki do filmów,
URL-e inne niż strona kanału pod kluczem `url`, ciągi ≥ 9 cyfr / numery telefonów, tunele Cloudflare,
ścieżki z katalogu opt, e-maile, tokeny. Jeśli istnieje lokalna lista wykluczeń (showcase/*_exclude.txt
— zawsze poza gitem), żadna jej nazwa nie może się pojawić w showcase/, w dist/ ani w plikach repo.

YouTube na publicznej stronie zostaje FIKCYJNY (decyzja właściciela), więc zostaje też krótka lista
prawdziwych nazw kanałów właściciela (zapisanych w kawałkach — ten plik sam ich nie zawiera).
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wf_paths import ROOT, SCRIPTS, load  # noqa: E402

guard = load("wf_publish_guard", SCRIPTS / "publish_guard.py")
SHOWCASE = ROOT / "showcase"
SKIP_DIRS = {".git", "legacy-minimal", "__pycache__"}
REPO_WIDE = ("tunel cloudflare", "ścieżka systemowa", "token")     # reguły sensowne dla całego repo
YT_PARTS = [  # prawdziwe kanały właściciela — YouTube nie jest publikowany
    ("Wim ", "Hof"), ("Kanał ", "Zero"), ("mBa", "nk"), ("Watch", "Mojo"), ("Comp", "aric"), ("Meet ", "Kevin"),
    ("Aleks ", "Szach"), ("Silver", "Fang"),
]
YT_NEEDLES = ["".join(p) for p in YT_PARTS]


def publishable(root: Path):
    """Pliki, które mogą trafić do commita: śledzone + nieśledzone-nieignorowane."""
    if (root / ".git").exists() and shutil.which("git"):
        r = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "-co", "--exclude-standard"],
                           capture_output=True, check=True)
        return [root / n for n in r.stdout.decode("utf-8").split("\0") if n]
    return [p for p in root.rglob("*") if not SKIP_DIRS & set(p.relative_to(root).parts)]


def exclude_names():
    return [n for f in sorted(SHOWCASE.glob("*_exclude.txt")) for n in guard.load_exclude(f)]


def needle_hits(root: Path, files=None, needles=YT_NEEDLES):
    hits = []
    for p in (files if files is not None else root.rglob("*")):
        if not p.is_file() or SKIP_DIRS & set(p.relative_to(root).parts) or p.name.endswith("_exclude.txt"):
            continue
        blob = p.read_bytes().decode("utf-8", errors="replace").lower()
        hits += [f"{p.relative_to(root)}: [{n[:2]}…{len(n)} znaków]" for n in needles if n.lower() in blob]
    return hits


def build(*args):
    return subprocess.run([sys.executable, "-I", str(SCRIPTS / "build_showcase.py"), *map(str, args)],
                          capture_output=True, text=True)


class GuardRules(unittest.TestCase):
    def test_each_rule_fires(self):
        bad = {
            "watch": "https://www.youtube.com/watch?v=abcdefghijk", "short": "youtu.be/abc", "s": "x/shorts/abc",
            "chat": "id 1234567890", "phone": "+48 600 123 456", "tunnel": "abc." + "trycloud" + "flare.com",
            "path": "/op" + "t/data/x", "mail": "jan@example.com", "gh": "gh" + "o_" + "A" * 30,
            "sk": "s" + "k-" + "a" * 24, "slack": "xo" + "xb-123", "plain_url": "zobacz https://example.org",
        }
        for k, v in bad.items():
            self.assertTrue(guard.check_json({k: v}), k)

    def test_url_key_only_exact_channel(self):
        ok = {"url": "https://www.youtube.com/channel/UC" + "a" * 22, "n": 407025495, "t": "Sezon 1 · 2026"}
        self.assertEqual(guard.check_json(ok), [])
        self.assertTrue(guard.check_json({"url": "https://www.youtube.com/@kanal"}))
        self.assertTrue(guard.check_json({"url": "https://www.youtube.com/channel/UC" + "a" * 21}))

    def test_excluded_names_case_insensitive_in_json(self):
        self.assertTrue(guard.check_json({"x": [{"name": "Tajny KANAŁ"}]}, excluded=["tajny kanał"]))

    def test_cli_exit_code(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "a.json").write_text(json.dumps({"t": "mail a@b.pl"}), encoding="utf-8")
            self.assertEqual(guard.main([d]), 1)
            (Path(d) / "a.json").write_text(json.dumps({"t": "ok"}), encoding="utf-8")
            self.assertEqual(guard.main([d]), 0)

    def test_this_file_does_not_contain_needles(self):
        text = Path(__file__).read_text(encoding="utf-8").lower()
        for n in YT_NEEDLES:
            self.assertNotIn(n.lower(), text)


class Showcase(unittest.TestCase):
    def test_published_jsons_pass_guard(self):
        files = sorted(SHOWCASE.glob("*.json"))
        if not files:
            self.skipTest("brak showcase/*.json — publikacja używa fikcyjnych przykładów")
        names = exclude_names()
        for f in files:
            self.assertEqual(guard.check_json(json.loads(f.read_text(encoding="utf-8")), f.name, names), [])

    def test_youtube_showcase_stays_synthetic(self):
        """Decyzja właściciela: YouTube na publicznej stronie zostaje fikcyjny."""
        f = SHOWCASE / "youtube.json"
        if f.exists():
            self.assertTrue(json.loads(f.read_text(encoding="utf-8")).get("synthetic"),
                            "showcase/youtube.json z prawdziwymi danymi — YouTube nie jest publikowany")

    @unittest.skipUnless((ROOT / ".git").exists() and shutil.which("git"), "brak gita")
    def test_exclude_lists_are_git_ignored(self):
        for name in ("youtube_exclude.txt", "hermes_exclude.txt", "cokolwiek_exclude.txt"):
            r = subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-q", f"showcase/{name}"])
            self.assertEqual(r.returncode, 0, f"showcase/{name} nie jest ignorowany przez git")

    def test_excluded_names_absent_from_publishable_repo_files(self):
        names = exclude_names()
        if not names:
            self.skipTest("brak lokalnej listy wykluczeń")
        self.assertEqual(needle_hits(ROOT, publishable(ROOT), names), [])


class RepoWide(unittest.TestCase):
    def test_no_tunnels_paths_tokens_in_publishable_files(self):
        rules = [(label, rx) for label, rx in guard.COMMON if label in REPO_WIDE]
        self.assertEqual(len(rules), 3)
        hits = []
        for p in publishable(ROOT):
            if not p.is_file() or p.suffix in (".png", ".jpg", ".zip", ".db"):
                continue
            text = p.read_bytes().decode("utf-8", errors="replace")
            in_tests = p.relative_to(ROOT).parts[0] == "tests"   # testy filtra celowo mają fałszywe klucze
            hits += [f"{p.relative_to(ROOT)}: {label}" for label, rx in rules
                     if rx.search(text) and not (in_tests and label == "token")]
        self.assertEqual(hits, [])

    def test_no_private_youtube_channels_in_repo(self):
        self.assertEqual(needle_hits(ROOT, publishable(ROOT)), [])


class Builds(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wf-priv-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fresh_demo_build_passes_guard(self):
        r = build("--out", self.tmp / "d")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(guard.check_path(self.tmp / "d"), [])
        self.assertEqual(needle_hits(self.tmp / "d"), [])

    def test_fresh_published_build_passes_guard(self):
        """Dokładnie to, co buduje .github/workflows/pages.yml."""
        r = build("--published", SHOWCASE, "--out", self.tmp / "p")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(guard.check_path(self.tmp / "p", exclude_names()), [])
        self.assertEqual(needle_hits(self.tmp / "p"), [])
        self.assertTrue(json.loads((self.tmp / "p" / "youtube" / "data.json").read_text(encoding="utf-8"))["synthetic"])

    def test_dist_passes_guard_if_present(self):
        dist = ROOT / "dist"
        if not dist.exists():
            self.skipTest("brak dist/")
        self.assertEqual(guard.check_path(dist, exclude_names()), [])
        self.assertEqual(needle_hits(dist), [])


if __name__ == "__main__":
    unittest.main()
