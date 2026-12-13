#!/usr/bin/env python3
"""Connector Kit — wspólne narzędzia każdego konektora (kontrakt: connectors/CONTRACT.md).

Konektor robi dwie rzeczy: `fetch(args)` pobiera surowe rekordy z narzędzia (API, MCP, eksport,
dane lokalne), a `to_events(raw)` zamienia je na słowniki z polami when/item/group/amount. Resztę
robi ten moduł: `normalize()` pilnuje schematu i prywatności (fail-closed), `run()` daje wspólne CLI
(--out, --since, --until, --dry-run, --keep-item-text) i zapisuje `events.jsonl`.

Tylko biblioteka standardowa. Import z konektora:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent)); import _kit
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import math
import os
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

FIELDS = ("when", "item", "group", "amount")
KEYS = frozenset(FIELDS) | {"source"}
ACCESS = ("api", "mcp", "export", "local")
NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
MAX_TEXT = 120          # item/group dłuższe niż to = wolny tekst (notatka, treść), nie metadane

# Te same kształty, które zatrzymuje scripts/publish_guard.py, plus identyfikatory.
PRIVACY_PATTERNS = [
    ("URL", re.compile(r"https?://|www\.|\b[a-z0-9-]+\.(?:com|org|net|io|pl|dev|app)/\S", re.I)),
    ("adres e-mail", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")),
    ("numer telefonu", re.compile(r"\+\d{2}[ -]?\d{3}[ -]?\d{3}[ -]?\d{3}")),
    ("długi ciąg cyfr", re.compile(r"(?<!\d)\d{9,}(?!\d)")),
    ("token", re.compile(r"\bgh[opsur]_[A-Za-z0-9]{8,}|\bsk-[A-Za-z0-9_-]{12,}|\bxox[abposr]-"
                         r"|(?=[A-Za-z0-9_-]{32,})(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])\b[A-Za-z0-9_-]{32,}\b")),
    ("identyfikator", re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
                                 r"|\b[0-9a-f]{16,}\b", re.I)),
]


class ConnectorError(ValueError):
    pass


def privacy_hits(text: str) -> list[str]:
    """Etykiety wzorców, które pasują do napisu (bez samej wartości — tej nie wolno wypisywać)."""
    return [label for label, rx in PRIVACY_PATTERNS if rx.search(text)]


def from_unix(ts: float) -> datetime:
    """Unix (sekundy; milisekundy, gdy > 1e11) → datetime z UTC."""
    ts = float(ts)
    if ts > 1e11:
        ts /= 1000
    return datetime.fromtimestamp(ts, tz=timezone.utc)


def number(v):
    """Liczba z rekordu źródła (int/float/napis „12,5”) → float albo None; śmieci → None, nie wyjątek."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else None
    try:
        x = float(str(v).strip().replace(",", "."))
    except ValueError:
        return None
    return x if math.isfinite(x) else None


def parse_when(v) -> datetime:
    """ISO 8601 z przesunięciem (Z, +01:00) albo datetime ze strefą. Czas naiwny = błąd."""
    if isinstance(v, datetime):
        dt = v
    elif isinstance(v, str) and v.strip():
        s = v.strip()
        if not re.match(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}", s):
            raise ConnectorError("when: sama data, bez godziny i strefy — podaj czas z przesunięciem "
                                 "(np. 2026-03-01T07:15:00+01:00)"
                                 if re.match(r"^\d{4}-\d{2}-\d{2}$", s) else
                                 "when: to nie jest czas ISO 8601 (np. 2026-03-01T07:15:00+01:00)")
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00") if s.endswith("Z") else s)
        except ValueError:
            raise ConnectorError("when: to nie jest czas ISO 8601 (np. 2026-03-01T07:15:00+01:00)")
    else:
        raise ConnectorError("when: brak pola when albo zły typ (napis ISO 8601 / datetime)")
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ConnectorError("when: czas bez strefy — dodaj przesunięcie (Z, +01:00) albo tzinfo")
    return dt


def _text(v, field, keep_text):
    if v is None:
        return None
    if not isinstance(v, str):
        raise ConnectorError(f"{field}: musi być napisem albo null")
    v = re.sub(r"\s+", " ", v).strip()
    if not v:
        return None
    if len(v) > MAX_TEXT:      # także z --keep-item-text: konektor zbiera metadane, nie treści
        raise ConnectorError(f"{field}: {len(v)} znaków — powyżej {MAX_TEXT} to wolny tekst, nie metadane")
    hits = privacy_hits(v)
    if hits:
        raise ConnectorError(f"{field}: {', '.join(hits)} — tego nie zapisujemy")
    return v


class Masker:
    """Stabilna maska pozycji w obrębie jednego uruchomienia: ten sam tekst → to samo „poz-xxxxxxxx”.

    Sól jest losowa dla każdego procesu, więc maski nie da się odwrócić słownikiem ani porównać między
    przebiegami; powtórki i rytuały w Dowolnych aktach nadal działają.
    """

    def __init__(self, salt: bytes | None = None):
        self.salt = salt if salt is not None else os.urandom(16)

    def __call__(self, text: str) -> str:
        return "poz-" + hmac.new(self.salt, text.casefold().encode("utf-8"), hashlib.sha256).hexdigest()[:8]


_DEFAULT_MASK = Masker()


def normalize(raw: dict, source: str, *, mask: Masker | None = None, keep_text: bool = False) -> dict:
    """Surowe pola konektora → zdarzenie zgodne z kontraktem. Każde naruszenie → ConnectorError.

    raw: {"when": ..., opcjonalnie "item", "group", "amount"}; inne klucze są błędem (konektor ma
    jawnie wybrać metadane, a nie przepychać całe rekordy). `item` jest maskowany, chyba że keep_text.
    """
    if not isinstance(source, str) or not NAME_RE.match(source):
        raise ConnectorError("source: nazwa konektora — małe litery, cyfry, _ (np. git_local)")
    if not isinstance(raw, dict):
        raise ConnectorError("zdarzenie musi być słownikiem")
    extra = sorted(set(raw) - set(FIELDS))
    if extra:
        raise ConnectorError(f"nieznane pola: {', '.join(extra)} (dozwolone: {', '.join(FIELDS)})")
    if raw.get("when") is None:
        raise ConnectorError("when: brak pola when (wymagane)")
    dt = parse_when(raw["when"])
    item = _text(raw.get("item"), "item", keep_text)
    if item is not None and not keep_text:
        item = (mask or _DEFAULT_MASK)(item)
    group = _text(raw.get("group"), "group", False)
    amount = raw.get("amount")
    if amount is not None:
        if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not math.isfinite(amount):
            raise ConnectorError("amount: musi być liczbą (int/float) albo null")
    return {"when": dt.isoformat(timespec="seconds"), "item": item, "group": group, "amount": amount,
            "source": source}


def parse_day(s: str | None) -> date | None:
    if not s:
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        raise ConnectorError(f"data „{s}”: użyj RRRR-MM-DD")


def in_window(event: dict, since: date | None, until: date | None) -> bool:
    """Data zdarzenia (w jego własnej strefie) w [since, until], obie granice włącznie."""
    d = datetime.fromisoformat(event["when"]).date()
    return (since is None or d >= since) and (until is None or d <= until)


def _sort_key(e):
    return datetime.fromisoformat(e["when"]).timestamp()


def write_events(path, events) -> int:
    """Zapis JSONL (posortowany po czasie). Zwraca liczbę zdarzeń."""
    events = sorted(events, key=_sort_key)
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in events), encoding="utf-8")
    return len(events)


def masked(v) -> str:
    """Do podglądu w czacie: pierwsza litera + długość, nigdy pełna wartość."""
    if v is None:
        return "—"
    s = str(v)
    return f"{s[:1]}*** ({len(s)} znaków)"


def sample_lines(events, n=5) -> list[str]:
    return [f"  {e['when']} · item {masked(e.get('item'))} · group {masked(e.get('group'))} · amount "
            f"{e.get('amount') if e.get('amount') is not None else '—'}" for e in events[:n]]


def base_parser(description: str) -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=description)
    ap.add_argument("--out", default="events.jsonl", help="plik wyjściowy JSONL (domyślnie events.jsonl)")
    ap.add_argument("--since", help="od dnia RRRR-MM-DD (włącznie)")
    ap.add_argument("--until", help="do dnia RRRR-MM-DD (włącznie)")
    ap.add_argument("--dry-run", action="store_true", help="tylko policz i pokaż zamaskowaną próbkę; nic nie zapisuj")
    ap.add_argument("--keep-item-text", action="store_true",
                    help="zapisz tekst pozycji zamiast maski (tylko na wyraźną prośbę użytkownika)")
    return ap


def run(name: str, fetch, to_events, argv=None, add_args=None, description=None) -> int:
    """Wspólne CLI: argumenty → fetch → to_events → normalize → okno dat → zapis albo dry-run."""
    ap = base_parser(description or f"Konektor {name} → events.jsonl (connectors/CONTRACT.md)")
    if add_args:
        add_args(ap)
    a = ap.parse_args(argv)
    try:
        since, until = parse_day(a.since), parse_day(a.until)
        mask = Masker()
        events, bad = [], 0
        for i, raw in enumerate(to_events(fetch(a), a)):
            try:
                e = normalize(raw, name, mask=mask, keep_text=a.keep_item_text)
            except ConnectorError as err:
                bad += 1
                if bad <= 5:
                    print(f"pominięte zdarzenie nr {i + 1}: {err}", file=sys.stderr)
                continue
            if in_window(e, since, until):
                events.append(e)
    except ConnectorError as err:
        print(f"BŁĄD: {err}", file=sys.stderr)
        return 2
    events.sort(key=_sort_key)
    if bad:
        print(f"pominięto {bad} zdarzeń niezgodnych z kontraktem", file=sys.stderr)
    if a.dry_run:
        print(f"dry-run: {len(events)} zdarzeń, nic nie zapisano. Próbka (zamaskowana):")
        print("\n".join(sample_lines(events)))
        return 0
    if not events:
        print("BŁĄD: brak zdarzeń do zapisania (sprawdź --since/--until i źródło).", file=sys.stderr)
        return 1
    n = write_events(a.out, events)
    print(f"{a.out}: {n} zdarzeń · {events[0]['when'][:10]} – {events[-1]['when'][:10]}")
    return 0
