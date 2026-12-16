"""scripts/scan_changes.py — wzorce strażnika w liniach dodanych przez commity (CI: nowe commity)."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wf_paths import ROOT, SCRIPTS  # noqa: E402

SCAN = SCRIPTS / "scan_changes.py"
HAS_GIT = bool(shutil.which("git"))


def scan(*args):
    return subprocess.run([sys.executable, "-I", str(SCAN), *map(str, args)], capture_output=True, text=True)


@unittest.skipUnless(HAS_GIT, "brak gita")
class ScanChanges(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="wf-scan-"))
        self.git("init", "-q")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.d), "-c", "user.name=T", "-c", "user.email=t@localhost", *args],
                       check=True, capture_output=True)

    def commit(self, rel, text):
        p = self.d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        self.git("add", rel)
        self.git("commit", "-q", "-m", "c")

    def test_clean_history_passes(self):
        self.commit("a.md", "zwykły tekst, kontakt: ktos@example.com\n")
        r = scan("--repo", self.d, "--last", 5)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_secret_added_then_removed_is_caught(self):
        self.commit("a.md", "start\n")
        self.commit("a.md", "start\nklucz " + "gh" + "p_" + "A" * 30 + "\n")
        self.commit("a.md", "start\n")                       # usunięty — ale historia go pamięta
        r = scan("--repo", self.d, "--last", 3)
        self.assertEqual(r.returncode, 1)
        self.assertIn("a.md: token", r.stdout)
        self.assertNotIn("A" * 30, r.stdout)                   # raport bez treści linii

    def test_each_rule(self):
        bad = {"tunel cloudflare": "x.trycloud" + "flare.com", "ścieżka systemowa": "/op" + "t/data/x",
               "adres e-mail": "jan" + "@" + "firma.pl"}
        for label, text in bad.items():
            self.commit("doc.md", f"{label}: {text}\n")
            r = scan("--repo", self.d, "--last", 1)
            self.assertEqual(r.returncode, 1, label)
            self.assertIn(label, r.stdout)

    def test_tests_dir_may_hold_fake_tokens(self):
        self.commit("tests/t.py", "x = 'sk-' + 'a' * 20  # sk-aaaaaaaaaaaaaaaaaaaa\nm = 'a@b.pl'\n")
        self.assertEqual(scan("--repo", self.d, "--last", 1).returncode, 0)

    def test_range_and_new_branch(self):
        self.commit("a.md", "ok\n")
        base = subprocess.run(["git", "-C", str(self.d), "rev-parse", "HEAD"], capture_output=True,
                              text=True).stdout.strip()
        self.commit("b.md", "/op" + "t/x\n")
        self.assertEqual(scan("--repo", self.d, "--base", base).returncode, 1)
        self.assertEqual(scan("--repo", self.d, "--base", "0" * 40).returncode, 1)   # nowa gałąź: HEAD
        r = scan("--repo", self.d, "--base", "1" * 40)                                # nieznana baza (force-push)
        self.assertEqual(r.returncode, 1)
        self.assertIn("ostatnie 50", r.stdout)

    @unittest.skipUnless((ROOT / ".git").exists(), "brak historii repo")
    def test_this_repo_recent_history_is_clean(self):
        r = scan("--last", 50)
        self.assertEqual(r.returncode, 0, r.stdout)
