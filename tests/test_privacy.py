"""Strażnik prywatności: żaden prawdziwy identyfikator ani liczba właściciela nie może trafić do repo ani do dist/.

Frazy są zapisane w kawałkach, żeby ten plik sam ich nie zawierał. Przeszukiwane:
  * repo: każdy plik, który git by opublikował (śledzony albo nieignorowany; `git ls-files -co
    --exclude-standard`), bez legacy-minimal/ i .git/ — bez gita: wszystkie pliki na dysku;
  * świeży build demo oraz dist/ (jeśli istnieje) — zawsze w całości, niezależnie od .gitignore.
Pliki ignorowane przez git (np. stare docs/ z prawdziwymi liczbami) nigdy nie trafiają do commita.
"""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wf_paths import ROOT, SCRIPTS  # noqa: E402

PARTS = [
    ("566", "40"), ("56 ", "640"), ("56\u00a0", "640"), ("52", "38"), ("Alej", "andro"), ("Wim ", "Hof"),
    ("Kanał ", "Zero"), ("mBa", "nk"), ("Watch", "Mojo"), ("Comp", "aric"), ("Meet ", "Kevin"),
    ("Aleks ", "Szach"), ("Silver", "Fang"), ("87152", "74566"), ("trycloud", "flare"),
]
NEEDLES = ["".join(p) for p in PARTS]
SKIP_DIRS = {".git", "legacy-minimal", "__pycache__"}


def publishable(root: Path):
    """Pliki, które mogą trafić do commita: śledzone + nieśledzone-nieignorowane."""
    if (root / ".git").exists() and shutil.which("git"):
        r = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "-co", "--exclude-standard"],
                           capture_output=True, check=True)
        return [root / n for n in r.stdout.decode("utf-8").split("\0") if n]
    return list(root.rglob("*"))


def scan(root: Path, files=None):
    hits = []
    needles = [(n, n.encode("utf-8").lower()) for n in NEEDLES]
    for p in (files if files is not None else root.rglob("*")):
        if not p.is_file() or SKIP_DIRS & set(p.relative_to(root).parts):
            continue
        blob = p.read_bytes().lower()
        for n, b in needles:
            if b in blob:
                hits.append(f"{p.relative_to(root)}: [{n[:2]}…{len(n)} znaków]")
    return hits


class PrivacyGuard(unittest.TestCase):
    def test_this_file_does_not_contain_needles(self):
        text = Path(__file__).read_text(encoding="utf-8").lower()
        for n in NEEDLES:
            self.assertNotIn(n.lower(), text)

    def test_repo_is_clean(self):
        self.assertEqual(scan(ROOT, publishable(ROOT)), [])

    def test_fresh_demo_build_is_clean(self):
        tmp = Path(tempfile.mkdtemp(prefix="wf-priv-"))
        try:
            r = subprocess.run([sys.executable, "-I", str(SCRIPTS / "build_showcase.py"), "--out", str(tmp / "d")],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(scan(tmp / "d"), [])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_dist_is_clean_if_present(self):
        dist = ROOT / "dist"
        if not dist.exists():
            self.skipTest("brak dist/")
        self.assertEqual(scan(dist), [])


if __name__ == "__main__":
    unittest.main()
