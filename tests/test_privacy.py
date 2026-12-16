"""Strażnik publikacji: reguły STRUKTURALNE dla showcase/ i dist/ + lokalne listy prywatnych nazw.

Publiczna strona może zawierać prawdziwe agregaty autora (showcase/hermes.json), więc nie szukamy jego
liczb. Szukamy kształtów, które nigdy nie mogą wyciec (scripts/publish_guard.py): linki do filmów,
URL-e inne niż strona kanału pod kluczem `url`, ciągi ≥ 9 cyfr / numery telefonów, tunele Cloudflare,
ścieżki z katalogu opt, e-maile, tokeny. Jeśli istnieje lokalna lista wykluczeń (showcase/*_exclude.txt
— zawsze poza gitem), żadna jej nazwa nie może się pojawić w showcase/, w dist/ ani w plikach repo.

YouTube na publicznej stronie zostaje FIKCYJNY (decyzja właściciela). Prawdziwe nazwy kanałów NIE są
zapisane w repo (ani w kawałkach): mechanizm testujemy na fikcyjnych nazwach (FICTIONAL_NEEDLES), a skan
całego repo używa LOKALNEJ listy showcase/youtube_exclude.txt — gdy jej nie ma, test jest pomijany
z jasnym powodem. Treść lokalnej listy nigdy nie trafia do komunikatów (tylko numer wiersza).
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
# Fikcyjne nazwy do sprawdzenia SAMEGO mechanizmu skanowania (nie istnieją w żadnych danych).
FICTIONAL_NEEDLES = ["Kanał Testowy Zeta", "Detektyw Fikcyjny 77"]
YT_LOCAL = SHOWCASE / "youtube_exclude.txt"      # prywatna lista prawdziwych kanałów — poza gitem
NO_LOCAL = ("brak lokalnej showcase/youtube_exclude.txt (lista prawdziwych kanałów trzymana poza gitem) — "
            "skan prywatnych nazw YouTube pominięty")


def youtube_names():
    """Nazwy z lokalnej listy (może jej nie być). Nigdy nie wypisujemy ich treści."""
    return guard.load_exclude(YT_LOCAL)


def publishable(root: Path):
    """Pliki, które mogą trafić do commita: śledzone + nieśledzone-nieignorowane."""
    if (root / ".git").exists() and shutil.which("git"):
        r = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "-co", "--exclude-standard"],
                           capture_output=True, check=True)
        return [root / n for n in r.stdout.decode("utf-8").split("\0") if n]
    return [p for p in root.rglob("*") if not SKIP_DIRS & set(p.relative_to(root).parts)]


def exclude_names():
    return [n for f in sorted(SHOWCASE.glob("*_exclude.txt")) for n in guard.load_exclude(f)]


def needle_hits(root: Path, files=None, needles=()):
    """Pliki zawierające którąś z nazw — w raporcie tylko ścieżka i numer nazwy na liście, nigdy sama nazwa."""
    hits = []
    for p in (files if files is not None else root.rglob("*")):
        if not p.is_file() or SKIP_DIRS & set(p.relative_to(root).parts) or p.name.endswith("_exclude.txt"):
            continue
        blob = p.read_bytes().decode("utf-8", errors="replace").lower()
        hits += [f"{p.relative_to(root)}: [nazwa nr {i} z listy]" for i, n in enumerate(needles, 1)
                 if n.lower() in blob]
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

    def test_needle_scan_mechanism_on_fictional_names(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "a.json").write_text(json.dumps({"k": "kanał testowy ZETA"}, ensure_ascii=False), encoding="utf-8")
            (root / "b.html").write_text("<p>nic tu nie ma</p>", encoding="utf-8")
            (root / "c_exclude.txt").write_text(FICTIONAL_NEEDLES[1], encoding="utf-8")   # listy są pomijane
            hits = needle_hits(root, needles=FICTIONAL_NEEDLES)
            self.assertEqual(hits, ["a.json: [nazwa nr 1 z listy]"])
            self.assertNotIn("Zeta", " ".join(hits))                 # raport nie powtarza nazwy

    def test_this_file_does_not_contain_local_names(self):
        names = youtube_names()
        if not names:
            self.skipTest(NO_LOCAL)
        text = Path(__file__).read_text(encoding="utf-8").lower()
        self.assertEqual([i for i, n in enumerate(names, 1) if n.lower() in text], [])

    def test_local_youtube_list_is_git_ignored(self):
        if not ((ROOT / ".git").exists() and shutil.which("git")):
            self.skipTest("brak gita")
        r = subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-q", "showcase/youtube_exclude.txt"])
        self.assertEqual(r.returncode, 0)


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
        names = youtube_names()
        if not names:
            self.skipTest(NO_LOCAL)
        self.assertEqual(needle_hits(ROOT, publishable(ROOT), names), [])

    def test_no_fictional_needles_leak_into_repo(self):
        """Fikcyjne nazwy są tylko w tym pliku testu — nigdzie indziej."""
        files = [p for p in publishable(ROOT) if p.resolve() != Path(__file__).resolve()]
        self.assertEqual(needle_hits(ROOT, files, FICTIONAL_NEEDLES), [])


class Builds(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wf-priv-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fresh_demo_build_passes_guard(self):
        r = build("--out", self.tmp / "d")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(guard.check_path(self.tmp / "d"), [])
        self.assertEqual(needle_hits(self.tmp / "d", needles=youtube_names() + FICTIONAL_NEEDLES), [])

    def test_fresh_published_build_passes_guard(self):
        """Dokładnie to, co buduje .github/workflows/pages.yml."""
        r = build("--published", SHOWCASE, "--out", self.tmp / "p")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(guard.check_path(self.tmp / "p", exclude_names()), [])
        self.assertEqual(needle_hits(self.tmp / "p", needles=youtube_names() + FICTIONAL_NEEDLES), [])
        self.assertTrue(json.loads((self.tmp / "p" / "youtube" / "data.json").read_text(encoding="utf-8"))["synthetic"])

    def test_dist_passes_guard_if_present(self):
        dist = ROOT / "dist"
        if not dist.exists():
            self.skipTest("brak dist/")
        self.assertEqual(guard.check_path(dist, exclude_names()), [])
        self.assertEqual(needle_hits(dist, needles=youtube_names()), [])


if __name__ == "__main__":
    unittest.main()
