#!/usr/bin/env python3
"""Skan historii: wzorce strażnika publikacji w liniach DODANYCH przez nowe commity.

Uzupełnia testy repo (które widzą tylko bieżące drzewo): sprawdza każdy commit z zakresu BASE..HEAD,
więc złapie też sekret dodany w jednym commicie i usunięty w następnym (historia jest publiczna).

Reguły (te same co scripts/publish_guard.py → COMMON, bez żadnych prawdziwych nazw):
  tunel cloudflare, ścieżka systemowa (katalog opt), token (gh*_, sk-, xox?-), adres e-mail.
Wyjątki: e-maile w zarezerwowanych domenach przykładowych (example.com/.org/.net, RFC 2606) — fixture'y
filtrów; w tests/ (i w tym skrypcie, który opisuje wyjątki) także fałszywe tokeny i krótki adres testowy
w domenie b.pl (dane testowe strażnika). Pliki binarne są pomijane.

Użycie:
  python3 -I scripts/scan_changes.py --base ORIGIN_SHA [--head HEAD]   # zakres BASE..HEAD
  python3 -I scripts/scan_changes.py --last 20                          # ostatnie N commitów
Kod wyjścia 1 i lista „commit plik: reguła” (bez treści linii), gdy coś się znajdzie.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import publish_guard as guard  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
LABELS = ("tunel cloudflare", "ścieżka systemowa", "token", "adres e-mail")
RULES = [(label, rx) for label, rx in guard.COMMON if label in LABELS]
EXAMPLE_EMAIL = re.compile(r"@example\.(?:com|org|net)$", re.I)
TEST_EMAIL = re.compile(r"@(?:example\.(?:com|org|net)|b\.pl)$", re.I)
ZERO = "0" * 40


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True, check=True,
                          encoding="utf-8", errors="replace").stdout


def commits(base: str | None, head: str, last: int | None) -> list[str]:
    if last is not None:
        return git("rev-list", f"--max-count={last}", head).split()
    if not base or base == ZERO:                     # nowa gałąź: tylko commit HEAD
        return [git("rev-parse", head).strip()]
    known = subprocess.run(["git", "-C", str(REPO), "cat-file", "-e", f"{base}^{{commit}}"], capture_output=True)
    if known.returncode != 0:                        # np. force-push: bazy nie ma — skanuj szerzej
        print(f"uwaga: nie znam commita bazowego {base[:10]} — skanuję ostatnie 50 commitów")
        return git("rev-list", "--max-count=50", head).split()
    return git("rev-list", f"{base}..{head}").split()


def line_hits(path: str, line: str) -> list[str]:
    in_tests = path.startswith("tests/") or path == "scripts/scan_changes.py"
    out = []
    for label, rx in RULES:
        if not rx.search(line):
            continue
        if in_tests and label == "token":
            continue
        ok_mail = TEST_EMAIL if in_tests else EXAMPLE_EMAIL
        if label == "adres e-mail" and all(ok_mail.search(m.group(0)) for m in rx.finditer(line)):
            continue
        out.append(label)
    return out


def scan_commit(sha: str) -> list[str]:
    diff = git("show", "--format=", "--no-color", "--unified=0", "--diff-filter=AMR", "--no-renames", sha)
    hits, path = [], None
    for raw in diff.splitlines():
        if raw.startswith("+++ "):
            path = raw[6:] if raw.startswith("+++ b/") else None
        elif raw.startswith("+") and path:
            hits += [f"{sha[:10]} {path}: {label}" for label in line_hits(path, raw[1:])]
    return sorted(set(hits))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Skan dodanych linii w nowych commitach (wzorce strażnika)")
    ap.add_argument("--base", help="SHA przed zmianami (np. github.event.before / baza PR)")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--last", type=int, help="zamiast --base: ostatnie N commitów")
    ap.add_argument("--repo", type=Path, default=None, help="repozytorium (domyślnie to, w którym leży skrypt)")
    a = ap.parse_args(argv)
    global REPO
    REPO = a.repo or REPO
    shas = commits(a.base, a.head, a.last)
    hits = [h for s in shas for h in scan_commit(s)]
    if hits:
        print("NIE PRZESZŁO — wzorce w dodanych liniach:\n  " + "\n  ".join(hits))
        return 1
    print(f"OK: {len(shas)} commitów, brak tuneli, ścieżek systemowych, tokenów i e-maili w dodanych liniach")
    return 0


if __name__ == "__main__":
    sys.exit(main())
