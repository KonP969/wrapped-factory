#!/usr/bin/env python3
"""Konektor git_local → events.jsonl (kontrakt: connectors/CONTRACT.md).

Dostęp: local — dowolne LOKALNE repozytorium git, przez `git log` (tylko odczyt, bez sieci).
Zdarzenie = commit: `when` = czas autora (z jego strefą), `group` = najczęściej dotykany katalog
najwyższego poziomu, `amount` = liczba zmienionych plików. Brak `item`: wiadomości commitów,
autorzy, e-maile, hashe i nazwy plików nie są nawet pobierane.

Zbudowany szkieletem: python3 -I scripts/new_connector.py git_local --access local

Użycie:
  python3 -I connectors/git_local/connector.py --repo ŚCIEŻKA [--author WZORZEC] --out /prywatny/katalog/events.jsonl [--since RRRR-MM-DD] [--until RRRR-MM-DD] [--dry-run]
  python3 -I scripts/check_connector.py connectors/git_local --events /prywatny/katalog/events.jsonl --sample 5

Prywatność: tylko metadane (czas, kategoria, liczba). Pozycje (`item`) są maskowane, dopóki użytkownik
wprost nie poprosi o --keep-item-text. Nigdy: treści, URL-e, e-maile, numery, identyfikatory.
"""
import csv
import io
import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _kit  # noqa: E402

NAME = "git_local"


def _read_json(path):
    """JSON (lista albo obiekt), JSONL albo CSV → dane. Wejście to niezaufany plik: tylko parsowanie."""
    text = Path(path).read_text(encoding="utf-8-sig")
    if str(path).endswith((".jsonl", ".ndjson")):
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    if str(path).endswith(".csv"):
        return list(csv.DictReader(io.StringIO(text)))
    return json.loads(text)


ROOT_GROUP = "(katalog główny)"     # pliki leżące bezpośrednio w korzeniu repozytorium
OTHER_GROUP = "(inny katalog)"      # nazwa katalogu wygląda jak e-mail/URL/numer → nie zapisujemy jej
SEP = "\x1e"                        # separator rekordów w wyjściu git log


def add_args(ap):
    ap.add_argument("--repo", help="ścieżka do LOKALNEGO repozytorium git (tylko odczyt: git log)")
    ap.add_argument("--author", help="filtr autora przekazywany do git log --author (nie trafia do wyniku)")
    ap.add_argument("--input", help="plik JSON z surowymi commitami [{when, files}] (testy / zrzut offline)")


def fetch(args):
    """Commity z lokalnego repo: tylko czas autora (%aI, ISO z przesunięciem) i ścieżki plików (--name-only).

    Format git log prosi WYŁĄCZNIE o datę — bez wiadomości, autora, e-maila i hasha. Merge'e pomijamy
    (--no-merges), bo nie zmieniają plików po swojej stronie.
    """
    if args.input:
        return _read_json(args.input)
    if not args.repo:
        raise _kit.ConnectorError("podaj --repo ŚCIEŻKA (lokalne repozytorium git) albo --input")
    cmd = ["git", "-C", str(args.repo), "-c", "core.quotePath=false", "log", "--no-merges", "--no-renames",
           "--format=" + SEP + "%aI", "--name-only"]
    if args.author:
        cmd.append("--author=" + args.author)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
                           env={**os.environ, "LC_ALL": "C", "GIT_PAGER": "cat"})
    except (OSError, subprocess.TimeoutExpired) as e:
        raise _kit.ConnectorError(f"nie udało się uruchomić git ({type(e).__name__})")
    if r.returncode != 0:
        first = (r.stderr.strip().splitlines() or ["?"])[0]
        raise _kit.ConnectorError(f"git log zwrócił błąd: {first[:160]}")
    out = []
    for chunk in r.stdout.split(SEP)[1:]:
        lines = [x for x in chunk.splitlines() if x.strip()]
        if lines:
            out.append({"when": lines[0].strip(), "files": lines[1:]})
    return out


def top_group(files):
    """Najczęściej dotykany katalog najwyższego poziomu; remis → alfabetycznie pierwszy."""
    tops = Counter(f.split("/", 1)[0] if "/" in f else ROOT_GROUP for f in files)
    if not tops:
        return None
    best = max(tops.values())
    name = min(k for k, v in tops.items() if v == best)
    if len(name) > _kit.MAX_TEXT or _kit.privacy_hits(name):
        return OTHER_GROUP
    return name


def to_events(raw, args=None):
    """Commit → {when: czas autora, group: główny katalog, amount: liczba plików}. Bez item (brak treści)."""
    for r in raw:
        if not isinstance(r, dict):
            continue
        files = [f for f in (r.get("files") or []) if isinstance(f, str) and f.strip()]
        yield {"when": r.get("when"), "item": None, "group": top_group(files), "amount": len(files)}


def main(argv=None):
    return _kit.run(NAME, fetch, to_events, argv, add_args=add_args)


if __name__ == "__main__":
    sys.exit(main())
