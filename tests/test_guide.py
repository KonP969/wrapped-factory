"""docs/JAK-ZACZAC.md — przewodnik dla początkujących: istnieje, jest w gicie i nie kłamie o poleceniach.

Każde `python3 scripts/…` / `adapters/…` z bloków bash musi wskazywać istniejący plik, a każda flaga
podana do build_showcase.py / publish_guard.py musi istnieć w ich --help. (Pełny przebieg poleceń na
fixture'ach: tests/test_any_page.py, tests/test_build.py, tests/test_github.py.)
"""
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wf_paths import ROOT  # noqa: E402

GUIDE = ROOT / "docs" / "JAK-ZACZAC.md"


def bash_blocks(text):
    return re.findall(r"```bash\n(.*?)```", text, re.S)


class Guide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = GUIDE.read_text(encoding="utf-8")

    def test_sections(self):
        for h in ("## Co potrzebujesz", "## Pobierz fabrykę", "## Przepis A", "## Przepis B", "## Przepis C",
                  "## Przepis D", "## Prywatność w 5 punktach", "## Coś nie działa"):
            self.assertIn(h, self.text)
        for must in ("python3 --version", "https://www.python.org/downloads/", "Download ZIP", "git clone",
                     "takeout.google.com", "JSON", "http.server 8000", "http://127.0.0.1:8000/",
                     "publish_guard.py", "AGENTS.md", "Connector Kit", "publish_groups"):
            self.assertIn(must, self.text, must)

    def test_linked_from_readme_top(self):
        head = (ROOT / "README.md").read_text(encoding="utf-8")[:1200]
        self.assertIn("docs/JAK-ZACZAC.md", head)

    @unittest.skipUnless((ROOT / ".git").exists() and shutil.which("git"), "brak gita")
    def test_guide_not_git_ignored(self):
        r = subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-q", "docs/JAK-ZACZAC.md"])
        self.assertEqual(r.returncode, 1, "docs/JAK-ZACZAC.md jest ignorowany przez git")
        r = subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-q", "docs/inny-plan.md"])
        self.assertEqual(r.returncode, 0, "pozostałe pliki docs/ mają zostać lokalne")

    def test_commands_reference_real_files_and_flags(self):
        helps = {}
        cmds = [line.strip() for b in bash_blocks(self.text) for line in b.splitlines()
                if line.strip().startswith(("python3 ", "cp "))]
        self.assertGreaterEqual(len(cmds), 8)
        for c in cmds:
            for rel in re.findall(r"(?<![~/\w])((?:scripts|adapters|examples)/[\w./-]+)", c):
                self.assertTrue((ROOT / rel).exists(), f"{c}: brak {rel}")
            m = re.match(r"python3 (scripts/(?:build_showcase|publish_guard)\.py)", c)
            if m:
                if m.group(1) not in helps:
                    helps[m.group(1)] = subprocess.run([sys.executable, "-I", str(ROOT / m.group(1)), "--help"],
                                                       capture_output=True, text=True).stdout
                for flag in re.findall(r"\s(--[a-z-]+)", c):
                    self.assertIn(flag, helps[m.group(1)], f"{c}: nieznana flaga {flag}")
