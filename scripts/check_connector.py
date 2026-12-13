#!/usr/bin/env python3
"""Walidator konektora: connector.json + events.jsonl → werdykt (kontrakt: connectors/CONTRACT.md).

Użycie:
  python3 -I scripts/check_connector.py connectors/<NAZWA> [--events PLIK] [--allow-text] [--sample 5]

Sprawdza:
  1. connector.json — name (= katalog), version, tool, access (api|mcp|export|local), fields, privacy;
  2. każdą linię events.jsonl — JSON-obiekt, tylko klucze when/item/group/amount/source, `when` ISO 8601
     z przesunięciem, wszystkie klucze obecne (opcjonalne = null), typy, `source` = nazwa konektora,
     pola zadeklarowane w connector.json;
  3. prywatność — wzorce scripts/publish_guard.py (e-maile, telefony, ciągi ≥ 9 cyfr, tokeny) oraz URL-e,
     identyfikatory (hex ≥ 16, UUID) i wolny tekst > 120 znaków (chyba że --allow-text);
  4. silnik — Dowolne akta z connectors/STANDARD.mapping.json muszą dać niepuste `available`.

Nigdy nie wypisuje wartości z pliku (tylko numer linii, pole i rodzaj problemu). --sample N pokazuje
N zdarzeń zamaskowanych (pierwsza litera + długość) — do pokazania użytkownikowi.
Kod wyjścia: 0 = OK, 1 = NIE PRZESZŁO, 2 = zły argument.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CONNECTORS = REPO / "connectors"
STANDARD = CONNECTORS / "STANDARD.mapping.json"
META_KEYS = {"name", "version", "tool", "access", "fields", "privacy"}
MAX_REPORTED = 20


def _load(name, path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


kit = _load("wf_connector_kit", CONNECTORS / "_kit.py")
guard = _load("wf_publish_guard", REPO / "scripts" / "publish_guard.py")


def check_meta(d: Path) -> list[str]:
    p = Path(d) / "connector.json"
    if not p.is_file():
        return ["connector.json: brak pliku"]
    try:
        m = json.loads(p.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        return [f"connector.json: niepoprawny JSON ({e})"]
    if not isinstance(m, dict):
        return ["connector.json: musi być obiektem"]
    errs = [f"connector.json: brak klucza {k}" for k in sorted(META_KEYS - set(m))]
    errs += [f"connector.json: nieznany klucz {k}" for k in sorted(set(m) - META_KEYS)]
    if m.get("name") != Path(d).resolve().name or not kit.NAME_RE.match(str(m.get("name"))):
        errs.append("connector.json: name musi być równe nazwie katalogu (małe litery, cyfry, _)")
    for k in ("version", "tool"):
        if k in m and not (isinstance(m[k], str) and m[k].strip()):
            errs.append(f"connector.json: {k} musi być niepustym napisem")
    if "access" in m and m["access"] not in kit.ACCESS:
        errs.append(f"connector.json: access musi być jednym z: {', '.join(kit.ACCESS)}")
    f = m.get("fields")
    if "fields" in m and (not isinstance(f, list) or "when" not in f or set(f) - set(kit.FIELDS)):
        errs.append(f"connector.json: fields to lista z {', '.join(kit.FIELDS)} (when wymagane)")
    pr = m.get("privacy")
    if "privacy" in m and not (isinstance(pr, dict) and isinstance(pr.get("does_not_read"), list)
                               and pr["does_not_read"] and isinstance(pr.get("reads"), list)):
        errs.append("connector.json: privacy potrzebuje list reads i does_not_read (czego konektor NIE czyta)")
    return errs


def check_event(obj, name: str, declared: set, allow_text: bool) -> list[str]:
    """Błędy jednej linii — nazwy pól i rodzaje problemów, nigdy wartości."""
    if not isinstance(obj, dict):
        return ["linia nie jest obiektem JSON"]
    errs = [f"nieznany klucz „{k[:30]}” (dozwolone: {', '.join(sorted(kit.KEYS))})" for k in obj if k not in kit.KEYS]
    errs += [f"brak klucza {k} (opcjonalne pola zapisuj jako null)" for k in kit.FIELDS[1:] if k not in obj]
    if obj.get("when") is None:
        errs.append("brak pola when (wymagane)")
    elif not isinstance(obj["when"], str):
        errs.append("when: musi być napisem ISO 8601")
    else:
        try:
            kit.parse_when(obj["when"])
        except kit.ConnectorError:
            try:
                datetime.fromisoformat(obj["when"])
                errs.append("when: czas bez strefy — wymagane przesunięcie (Z, +01:00)")
            except ValueError:
                errs.append("when: to nie jest czas ISO 8601 z przesunięciem (bez strefy albo nieczytelny)")
    if obj.get("source") != name:
        errs.append(f"source: musi być równe nazwie konektora ({name})")
    for k in ("item", "group"):
        v = obj.get(k)
        if v is None:
            continue
        if not isinstance(v, str):
            errs.append(f"{k}: musi być napisem albo null")
            continue
        if len(v) > kit.MAX_TEXT and not (allow_text and k == "item"):
            errs.append(f"{k}: {len(v)} znaków (> {kit.MAX_TEXT}) — wolny tekst; tylko z --allow-text dla item")
        labels = set(kit.privacy_hits(v))
        labels |= {h.rsplit(": ", 1)[1] for h in guard.check_string(v, k)}
        if guard.URL_RE.search(v):
            labels.add("URL")
        for lab in sorted(labels):
            errs.append(f"{k}: {lab}")
    v = obj.get("amount")
    if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float))):
        errs.append("amount: musi być liczbą albo null")
    for k in kit.FIELDS:
        if obj.get(k) is not None and k not in declared:
            errs.append(f"{k}: pole niezadeklarowane w connector.json (fields)")
    return errs


def engine_available(events_path: Path) -> tuple[list[str], dict]:
    """Dowolne akta + STANDARD.mapping.json (bez zmian) → lista `available` i sumy."""
    ax = _load("any_extract", REPO / "adapters" / "any_file" / "extract.py")
    mapping = ax.load_mapping(STANDARD)
    rows, meta = ax.load_rows(events_path, mapping)
    recs, stats = ax.to_records(rows, mapping, ax._tz("Europe/Warsaw", "tz"))
    meta.update(stats)
    data = ax.aggregate(recs, mapping, "Europe/Warsaw", None, synthetic=False, meta=meta)
    return data["available"], data["totals"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Walidator konektora (schemat, prywatność, Dowolne akta)")
    ap.add_argument("connector", type=Path, help="katalog konektora, np. connectors/git_local")
    ap.add_argument("--events", type=Path, help="plik events.jsonl (domyślnie <katalog>/events.jsonl)")
    ap.add_argument("--allow-text", action="store_true", help="dopuść item dłuższy niż 120 znaków (opt-in)")
    ap.add_argument("--sample", type=int, default=0, metavar="N", help="pokaż N zamaskowanych zdarzeń")
    a = ap.parse_args(argv)
    d = a.connector
    if not d.is_dir():
        print(f"BŁĄD: nie ma katalogu konektora: {d}", file=sys.stderr)
        return 2
    events_path = a.events or d / "events.jsonl"
    if not events_path.is_file():
        print(f"BŁĄD: nie ma pliku zdarzeń {events_path} — uruchom konektor albo podaj --events PLIK",
              file=sys.stderr)
        return 2
    errors = list(check_meta(d))
    try:
        meta = json.loads((d / "connector.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = {}
    name = meta.get("name") or d.resolve().name
    declared = set(meta.get("fields") or kit.FIELDS) if isinstance(meta.get("fields"), list) else set(kit.FIELDS)

    events, bad_lines, kinds = [], set(), Counter()
    for no, line in enumerate(events_path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            errs = ["niepoprawny JSON"]
        else:
            errs = check_event(obj, name, declared, a.allow_text)
        if errs:
            bad_lines.add(no)
            for e in errs:
                kinds[e] += 1
                if len(errors) < MAX_REPORTED:
                    errors.append(f"linia {no}: {e}")
        else:
            events.append(obj)
    total = len(events) + len(bad_lines)
    if not total:
        errors.append("plik zdarzeń jest pusty")

    available, totals = [], {}
    if total and not bad_lines and not check_meta(d):
        try:
            available, totals = engine_available(events_path)
        except Exception as e:   # noqa: BLE001 — każdy błąd silnika to werdykt, nie wyjątek
            errors.append(f"Dowolne akta: {e}")
        else:
            if not available:
                errors.append("Dowolne akta: puste `available` — dane nic nie mówią")

    fields = [k for k in kit.FIELDS if any(e.get(k) is not None for e in events)]
    if errors:
        for e in errors:
            print(e)
        if len(errors) >= MAX_REPORTED:
            print(f"… (pokazano {MAX_REPORTED}); rodzaje problemów: "
                  + "; ".join(f"{k} ×{v}" for k, v in kinds.most_common(8)))
        print(f"NIE PRZESZŁO: {name} · {total} zdarzeń · {len(bad_lines)} złych linii · "
              f"{len(errors)} problemów (wartości nie są wypisywane)")
        return 1
    print(f"OK: {name} · {total} zdarzeń · {events[0]['when'][:10]} – {events[-1]['when'][:10]} · "
          f"pola: {', '.join(fields)} · grup: {totals.get('groups', 0)} · "
          f"{len(available)} sekcji Dowolnych akt ({', '.join(available[:6])}{'…' if len(available) > 6 else ''})")
    if a.sample:
        print(f"Próbka ({min(a.sample, len(events))}, zamaskowana):")
        print("\n".join(kit.sample_lines(events, a.sample)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
