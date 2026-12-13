"""Konektor git_local: fikcyjny fixture → zdarzenia zgodne z kontraktem → walidator OK.

Wygenerowane przez scripts/new_connector.py (klasa ConnectorGitLocalTest bez zmian), potem dopisane
GitLocalTest: tymczasowe repo z ustalonymi datami (GIT_AUTHOR_DATE / GIT_COMMITTER_DATE), dwóch fikcyjnych
autorów, wiadomości z „sekretami” i e-mailem — w wyniku zostają tylko czas, katalog i liczba plików.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "connectors" / "git_local"


class ConnectorGitLocalTest(unittest.TestCase):
    def run_connector(self, out, *extra):
        return subprocess.run([sys.executable, "-I", str(D / "connector.py"), "--input", str(D / "fixture.json"),
                               "--out", str(out), *extra], capture_output=True, text=True, timeout=60)

    def test_fixture_to_valid_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "events.jsonl"
            r = self.run_connector(out)
            self.assertEqual(r.returncode, 0, r.stderr)
            events = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
            self.assertGreater(len(events), 0)
            for e in events:
                self.assertEqual(set(e), {"when", "item", "group", "amount", "source"})
                self.assertEqual(e["source"], "git_local")
            raw = json.loads((D / "fixture.json").read_text(encoding="utf-8"))
            text = out.read_text(encoding="utf-8")
            for rec in raw:                       # tekst pozycji nie przecieka (domyślnie maskowany)
                if isinstance(rec, dict) and rec.get("title"):
                    self.assertNotIn(rec["title"], text)
            c = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "check_connector.py"), str(D),
                                "--events", str(out)], capture_output=True, text=True, timeout=60)
            self.assertEqual(c.returncode, 0, c.stdout + c.stderr)
            self.assertIn("OK", c.stdout)

    def test_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "events.jsonl"
            r = self.run_connector(out, "--dry-run")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertFalse(out.exists())


GIT = shutil.which("git")

COMMITS = [  # (autor, data z przesunięciem, pliki, wiadomość)
    ("Alicja Testowa", "2026-03-02T09:15:00+01:00", ["src/a.py", "src/b.py", "docs/x.md"],
     "TAJNA wiadomość: hasło do sejfu, pisz na alicja@example.com"),
    ("Alicja Testowa", "2026-03-03T23:40:00+01:00", ["docs/x.md"], "Poprawka opisu klienta Kowalski"),
    ("Bruno Fikcyjny", "2026-03-04T10:00:00+01:00", ["src/c.py"], "Prywatna notatka Bruna"),
    ("Alicja Testowa", "2026-04-05T07:05:00+02:00", ["README.md", "LICENSE"], "Plik główny"),
    ("Alicja Testowa", "2026-04-06T12:00:00+02:00", ["src/a.py", "docs/y.md"], "Remis: src vs docs"),
]


def git(repo, *args, env=None):
    return subprocess.run([GIT, "-C", str(repo), *args], capture_output=True, text=True, check=True,
                          env=env, timeout=60)


def make_repo(tmp):
    repo = Path(tmp) / "repo"
    repo.mkdir()
    base = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    base.update(GIT_CONFIG_NOSYSTEM="1", HOME=str(tmp))
    git(repo, "init", "-q", "-b", "main", env=base)
    for i, (author, when, files, msg) in enumerate(COMMITS):
        for f in files:
            p = repo / f
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(f"wersja {i}\n", encoding="utf-8")
        git(repo, "add", *files, env=base)
        email = author.split()[0].lower() + "@example.com"
        env = dict(base, GIT_AUTHOR_NAME=author, GIT_AUTHOR_EMAIL=email, GIT_COMMITTER_NAME=author,
                   GIT_COMMITTER_EMAIL=email, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
        git(repo, "commit", "-q", "-m", msg, env=env)
    return repo


def run(*args):
    return subprocess.run([sys.executable, "-I", *map(str, args)], capture_output=True, text=True, timeout=120)


@unittest.skipUnless(GIT, "brak git")
class GitLocalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.repo = make_repo(cls.tmp.name)
        cls.n = 0

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def connector(self, *extra):
        type(self).n += 1
        out = Path(self.tmp.name) / f"ev-{self.n}.jsonl"
        r = run(D / "connector.py", "--repo", self.repo, "--out", out, *extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        return out, [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]

    def test_author_filter_counts_groups_amounts(self):
        _, ev = self.connector("--author", "Alicja")
        self.assertEqual(len(ev), 4)
        self.assertEqual([e["when"] for e in ev], [c[1] for c in COMMITS if c[0].startswith("Alicja")])
        self.assertEqual([e["group"] for e in ev], ["src", "docs", "(katalog główny)", "docs"])
        self.assertEqual([e["amount"] for e in ev], [3, 1, 2, 2])
        self.assertTrue(all(e["item"] is None and e["source"] == "git_local" for e in ev))

    def test_all_authors_and_window(self):
        self.assertEqual(len(self.connector()[1]), 5)
        self.assertEqual(len(self.connector("--since", "2026-04-01")[1]), 2)
        self.assertEqual(len(self.connector("--until", "2026-03-03")[1]), 2)

    def test_no_messages_emails_names_or_hashes(self):
        out, _ = self.connector()
        text = out.read_text(encoding="utf-8")
        hashes = git(self.repo, "log", "--format=%H").stdout.split()
        for secret in ["TAJNA", "sejfu", "Kowalski", "notatka", "@", "example", "Alicja", "Bruno", "a.py",
                       "x.md", "README"] + [h[:7] for h in hashes]:
            self.assertNotIn(secret, text)

    def test_check_connector_ok(self):
        out, _ = self.connector("--author", "Alicja")
        c = run(ROOT / "scripts" / "check_connector.py", D, "--events", out)
        self.assertEqual(c.returncode, 0, c.stdout + c.stderr)
        self.assertIn("OK: git_local · 4 zdarzeń", c.stdout)

    def test_dry_run_and_errors(self):
        out = Path(self.tmp.name) / "dry.jsonl"
        r = run(D / "connector.py", "--repo", self.repo, "--out", out, "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("5 zdarzeń", r.stdout)
        self.assertFalse(out.exists())
        r = run(D / "connector.py", "--repo", Path(self.tmp.name) / "nie-ma", "--out", out)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("BŁĄD", r.stderr)
        r = run(D / "connector.py", "--repo", self.repo, "--author", "Nikt", "--out", out)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(out.exists())

    def test_metadata(self):
        meta = json.loads((D / "connector.json").read_text(encoding="utf-8"))
        self.assertEqual((meta["name"], meta["access"]), ("git_local", "local"))
        self.assertEqual(meta["fields"], ["when", "group", "amount"])
        self.assertTrue(any("wiadomo" in x for x in meta["privacy"]["does_not_read"]))
        src = (D / "connector.py").read_text(encoding="utf-8")
        for forbidden in ("%s", "%b", "%B", "%ae", "%an", "%ce", "%cn", "%H"):
            self.assertNotIn(forbidden, src, "format git log nie prosi o wiadomości, autorów ani hashe")


if __name__ == "__main__":
    unittest.main()
