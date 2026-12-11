#!/usr/bin/env python3
"""Strukturalny strażnik publikacji — reguły dla każdego JSON-a z showcase/ i dla całego dist/.

Nie zna żadnych prawdziwych danych; sprawdza tylko KSZTAŁT tego, co nie może wyciec:
  * linki do filmów (watch?v=, youtu.be, /shorts/);
  * jakiekolwiek URL-e w JSON — wyjątek: klucz `url` == https://www.youtube.com/channel/UC + 22 znaki;
  * ciągi ≥ 9 cyfr (ID czatów, telefony) i numery w stylu +48 600 123 456 — tylko w napisach;
  * tunele Cloudflare (trycloud…), ścieżki w katalogu opt, adresy e-mail, tokeny (gho_/ghp_…, sk-…, xox?-…);
  * opcjonalnie: nazwy z listy wykluczeń (np. showcase/youtube_exclude.txt — plik lokalny, poza gitem).

Użycie:  python3 scripts/publish_guard.py PLIK_LUB_KATALOG… [--exclude-list showcase/youtube_exclude.txt]
Kod wyjścia 1 i lista naruszeń, gdy cokolwiek się znajdzie.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

CHANNEL_URL_RE = re.compile(r"^https://www\.youtube\.com/channel/UC[A-Za-z0-9_-]{22}$")
VIDEO_RE = re.compile(r"watch\?v=|youtu\.be|/shorts/", re.I)
URL_RE = re.compile(r"https?://|www\.|youtube\.com/", re.I)
COMMON = [
    ("długi ciąg cyfr", re.compile(r"(?<!\d)\d{9,}(?!\d)")),
    ("numer telefonu", re.compile(r"\+\d{2}[ -]?\d{3}[ -]?\d{3}[ -]?\d{3}")),
    ("tunel cloudflare", re.compile(r"trycloud" r"flare", re.I)),   # sklejane: plik nie zawiera frazy
    ("ścieżka systemowa", re.compile(r"/op" r"t/")),
    ("adres e-mail", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")),
    ("token", re.compile(r"\bgh[opsur]_[A-Za-z0-9]{8,}|\bsk-[A-Za-z0-9_-]{12,}|\bxox[abposr]-")),
]
TEXT_SUFFIXES = {".html", ".css", ".js", ".txt", ".md", ".svg", ".xml"}


def load_exclude(path: Path | None) -> list[str]:
    if not path or not Path(path).is_file():
        return []
    out = []
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.append(line)
    return out


def check_string(s: str, where: str, excluded=(), ci: bool = True) -> list[str]:
    hits = []
    if VIDEO_RE.search(s):
        hits.append(f"{where}: link do filmu")
    for label, rx in COMMON:
        if rx.search(s):
            hits.append(f"{where}: {label}")
    low = s.lower() if ci else s
    for name in excluded:
        if (name.lower() if ci else name) in low:
            hits.append(f"{where}: wykluczona nazwa [{name[:2]}…{len(name)} znaków]")
    return hits


def check_json(obj, where: str = "$", excluded=()) -> list[str]:
    """Rekurencyjnie: każdy napis (klucze też). URL dozwolony wyłącznie jako `url` strony kanału."""
    hits = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{where}.{k}"
            hits += check_string(str(k), p + "(klucz)", excluded)
            if k == "url":
                if not (isinstance(v, str) and CHANNEL_URL_RE.fullmatch(v)):
                    hits.append(f"{p}: niedozwolony url")
                continue
            hits += check_json(v, p, excluded)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            hits += check_json(v, f"{where}[{i}]", excluded)
    elif isinstance(obj, str):
        hits += check_string(obj, where, excluded)
        if URL_RE.search(obj):
            hits.append(f"{where}: URL w napisie")
    return hits


def check_text(text: str, where: str, excluded=()) -> list[str]:
    """Pliki stron (HTML/CSS/JS): te same wzorce poza regułą URL (instrukcje mają np. 127.0.0.1)."""
    return check_string(text, where, excluded, ci=False)   # kod stron: bez wielkości liter = fałszywe alarmy


def check_path(path: Path, excluded=()) -> list[str]:
    path = Path(path)
    files = sorted(p for p in path.rglob("*") if p.is_file()) if path.is_dir() else [path]
    hits = []
    for f in files:
        rel = str(f.relative_to(path)) if path.is_dir() else f.name
        if f.suffix == ".json":
            try:
                obj = json.loads(f.read_text(encoding="utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as e:
                hits.append(f"{rel}: niepoprawny JSON ({e})")
                continue
            hits += check_json(obj, rel, excluded)
        elif f.suffix in TEXT_SUFFIXES:
            hits += check_text(f.read_text(encoding="utf-8", errors="replace"), rel, excluded)
    return hits


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Strażnik publikacji (struktura, nie treść)")
    ap.add_argument("paths", nargs="+", type=Path)
    ap.add_argument("--exclude-list", type=Path, action="append", default=[],
                    help="plik z nazwami, które nie mogą się pojawić (można powtórzyć)")
    a = ap.parse_args(argv)
    excluded = [n for p in a.exclude_list for n in load_exclude(p)]
    hits = [h for p in a.paths for h in check_path(p, excluded)]
    for h in hits:
        print(h)
    print(f"publish_guard: {len(hits)} naruszeń", file=sys.stderr)
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
