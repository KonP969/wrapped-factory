#!/usr/bin/env python3
"""Strukturalny strażnik publikacji — reguły dla każdego JSON-a z showcase/ i dla całego dist/.

Nie zna żadnych prawdziwych danych; sprawdza tylko KSZTAŁT tego, co nie może wyciec:
  * linki do filmów (watch?v=, youtu.be, /shorts/);
  * jakiekolwiek URL-e w JSON — wyjątki wyłącznie pod kluczem `url`:
    https://www.youtube.com/channel/UC + 22 znaki (strona kanału) albo
    https://github.com/<login>/<repo> (publiczne repo; gdy JSON ma `kind: github` i `user`,
    login w adresie musi być dokładnie tym użytkownikiem); JSON z `kind: any_file` (Dowolne akta)
    nie może mieć ŻADNEGO klucza `url`;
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
GITHUB_REPO_URL_RE = re.compile(r"^https://github\.com/([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/[A-Za-z0-9._-]{1,100}$")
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
NO_URLS = object()   # znacznik: JSON z `kind: any_file` nie może mieć żadnego klucza `url`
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
    for i, name in enumerate(excluded, 1):
        if (name.lower() if ci else name) in low:            # raport bez treści prywatnej listy
            hits.append(f"{where}: wykluczona nazwa [nr {i} z listy, {len(name)} znaków]")
    return hits


def allowed_url(v, gh_user: str | None = None) -> bool:
    """`url` może być tylko stroną kanału YouTube albo https://github.com/<login>/<repo>."""
    if not isinstance(v, str):
        return False
    if CHANNEL_URL_RE.fullmatch(v):
        return True
    m = GITHUB_REPO_URL_RE.fullmatch(v)
    return bool(m) and (gh_user is None or m.group(1).lower() == gh_user.lower())


def check_json(obj, where: str = "$", excluded=(), gh_user: str | None = None, _root: bool = True) -> list[str]:
    """Rekurencyjnie: każdy napis (klucze też). URL dozwolony wyłącznie pod kluczem `url` (allowed_url)."""
    hits = []
    if _root:                                            # korzeń: JSON GitHub Wrapped zna swojego użytkownika
        if isinstance(obj, dict) and obj.get("kind") == "github" and isinstance(obj.get("user"), str):
            gh_user = obj["user"]
        if isinstance(obj, dict) and obj.get("kind") == "any_file":
            gh_user = NO_URLS                            # „Dowolne akta”: żadnych URL-i, nawet pod `url`
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{where}.{k}"
            hits += check_string(str(k), p + "(klucz)", excluded)
            if k == "url":
                if gh_user is NO_URLS or not allowed_url(v, gh_user):
                    hits.append(f"{p}: niedozwolony url")
                elif GITHUB_REPO_URL_RE.fullmatch(v):    # nazwa repo w adresie też podlega wykluczeniom
                    hits += [h for h in check_string(v.rsplit("/", 1)[1], p, excluded) if "wykluczona" in h]
                continue
            hits += check_json(v, p, excluded, gh_user, False)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            hits += check_json(v, f"{where}[{i}]", excluded, gh_user, False)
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
