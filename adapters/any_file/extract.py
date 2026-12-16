#!/usr/bin/env python3
"""Dowolne akta — uniwersalny ekstraktor: CSV / TSV / JSON / JSONL + mapowanie → Wrapped data.json.

Użycie (wrapped-factory):
  python3 -I adapters/any_file/extract.py --input eksport.csv --mapping mapowanie.json --out data.json \\
      [--year 2026] [--tz Europe/Warsaw] [--synthetic] [--exclude-values wykluczenia.txt]

Zamiast jednego adaptera na aplikację: prawie każde narzędzie umie wyeksportować CSV albo JSON, a krótki
plik mapowania mówi, która kolumna to „kiedy”, „co”, „w jakiej sprawie” i „ile”. Schemat mapowania
opisuje adapters/any_file/MAPPING.md (tam też wszystkie progi i reguły poniżej).

Wejście (`load_rows`): format po rozszerzeniu (.csv, .tsv/.tab, .json, .jsonl/.ndjson), a przy innym —
po treści. CSV: UTF-8 (BOM tolerowany), awaryjnie cp1250 (polski Excel); separator z mapowania
(`delimiter`) albo wykryty przez csv.Sniffer spośród , ; TAB |. JSON: tablica obiektów albo obiekt
z tablicą pod kropkowaną ścieżką `records_path`. Limity: MAX_BYTES (50 MB) i MAX_ROWS (500 000).

Czas (`parse_when`): `when_format` (strptime) albo automatycznie: ISO 8601, sama data RRRR-MM-DD,
RRRRMMDD, DD.MM.RRRR [GG:MM[:SS]], unix w sekundach lub milisekundach. Czas z przesunięciem (Z, +01:00)
i unix → przeliczane do --tz. Czas NAIWNY (bez strefy) → strefa `tz_of_input`, a bez niej — czas
lokalny --tz (tak eksportuje większość arkuszy). Same daty nie są przesuwane. Jeśli KAŻDY rekord
z godziną ma 00:00:00, plik traktujemy jako „tylko daty” (arkusze zapisują daty jako północ).
Zegar godzin pojawia się, gdy ≥ 50% rekordów okna ma prawdziwą godzinę.

Prywatność (domyślnie wszystko ukryte, opt-in w mapowaniu): tekst pozycji (`item`) NIGDY nie trafia do
wyniku — pozycje są zastępowane etykietami „Pozycja nr N” — a nazwy grup etykietami „Sprawa nr N”
(ranking częstości; bez quizu), więc powtórki, rytuały i rankingi zostają jako struktura.
Prawdziwe nazwy tylko po jawnym `privacy.publish_groups: true` / `privacy.publish_items: true`.
Z każdej nazwy usuwane są URL-e, e-maile, ciągi ≥ 9 cyfr i numery telefonów; `assert_clean`
zatrzymuje zapis, gdyby cokolwiek takiego przeciekło. Żadnych surowych wierszy ani nazw kolumn w wyniku.
"""
import argparse
import csv
import io
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

SCHEMA_VERSION = 1
MAX_BYTES = 50 * 1024 * 1024
MAX_ROWS = 500_000
MARKER_NAME = "HERMES-SYNTHETIC-FIXTURE.txt"

MAPPING_KEYS = {"title", "subject", "fields", "amount_unit", "when_format", "tz_of_input", "filters",
                "privacy", "records_path", "delimiter"}
FIELD_KEYS = {"when", "item", "group", "amount"}
SUBJECT_KEYS = {"one", "few", "many"}
PRIVACY_KEYS = {"publish_items", "publish_groups"}
FILTER_OPS = {"in", "not_in"}
DEFAULT_SUBJECT = {"one": "wpis", "few": "wpisy", "many": "wpisów"}

MONTHS_SHORT = ["sty", "lut", "mar", "kwi", "maj", "cze", "lip", "sie", "wrz", "paź", "lis", "gru"]
MONTHS_GEN = ["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca", "sierpnia",
              "września", "października", "listopada", "grudnia"]
MONTHS_NOM = ["styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec", "lipiec", "sierpień",
              "wrzesień", "październik", "listopad", "grudzień"]
WEEKDAYS = ["pon", "wt", "śr", "czw", "pt", "sob", "nd"]
WEEKDAYS_FULL = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"]
NIGHT_HOURS = range(0, 5)     # 00:00–04:59 czasu lokalnego
CLOCK_MIN_SHARE = 0.5         # zegar tylko, gdy ≥ 50% rekordów okna ma godzinę
RITUAL_SHARE = 0.60           # rytuał: jedna pozycja to ≥ 60% rekordów swojej grupy…
RITUAL_MIN = 20               # …i ma ≥ 20 rekordów w oknie
TOP_N = 10


class InputError(Exception):
    pass


# ---------------------------------------------------------------- tekst i prywatność

URL_RE = re.compile(r"(?:https?://|www\.)\S+|\S*(?:youtu\.be|watch\?v=|/shorts/|youtube\.com/)\S*", re.I)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"\+\d{2}[ -]?\d{3}[ -]?\d{3}[ -]?\d{3}")
LONGNUM_RE = re.compile(r"\d{9,}")
TOKEN_RE = re.compile(r"\bgh[opsur]_[A-Za-z0-9]{8,}|\bsk-[A-Za-z0-9_-]{12,}|\bxox[abposr]-\S*")
RISKY_RE = re.compile(r"https?:|www\.|youtube\.com|youtu\.be|watch\?v=|/shorts/|(?<!\d)\d{9,}(?!\d)"
                      r"|\+\d{2}[ -]?\d{3}[ -]?\d{3}[ -]?\d{3}|trycloud" r"flare|/op" r"t/"
                      r"|[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"
                      r"|\bgh[opsur]_[A-Za-z0-9]{8,}|\bsk-[A-Za-z0-9_-]{12,}|\bxox[abposr]-", re.I)


def clean_text(s, limit=60):
    """Nazwa do wyniku: bez URL-i, e-maili, telefonów, długich numerów, tokenów; None, gdy nic nie zostaje."""
    if s is None:
        return None
    s = str(s)
    for rx in (URL_RE, EMAIL_RE, PHONE_RE, TOKEN_RE, LONGNUM_RE):
        s = rx.sub(" ", s)
    s = re.sub(r"\s+", " ", s).strip(" -–—|·,;:")
    if len(s) > limit:
        s = s[: limit - 1].rstrip() + "…"
    if not s or RISKY_RE.search(s):
        return None
    return s


def assert_clean(obj, path="$"):
    """Fail-closed: w wyniku tego adaptera nie ma prawa być żadnego URL-a (ani klucza `url`)."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "url":
                raise ValueError(f"Niedozwolony klucz url w wyniku: {path}")
            assert_clean(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            assert_clean(v, f"{path}[{i}]")
    elif isinstance(obj, str) and RISKY_RE.search(obj):
        raise ValueError(f"Niedozwolony napis (URL/e-mail/numer) w wyniku: {path}")


def plural(n, subject):
    """Polska forma rzeczownika: 1 → one, 2–4 (poza 12–14) → few, reszta → many."""
    n = abs(int(n))
    if n == 1:
        return subject["one"]
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return subject["few"]
    return subject["many"]


# ---------------------------------------------------------------- mapowanie

def _unknown(keys, allowed, where):
    bad = sorted(set(keys) - allowed)
    if bad:
        raise InputError(f"Mapowanie: nieznane klucze w {where}: {', '.join(bad)} "
                         f"(dozwolone: {', '.join(sorted(allowed))}).")


def _name(v, where):
    if not isinstance(v, str) or not v.strip():
        raise InputError(f"Mapowanie: {where} musi być niepustą nazwą kolumny.")
    return v.strip()


def _tz(name, where):
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        raise InputError(f"{where}: nieznana strefa czasowa „{name}” (np. Europe/Warsaw, UTC).")


def load_mapping(src):
    """Ścieżka albo dict → znormalizowane mapowanie. Nieznane klucze i złe typy → InputError."""
    if isinstance(src, dict):
        m = src
    else:
        p = Path(src)
        if not p.is_file():
            raise InputError(f"Nie ma pliku mapowania: {p}")
        try:
            m = json.loads(p.read_text(encoding="utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            raise InputError(f"Mapowanie {p.name}: to nie jest poprawny JSON ({e}).")
    if not isinstance(m, dict):
        raise InputError("Mapowanie musi być obiektem JSON.")
    _unknown(m, MAPPING_KEYS, "mapowaniu")
    fields = m.get("fields")
    if not isinstance(fields, dict):
        raise InputError("Mapowanie: brak obiektu „fields” (wymagane co najmniej fields.when).")
    _unknown(fields, FIELD_KEYS, "fields")
    if "when" not in fields:
        raise InputError("Mapowanie: pole fields.when (kolumna z datą) jest wymagane.")
    when = fields["when"]
    when = [when] if isinstance(when, str) else when
    if not isinstance(when, list) or not 1 <= len(when) <= 3:
        raise InputError("Mapowanie: fields.when to nazwa kolumny albo lista 1–3 kolumn (np. [\"data\", \"godzina\"]).")
    out = {"fields": {"when": [_name(w, "fields.when") for w in when]}}
    for k in ("item", "group", "amount"):
        if fields.get(k) is not None:
            out["fields"][k] = _name(fields[k], f"fields.{k}")

    subject = m.get("subject", DEFAULT_SUBJECT)
    if not isinstance(subject, dict):
        raise InputError("Mapowanie: subject to obiekt {\"one\": …, \"few\": …, \"many\": …}.")
    _unknown(subject, SUBJECT_KEYS, "subject")
    if set(subject) != SUBJECT_KEYS or not all(isinstance(v, str) and v.strip() for v in subject.values()):
        raise InputError("Mapowanie: subject potrzebuje trzech form: one (1 zadanie), few (2–4 zadania), "
                         "many (5+ zadań).")
    out["subject"] = {k: clean_text(v, 30) or DEFAULT_SUBJECT[k] for k, v in subject.items()}
    title = m.get("title", "Dowolne akta")
    if not isinstance(title, str):
        raise InputError("Mapowanie: title musi być napisem.")
    out["title"] = clean_text(title, 60) or "Dowolne akta"

    unit = m.get("amount_unit")
    if unit is not None and not isinstance(unit, str):
        raise InputError("Mapowanie: amount_unit to krótki napis, np. \"min\" albo \"km\".")
    out["amount_unit"] = clean_text(unit, 12) if unit and "amount" in out["fields"] else None
    fmt = m.get("when_format")
    if fmt is not None and (not isinstance(fmt, str) or "%" not in fmt):
        raise InputError("Mapowanie: when_format to wzorzec strptime, np. \"%d.%m.%Y %H:%M\".")
    out["when_format"] = fmt
    out["tz_of_input"] = _tz(m["tz_of_input"], "Mapowanie tz_of_input") if m.get("tz_of_input") else None
    rp = m.get("records_path")
    if rp is not None and (not isinstance(rp, str) or not rp.strip()):
        raise InputError("Mapowanie: records_path to kropkowana ścieżka, np. \"data.results\".")
    out["records_path"] = rp.strip() if rp else None
    dl = m.get("delimiter")
    if dl is not None and (not isinstance(dl, str) or len(dl.replace("\\t", "\t")) != 1):
        raise InputError("Mapowanie: delimiter to jeden znak, np. \";\" albo \"\\t\".")
    out["delimiter"] = dl.replace("\\t", "\t") if dl else None

    filters = m.get("filters", [])
    if not isinstance(filters, list):
        raise InputError("Mapowanie: filters to lista, np. [{\"field\": \"status\", \"in\": [\"Done\"]}].")
    out["filters"] = []
    for i, f in enumerate(filters):
        if not isinstance(f, dict):
            raise InputError(f"Mapowanie: filters[{i}] musi być obiektem.")
        _unknown(f, {"field"} | FILTER_OPS, f"filters[{i}]")
        ops = [o for o in FILTER_OPS if o in f]
        if len(ops) != 1 or not isinstance(f[ops[0]], list) or not f[ops[0]]:
            raise InputError(f"Mapowanie: filters[{i}] potrzebuje „field” i dokładnie jednego z: in / not_in "
                             "(niepusta lista wartości).")
        out["filters"].append((_name(f.get("field"), f"filters[{i}].field"), ops[0],
                               {str(v).strip() for v in f[ops[0]]}))

    priv = m.get("privacy", {})
    if not isinstance(priv, dict):
        raise InputError("Mapowanie: privacy to obiekt, np. {\"publish_items\": false}.")
    _unknown(priv, PRIVACY_KEYS, "privacy")
    for k, v in priv.items():
        if not isinstance(v, bool):
            raise InputError(f"Mapowanie: privacy.{k} to true albo false.")
    out["publish_items"] = priv.get("publish_items", False)
    out["publish_groups"] = priv.get("publish_groups", False)     # grupy to często ludzie/klienci — opt-in
    return out


# ---------------------------------------------------------------- wejście

MISSING = object()


def get_path(rec, path):
    """Kolumna CSV / klucz JSON; dla JSON także kropkowana ścieżka (liczby = indeksy list)."""
    if path in rec:
        return rec[path]
    cur = rec
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return MISSING
    return cur


def scalar(v):
    """Wartość pola → napis albo None. Lista (np. relacja) → pierwsza niepusta wartość."""
    if v is MISSING or v is None or isinstance(v, dict):
        return None
    if isinstance(v, list):
        for x in v:
            s = scalar(x)
            if s:
                return s
        return None
    if isinstance(v, bool):
        return "true" if v else "false"
    s = str(v).strip()
    return s or None


def _decode(raw, label, allow_cp1250=True):
    try:
        return raw.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        if not allow_cp1250:
            raise InputError(f"{label}: plik nie jest w UTF-8.")
        return raw.decode("cp1250", errors="replace"), "cp1250"


def detect_format(path, text):
    ext = path.suffix.lower()
    known = {".csv": "csv", ".tsv": "tsv", ".tab": "tsv", ".json": "json", ".jsonl": "jsonl", ".ndjson": "jsonl"}
    if ext in known:
        return known[ext]
    head = text.lstrip()[:1]
    if head == "[":
        return "json"
    if head == "{":
        try:
            json.loads(text)
            return "json"
        except json.JSONDecodeError:
            return "jsonl"
    return "csv"


def _rows_csv(text, fmt, mapping, max_rows):
    delim = mapping.get("delimiter") or ("\t" if fmt == "tsv" else None)
    if delim is None:
        try:
            delim = csv.Sniffer().sniff(text[:65536], delimiters=",;\t|").delimiter
        except csv.Error:
            delim = ","
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delim)
    header = next(reader, None)
    if not header or not any(h.strip() for h in header):
        raise InputError("Plik CSV nie ma wiersza nagłówka z nazwami kolumn.")
    header = [h.strip().lstrip("\ufeff") for h in header]
    rows = []
    for vals in reader:
        if not any(v.strip() for v in vals):
            continue
        if len(rows) >= max_rows:
            raise InputError(f"Za dużo wierszy: limit to {max_rows:,} wierszy. ".replace(",", " ")
                             + "Wytnij zakres dat (np. ostatnie 3 lata) i spróbuj ponownie.")
        rows.append(dict(zip(header, vals)))
    return rows, {"delimiter": delim, "columns": header}


def _rows_json(text, fmt, mapping, max_rows, label):
    if fmt == "jsonl":
        data = []
        for i, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            if len(data) >= max_rows:
                raise InputError(f"Za dużo wierszy: limit to {max_rows:,} wierszy. ".replace(",", " ")
                                 + "Wytnij zakres dat i spróbuj ponownie.")
            try:
                data.append(json.loads(line))
            except json.JSONDecodeError as e:
                raise InputError(f"{label}: wiersz {i} nie jest poprawnym JSON-em ({e.msg}).")
    else:
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise InputError(f"{label}: to nie jest poprawny JSON ({e}).")
        rp = mapping.get("records_path")
        if rp:
            cur = get_path(data, rp) if isinstance(data, dict) else MISSING
            if not isinstance(cur, list):
                raise InputError(f"{label}: pod records_path „{rp}” nie ma listy rekordów.")
            data = cur
        elif isinstance(data, dict):
            cands = [k for k, v in data.items() if isinstance(v, list) and v and isinstance(v[0], dict)]
            raise InputError(f"{label}: plik to obiekt JSON — wskaż w mapowaniu records_path"
                             + (f" (kandydaci: {', '.join(cands)})." if cands else "."))
        if not isinstance(data, list):
            raise InputError(f"{label}: oczekiwano tablicy rekordów JSON.")
        if len(data) > max_rows:
            raise InputError(f"Za dużo wierszy: {len(data):,} przy limicie {max_rows:,} wierszy. ".replace(",", " ")
                             + "Wytnij zakres dat i spróbuj ponownie.")
    rows = [r for r in data if isinstance(r, dict)]
    return rows, {"delimiter": None, "skipped_not_object": len(data) - len(rows)}


def load_rows(path, mapping, max_bytes=MAX_BYTES, max_rows=MAX_ROWS):
    """Plik → (lista wierszy jako dict, meta). Sprawdza limity i istnienie zmapowanych kolumn."""
    p = Path(path)
    if not p.is_file():
        raise InputError(f"Nie ma pliku: {p}")
    size = p.stat().st_size
    if size > max_bytes:
        raise InputError(f"Plik ma {size / 1048576:.1f} MB — limit to {max_bytes / 1048576:g} MB. "
                         "Wytnij zakres dat albo zbędne kolumny i spróbuj ponownie.")
    raw = p.read_bytes()
    text, enc = _decode(raw, p.name)
    fmt = detect_format(p, text)
    if fmt in ("json", "jsonl") and enc != "utf-8":
        raise InputError(f"{p.name}: plik JSON musi być w UTF-8.")
    if fmt in ("csv", "tsv"):
        rows, meta = _rows_csv(text, fmt, mapping, max_rows)
    else:
        rows, meta = _rows_json(text, fmt, mapping, max_rows, p.name)
    if not rows:
        raise InputError(f"{p.name}: nie ma żadnych rekordów.")
    meta.update(format=fmt, encoding=enc, rows=len(rows))
    f = mapping["fields"]
    needed = [("fields.when", w) for w in f["when"]] + [(f"fields.{k}", f[k]) for k in ("item", "group", "amount")
                                                         if k in f]
    needed += [("filters", flt[0]) for flt in mapping["filters"]]
    cols = meta.get("columns")
    for where, col in needed:
        present = col in cols if cols is not None else any(get_path(r, col) is not MISSING for r in rows)
        if not present:
            avail = cols if cols is not None else sorted({k for r in rows[:50] for k in r})
            raise InputError(f"Mapowanie {where}: nie ma kolumny „{col}”. Dostępne: {', '.join(avail[:30])}.")
    return rows, meta


# ---------------------------------------------------------------- czas

DMY_RE = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?$")
NUM_RE = re.compile(r"^-?\d+(?:\.\d+)?$")
TIME_DIRECTIVES = ("%H", "%I", "%M", "%S", "%X", "%c", "%T", "%R")


def parse_when(parts, fmt, tz_in, tz_out):
    """Wartości kolumn `when` → (data_źródłowa, lokalny datetime|None, północ?) albo None."""
    if any(p is None for p in parts):
        return None
    s = " ".join(parts).strip()
    dt = None
    try:
        if fmt:
            dt = datetime.strptime(s, fmt)
            if not any(d in fmt for d in TIME_DIRECTIVES):
                return dt.date(), None, False
        elif re.fullmatch(r"\d{8}", s):
            return datetime.strptime(s, "%Y%m%d").date(), None, False
        elif NUM_RE.match(s):
            v = float(s)
            if abs(v) >= 1e11:
                v /= 1000.0
            if not 1e8 <= v < 4.2e9:
                return None
            dt = datetime.fromtimestamp(v, timezone.utc)
        elif re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            return date.fromisoformat(s), None, False
        elif (m := DMY_RE.match(s)):
            d, mo, y, hh, mm, ss = m.groups()
            if hh is None:
                return date(int(y), int(mo), int(d)), None, False
            dt = datetime(int(y), int(mo), int(d), int(hh), int(mm), int(ss or 0))
        else:
            dt = datetime.fromisoformat(s[:-1] + "+00:00" if s.endswith(("Z", "z")) else s)
    except (ValueError, OverflowError, OSError):
        return None
    midnight = (dt.hour, dt.minute, dt.second, dt.microsecond) == (0, 0, 0, 0)
    src_date = dt.date()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz_in or tz_out)
    return src_date, dt.astimezone(tz_out), midnight


def parse_amount(v):
    if v is None:
        return None
    s = str(v).strip().replace("\u00a0", "").replace(" ", "")
    if re.fullmatch(r"-?\d+,\d+", s):
        s = s.replace(",", ".")
    try:
        x = float(s)
    except ValueError:
        return None
    return x if x == x and abs(x) != float("inf") else None


# ---------------------------------------------------------------- rekordy

def load_list(path):
    """Plik listy: jedna wartość na linię; puste linie i „#” komentarze pomijane."""
    out = []
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.append(line)
    return out


def to_records(rows, mapping, tz_out, exclude=()):
    """Wiersze → rekordy {date, t, item, group, amount}. Filtry i wykluczenia PRZED agregacją."""
    f = mapping["fields"]
    excl = [e.casefold() for e in exclude if e.strip()]
    stats = Counter()
    recs = []
    for r in rows:
        if any((scalar(get_path(r, fld)) or "") in vals if op == "not_in"
               else (scalar(get_path(r, fld)) or "") not in vals for fld, op, vals in mapping["filters"]):
            stats["filtered_out"] += 1
            continue
        item = scalar(get_path(r, f["item"])) if "item" in f else None
        group = scalar(get_path(r, f["group"])) if "group" in f else None
        if excl and ((group and group.casefold() in excl) or (item and any(e in item.casefold() for e in excl))):
            stats["excluded"] += 1
            continue
        w = parse_when([scalar(get_path(r, c)) for c in f["when"]], mapping["when_format"],
                       mapping["tz_of_input"], tz_out)
        if w is None:
            stats["skipped_bad_when"] += 1
            continue
        amount = None
        if "amount" in f:
            raw_amount = scalar(get_path(r, f["amount"]))
            amount = parse_amount(raw_amount)
            if amount is None and raw_amount is not None:   # pusta komórka / null = brak, nie błąd
                stats["skipped_bad_amount"] += 1
        recs.append({"src_date": w[0], "t": w[1], "midnight": w[2], "amount": amount,
                     "item": clean_text(item, 80), "group": clean_text(group, 60)})
    timed = [e for e in recs if e["t"] is not None]
    date_only = bool(timed) and all(e["midnight"] for e in timed)   # arkusz: daty zapisane jako północ
    for e in recs:
        if date_only:
            e["t"] = None
        e["date"] = e["t"].date() if e["t"] is not None else e["src_date"]
    recs.sort(key=lambda e: (e["date"], e["t"].timestamp() if e["t"] else 0))
    return recs, stats


def pseudonymize(recs, key, label):
    """Zastępuje prawdziwe nazwy etykietami „<label> N” wg częstości (remis: kolejność pojawienia się)."""
    cnt = Counter(e[key] for e in recs if e[key])
    first = {}
    for i, e in enumerate(recs):
        if e[key]:
            first.setdefault(e[key], i)
    order = sorted(cnt, key=lambda k: (-cnt[k], first[k]))
    alias = {k: f"{label} {i}" for i, k in enumerate(order, 1)}
    for e in recs:
        if e[key]:
            e[key] = alias[e[key]]


# ---------------------------------------------------------------- agregaty

def fmt_day(d):
    return f"{d.day} {MONTHS_GEN[d.month - 1]} {d.year}"


def fmt_range(a, b):
    if a.year == b.year:
        return f"{a.day} {MONTHS_SHORT[a.month - 1]} – {b.day} {MONTHS_SHORT[b.month - 1]} {b.year}"
    return f"{a.day} {MONTHS_SHORT[a.month - 1]} {a.year} – {b.day} {MONTHS_SHORT[b.month - 1]} {b.year}"


def num(x):
    x = round(x, 1)
    return int(x) if x == int(x) else x


def longest_streak(days):
    best, cur, best_end, prev = 0, 0, None, None
    for d in sorted(days):
        cur = cur + 1 if prev and d - prev == timedelta(days=1) else 1
        if cur > best:
            best, best_end = cur, d
        prev = d
    if not best:
        return {"days": 0, "from": None, "to": None}
    return {"days": best, "from": (best_end - timedelta(days=best - 1)).isoformat(), "to": best_end.isoformat()}


def months_between(a, b):
    y, m = a.year, a.month
    while (y, m) <= (b.year, b.month):
        yield y, m
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def build_quiz(top):
    if len(top) < 3:
        return None
    picks = [top[0]] + [top[i] if i < len(top) else top[-1 - j] for j, i in enumerate((3, 7))]
    names = list(dict.fromkeys(p["name"] for p in picks))
    for extra in top[1:]:
        if len(names) == 3:
            break
        if extra["name"] not in names:
            names.append(extra["name"])
    rot = sum(p["count"] for p in top) % 3
    names = names[rot:] + names[:rot]
    return {"options": names, "answer": top[0]["name"], "answer_count": top[0]["count"]}


def record_card(e, opt):
    card = {"date": e["date"].isoformat(), "label": fmt_day(e["date"])}
    if opt["clock"] and e["t"] is not None:
        card["time"] = e["t"].strftime("%H:%M")
    if opt["group"] and e["group"]:
        card["group"] = e["group"]
    if opt["item"] and e["item"]:
        card["item"] = e["item"]
    return card


def window_block(recs, scope, opt, since):
    """Wspólne agregaty jednego okna (scope "year" albo "all"). Sekcje bez danych są POMIJANE."""
    n = len(recs)
    per_day = Counter(e["date"] for e in recs)
    wd = [0] * 7
    for d, c in per_day.items():
        wd[d.weekday()] += c
    busiest = max(per_day.items(), key=lambda kv: (kv[1], -kv[0].toordinal()))
    wd_i = max(range(7), key=lambda i: (wd[i], -i))
    totals = {"records": n, "active_days": len(per_day)}
    block = {
        "weekdays": [{"label": WEEKDAYS[i], "count": wd[i]} for i in range(7)],
        "weekday_top": {"label": WEEKDAYS[wd_i], "name": WEEKDAYS_FULL[wd_i], "count": wd[wd_i],
                        "share": round(wd[wd_i] / n, 4)},
        "weekend_share": round((wd[5] + wd[6]) / n, 4),
        "busiest_day": {"date": busiest[0].isoformat(), "label": fmt_day(busiest[0]), "count": busiest[1]},
        "longest_streak": longest_streak(per_day),
        "first_record": record_card(recs[0], opt),
        "last_record": record_card(recs[-1], opt),
    }
    if opt["clock"]:
        timed = [e["t"] for e in recs if e["t"] is not None]
        hours = [0] * 24
        for t in timed:
            hours[t.hour] += 1
        night = sum(hours[h] for h in NIGHT_HOURS)
        block.update(hours=hours, peak_hour=max(range(24), key=lambda h: (hours[h], -h)),
                     hours_basis=len(timed),
                     night={"count": night, "share": round(night / len(timed), 4) if timed else 0.0})
    if opt["amount"]:
        vals = [e["amount"] for e in recs if e["amount"] is not None]
        if vals:
            totals["amount"] = {"sum": num(sum(vals)), "avg": num(sum(vals) / len(vals)), "records": len(vals),
                                "unit": opt["unit"]}

    by_g = defaultdict(list)
    if opt["group"]:
        with_g = [e for e in recs if e["group"]]
        g_count = Counter(e["group"] for e in with_g)
        totals["groups"] = len(g_count)
        totals["no_group"] = n - len(with_g)
        for e in with_g:
            by_g[e["group"]].append(e)
        if g_count:
            top = []
            for name, c in sorted(g_count.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_N]:
                row = {"name": name, "count": c, "share": round(c / len(with_g), 4), "since": since.get(name)}
                if opt["amount"]:
                    row["amount"] = num(sum(e["amount"] or 0 for e in by_g[name]))
                top.append(row)
            block["top_groups"] = top
            t0, mine = top[0], by_g[top[0]["name"]]
            tg = dict(t0, first_seen=fmt_day(mine[0]["date"]), rank2_gap=t0["count"] - (top[1]["count"] if len(top) > 1 else 0))
            if scope == "year":
                pm = Counter(e["date"].month for e in mine)
                best = max(pm.items(), key=lambda kv: (kv[1], -kv[0]))[0]
                tg.update(peak_month=MONTHS_NOM[best - 1], peak_month_count=pm[best])
            else:
                py = Counter(e["date"].year for e in mine)
                best = max(py.items(), key=lambda kv: (kv[1], -kv[0]))[0]
                tg.update(peak_year=best, peak_year_count=py[best], last_seen=fmt_day(mine[-1]["date"]))
            block["top_group"] = tg

    if opt["item"]:
        known = [e for e in recs if e["item"]]
        ic = Counter(e["item"] for e in known)
        totals["distinct_items"] = len(ic)
        rep = {k: c for k, c in ic.items() if c >= 2}
        if rep:
            grp = {}
            for e in known:
                if e["item"] in rep and e["group"]:
                    grp.setdefault(e["item"], Counter())[e["group"]] += 1
            top_rep = []
            for k, c in sorted(rep.items(), key=lambda kv: (-kv[1], kv[0]))[:5]:
                row = {"item": k, "count": c}
                if k in grp:
                    row["group"] = max(grp[k].items(), key=lambda kv: (kv[1], kv[0]))[0]
                top_rep.append(row)
            block["repeats"] = {"distinct_items": len(ic), "repeated_items": len(rep),
                                "records_in_repeats": sum(rep.values()),
                                "share": round(sum(rep.values()) / len(known), 4), "top": top_rep}
        if opt["group"]:
            rituals = []
            for name in sorted(by_g, key=lambda g: (-len(by_g[g]), g)):
                mine = [e for e in by_g[name] if e["item"]]
                plays = Counter(e["item"] for e in mine)
                if len(plays) < 2:          # jedna jedyna pozycja w grupie to nie rytuał, tylko sama grupa
                    continue
                k, c = max(plays.items(), key=lambda kv: (kv[1], kv[0]))
                share = c / len(by_g[name])
                if c < RITUAL_MIN or share < RITUAL_SHARE:
                    continue
                its = [e for e in mine if e["item"] == k]
                row = {"group": name, "item": k, "count": c, "share": round(share, 4), "group_count": len(by_g[name]),
                       "first": fmt_day(its[0]["date"]), "last": fmt_day(its[-1]["date"])}
                if opt["clock"]:
                    hrs = Counter(e["t"].hour for e in its if e["t"] is not None)
                    if hrs:
                        ph = max(hrs, key=lambda h: (hrs[h], -h))
                        row.update(peak_hour=ph, peak_hour_share=round(hrs[ph] / c, 4))
                wdc = Counter(e["date"].weekday() for e in its)
                pw = max(wdc, key=lambda i: (wdc[i], -i))
                row["peak_weekday"] = WEEKDAYS_FULL[pw]
                if scope == "all":
                    cy = Counter(e["date"].year for e in its)
                    row["series"] = [{"label": f"'{str(y)[2:]}", "key": str(y), "count": cy[y]}
                                     for y in range(recs[0]["date"].year, recs[-1]["date"].year + 1)]
                else:
                    cm = Counter((e["date"].year, e["date"].month) for e in its)
                    row["series"] = [{"label": MONTHS_SHORT[m - 1], "key": f"{y}-{m:02d}", "count": cm[(y, m)]}
                                     for y, m in months_between(recs[0]["date"], recs[-1]["date"])]
                rituals.append(row)
                if len(rituals) == 3:
                    break
            if rituals:
                block["rituals"] = rituals
    block["totals"] = totals
    return block, per_day


ARCHETYPES = {
    "night": ("Nocna zmiana", "Kiedy miasto śpi, kartoteka rośnie. Najlepsze tropy wychodzą po północy."),
    "ritual": ("Człowiek rytuału", "Ta sama sprawa, ta sama pora, ten sam ruch. Rytuał to Twoje alibi."),
    "marathon": ("Maratończyk", "Dzień w dzień na posterunku. Ta kartoteka nie zna urlopu."),
    "loyal": ("Wierny jednej sprawie", "Jedna teczka gruba jak książka telefoniczna, reszta to przypisy."),
    "weekend": ("Weekendowy śledczy", "Od poniedziałku do piątku cisza. W sobotę akta płoną."),
    "archivist": ("Archiwista", "Szeroka kartoteka, żadnego faworyta. Każdy trop sprawdzony osobno."),
    "default": ("Śledczy z doskoku", "Wpadasz, notujesz, znikasz. Bez obsesji, bez nałogów."),
}
PEAK_EPITHETS = [(range(0, 5), "z nocnej zmiany"), (range(5, 12), "z porannej zmiany"),
                 (range(12, 18), "z popołudniowej zmiany"), (range(18, 24), "z wieczornej zmiany")]


def derive_archetype(s):
    """Deterministyczny typ — reguły w kolejności priorytetu (pierwsza spełniona = nazwa, reszta = odznaki):

    1. night     — jest zegar i ≥ 20% rekordów między 00:00 a 04:59
    2. ritual    — wykryto co najmniej jeden rytuał (patrz RITUAL_SHARE / RITUAL_MIN)
    3. marathon  — najdłuższa seria ≥ 30 dni ALBO aktywność w ≥ 75% dni okresu
    4. loyal     — są grupy, a grupa nr 1 ma ≥ 40% rekordów z grupą
    5. weekend   — sobota + niedziela ≥ 45% rekordów
    6. archivist — ≥ 12 grup i trzy największe < 50% rekordów z grupą
    7. default   — „Śledczy z doskoku”
    Epitet = pora szczytu (tylko gdy jest zegar).
    """
    rules = [
        ("night", s["night_share"] is not None and s["night_share"] >= 0.20,
         f"{(s['night_share'] or 0):.0%} rekordów między 00:00 a 04:59 (próg 20%)"),
        ("ritual", s["rituals"] > 0, f"wykryte rytuały: {s['rituals']}"),
        ("marathon", s["streak"] >= 30 or s["active_ratio"] >= 0.75,
         f"seria {s['streak']} dni z rzędu, aktywność w {s['active_ratio']:.0%} dni (progi 30 dni / 75%)"),
        ("loyal", s["top1_share"] is not None and s["top1_share"] >= 0.40,
         f"grupa nr 1 ma {(s['top1_share'] or 0):.0%} rekordów (próg 40%)"),
        ("weekend", s["weekend_share"] >= 0.45, f"weekendy to {s['weekend_share']:.0%} rekordów (próg 45%)"),
        ("archivist", s["groups"] >= 12 and s["top3_share"] is not None and s["top3_share"] < 0.5,
         f"{s['groups']} grup, trzy największe to {(s['top3_share'] or 0):.0%} (progi 12 / 50%)"),
    ]
    hit = [(k, why) for k, ok, why in rules if ok]
    key, why = hit[0] if hit else ("default", "żadna z reguł specjalnych nie zadziałała")
    name, tagline = ARCHETYPES[key]
    ph = s["peak_hour"]
    epithet = next((e for hrs, e in PEAK_EPITHETS if ph in hrs), "") if ph is not None else ""
    return {"key": key, "name": name, "full_name": f"{name} {epithet}".strip(), "tagline": tagline,
            "badges": [ARCHETYPES[k][0] for k, _ in hit[1:]], "rule": why}


def pick_window(recs, year):
    """(start, end_exclusive, mode, year). Bez --year: rok ostatniego rekordu. Rok bez danych → 12 miesięcy."""
    last = recs[-1]["date"]
    if year is None:
        year = last.year
    if any(e["date"].year == year for e in recs):
        return date(year, 1, 1), date(year + 1, 1, 1), "year", year
    return last - timedelta(days=364), last + timedelta(days=1), "last12", None


def aggregate(recs, mapping, tz_name="Europe/Warsaw", year=None, synthetic=False, meta=None):
    if not recs:
        raise InputError("Po filtrach i wykluczeniach nie został żaden rekord z poprawną datą.")
    meta = dict(meta or {})
    if not mapping["publish_items"]:
        pseudonymize(recs, "item", "Pozycja nr")
    if not mapping["publish_groups"]:
        pseudonymize(recs, "group", "Sprawa nr")
    f = mapping["fields"]
    start, end, mode, year = pick_window(recs, year)
    win = [e for e in recs if start <= e["date"] < end]
    hist = [e for e in recs if e["date"] < end]
    has_g = "group" in f and any(e["group"] for e in hist)
    has_i = "item" in f and any(e["item"] for e in hist)
    has_a = "amount" in f and any(e["amount"] is not None for e in hist)

    def opts(rs):
        timed = sum(1 for e in rs if e["t"] is not None)
        return {"clock": timed > 0 and timed >= CLOCK_MIN_SHARE * len(rs), "group": has_g, "item": has_i,
                "amount": has_a, "unit": mapping["amount_unit"]}

    since = {}
    for e in hist:
        if e["group"]:
            since.setdefault(e["group"], e["date"].year)
    blk, per_day = window_block(win, "year", opts(win), since)
    all_blk, _ = window_block(hist, "all", opts(hist), since)
    first_d, last_d = win[0]["date"], win[-1]["date"]
    by_year = Counter(e["date"].year for e in hist)
    y0, y1 = min(by_year), max(by_year)
    per_year = [{"year": y, "count": by_year[y]} for y in range(y0, y1 + 1)]
    if has_a:
        amt_y = Counter()
        for e in hist:
            amt_y[e["date"].year] += e["amount"] or 0
        for r in per_year:
            r["amount"] = num(amt_y[r["year"]])
    a_first, a_last = hist[0]["date"], hist[-1]["date"]
    all_time = dict(all_blk, first_year=y0, last_year=y1, years=y1 - y0 + 1, per_year=per_year,
                    peak_year=max(per_year, key=lambda r: (r["count"], -r["year"])),
                    range={"first": a_first.isoformat(), "last": a_last.isoformat(),
                           "days": (a_last - a_first).days + 1, "label": fmt_range(a_first, a_last)})

    pm = Counter((e["date"].year, e["date"].month) for e in win)
    pm_amt = Counter()
    for e in win:
        pm_amt[(e["date"].year, e["date"].month)] += e["amount"] or 0
    months = []
    for y, m in months_between(start if mode == "year" else first_d, last_d):
        nxt = date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)
        partial = (y, m) == (last_d.year, last_d.month) and last_d < nxt - timedelta(days=1)
        if mode == "last12" and (y, m) == (first_d.year, first_d.month) and first_d.day > 1:
            partial = True
        row = {"key": f"{y}-{m:02d}", "label": MONTHS_SHORT[m - 1], "count": pm[(y, m)], "partial": partial}
        if has_a:
            row["amount"] = num(pm_amt[(y, m)])
        months.append(row)

    window_days = (last_d - (start if mode == "year" else first_d)).days + 1
    edition = f"Edycja {year}" if mode == "year" else "Ostatnie 12 miesięcy"
    data = {
        "kind": "any_file",
        "schema_version": SCHEMA_VERSION,
        "synthetic": bool(synthetic),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tz": tz_name,
        "title": mapping["title"],
        "subject": mapping["subject"],
        "edition": f"{edition} · {fmt_range(first_d, last_d)}",
        "period_label": str(year) if mode == "year" else "12 miesięcy",
        "range": {"mode": mode, "first": first_d.isoformat(), "last": last_d.isoformat(),
                  "days": (last_d - first_d).days + 1, "label": fmt_range(first_d, last_d)},
        "source": {k: meta.get(k) for k in ("format", "encoding", "delimiter", "rows")}
        | {k: int(meta.get(k, 0)) for k in ("filtered_out", "excluded", "skipped_bad_when", "skipped_bad_amount")},
        "privacy": {"items": "published" if mapping["publish_items"] else "hidden",
                    "groups": "published" if mapping["publish_groups"] else "hidden"},
        "per_year": per_year,
        "all_time": all_time,
        "per_month": months,
        "active_dates": sorted(d.isoformat() for d in per_day),
    }
    data.update(blk)
    prev = year - 1 if mode == "year" else None
    if prev is not None and by_year.get(prev):
        try:
            cut = last_d.replace(year=prev)
        except ValueError:
            cut = last_d.replace(year=prev, day=28)
        full = by_year[prev]
        same = sum(1 for e in hist if e["date"].year == prev and e["date"] <= cut)
        cur = len(win)
        data["yoy"] = {"year": year, "prev_year": prev, "count": cur, "prev_total": full, "prev_same_period": same,
                       "until": f"{cut.day} {MONTHS_GEN[cut.month - 1]}",
                       "change_full": round((cur - full) / full, 4),
                       "change_same_period": round((cur - same) / same, 4) if same else None}
    if has_g and "top_groups" in blk:
        by_m = defaultdict(Counter)
        for e in win:
            if e["group"]:
                by_m[f"{e['date'].year}-{e['date'].month:02d}"][e["group"]] += 1
        gom = []
        for m in months:
            c = by_m.get(m["key"])
            best = min(c.items(), key=lambda kv: (-kv[1], kv[0])) if c else (None, 0)
            gom.append({"key": m["key"], "label": MONTHS_NOM[int(m["key"][5:]) - 1], "name": best[0],
                        "count": best[1], "partial": m["partial"]})
        data["group_of_month"] = gom
        prior = {e["group"] for e in hist if e["group"] and e["date"] < start}
        g_win = Counter(e["group"] for e in win if e["group"])
        new = {g: c for g, c in g_win.items() if g not in prior}
        if mode == "year" and y0 < year:          # „nowe” ma sens tylko, gdy jest wcześniejsza historia
            data["new_groups"] = {"count": len(new), "records": sum(new.values()),
                                  "share": round(len(new) / len(g_win), 4) if g_win else 0.0,
                                  "top": [{"name": k, "count": c}
                                          for k, c in sorted(new.items(), key=lambda kv: (-kv[1], kv[0]))[:5]]}
        if mapping["publish_groups"]:
            q = build_quiz(blk["top_groups"])
            if q:
                data["quiz"] = q
    top = blk.get("top_groups") or []
    with_g = len(win) - blk["totals"].get("no_group", len(win)) if has_g else 0
    data["archetype"] = derive_archetype({
        "night_share": blk["night"]["share"] if "night" in blk else None,
        "rituals": len(blk.get("rituals", [])),
        "streak": blk["longest_streak"]["days"], "active_ratio": len(per_day) / window_days,
        "top1_share": top[0]["share"] if top else None,
        "weekend_share": blk["weekend_share"],
        "groups": blk["totals"].get("groups", 0),
        "top3_share": sum(t["count"] for t in top[:3]) / with_g if with_g else None,
        "peak_hour": blk.get("peak_hour"),
    })
    if mapping["amount_unit"] and has_a:
        data["amount_unit"] = mapping["amount_unit"]
    data["available"] = available(data)
    data["notes"] = {"privacy": "Bez surowych wierszy i nazw kolumn; tekst pozycji tylko przy publish_items: true, "
                              "nazwy grup tylko przy publish_groups: true."}
    assert_clean(data)
    return data


SECTION_KEYS = [  # nazwa sekcji → klucz w wyniku (okno edycji); strona pomija slajd / linię bez sekcji
    ("per_year", "per_year"), ("per_month", "per_month"), ("weekdays", "weekdays"), ("streak", "longest_streak"),
    ("busiest_day", "busiest_day"), ("clock", "hours"), ("night", "night"), ("top_groups", "top_groups"),
    ("top_group", "top_group"), ("group_of_month", "group_of_month"), ("new_groups", "new_groups"),
    ("quiz", "quiz"), ("repeats", "repeats"), ("rituals", "rituals"), ("first_record", "first_record"),
    ("yoy", "yoy"), ("archetype", "archetype"),
]
ALL_TIME_KEYS = [  # te same fakty liczone dla całych akt (slajdy części I)
    ("all_streak", "streak", "longest_streak"), ("all_busiest_day", "busiest_day", "busiest_day"),
    ("all_night", "night", "night"),
]


def informative(name, v):
    """Czy liczba sekcji coś mówi. Prawdziwe, ale puste fakty („0 nowych grup”, „najwyżej 1 dziennie”,
    „0% nocą”, „seria 1 dnia”, porównanie z pustym okresem) → False, a strona i katalog pomijają slajd/linię.

    Jedyne źródło tej reguły: strona (themes/noir/any/app.js) i build_showcase.py czytają tylko `available`.
    """
    if not v:
        return False
    if name == "streak":
        return v.get("days", 0) >= 2
    if name == "busiest_day":
        return v.get("count", 0) >= 2
    if name in ("night", "new_groups"):
        return v.get("count", 0) > 0
    if name == "repeats":
        return v.get("repeated_items", 0) > 0
    if name == "yoy":
        return bool(v.get("prev_total")) and bool(v.get("prev_same_period"))
    if name == "amount":
        return bool(v.get("sum"))
    if name in ("filtered", "items", "groups"):
        return v > 0
    return True


def available(data):
    out = [name for name, key in SECTION_KEYS if informative(name, data.get(key))]
    A = data.get("all_time") or {}
    out += [name for name, kind, key in ALL_TIME_KEYS if informative(kind, A.get(key))]
    t = data["totals"]
    if informative("amount", t.get("amount")):
        out.append("amount")
    if informative("groups", t.get("groups", 0)):
        out.append("groups")
    if informative("items", t.get("distinct_items", 0)):
        out.append("items")
    if informative("filtered", (data.get("source") or {}).get("filtered_out", 0)):
        out.append("filtered")
    return out


def has_marker(path):
    p = Path(path).resolve()
    return (p.parent / MARKER_NAME).is_file()


def main(argv=None):
    ap = argparse.ArgumentParser(description="Dowolne akta — CSV/TSV/JSON/JSONL + mapowanie → data.json")
    ap.add_argument("--input", required=True, help="plik eksportu: .csv, .tsv, .json, .jsonl/.ndjson")
    ap.add_argument("--mapping", required=True, help="plik mapowania JSON (schemat: adapters/any_file/MAPPING.md)")
    ap.add_argument("--out", default="web/data.json")
    ap.add_argument("--year", type=int, default=None, help="rok edycji (domyślnie rok ostatniego rekordu)")
    ap.add_argument("--tz", default="Europe/Warsaw", help="strefa wyniku (godziny, daty)")
    ap.add_argument("--synthetic", action="store_true", help="oznacz wynik jako DANE TESTOWE")
    ap.add_argument("--exclude-values", metavar="FILE", default=None,
                    help="plik: jedna wartość na linię — rekord znika, gdy grupa jest równa wartości albo pozycja "
                         "ją zawiera (bez wielkości liter); przed całą agregacją")
    a = ap.parse_args(argv)
    try:
        tz = _tz(a.tz, "--tz")
        mapping = load_mapping(a.mapping)
        rows, meta = load_rows(a.input, mapping)
        excl = []
        if a.exclude_values:
            if not Path(a.exclude_values).is_file():
                raise InputError(f"Nie ma pliku listy wykluczeń: {a.exclude_values}")
            excl = load_list(a.exclude_values)
        recs, stats = to_records(rows, mapping, tz, excl)
        meta.update(stats)
        data = aggregate(recs, mapping, a.tz, a.year, synthetic=a.synthetic or has_marker(a.input), meta=meta)
    except InputError as e:
        print(f"BŁĄD: {e}", file=sys.stderr)
        return 2
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    t, s = data["totals"], data["source"]
    n_all = data["all_time"]["totals"]["records"]
    parts = [f"{out}: {data['title']} · {data['edition']}",
             f"{t['records']} {plural(t['records'], data['subject'])} w okresie, {n_all} w całych aktach"]
    if "groups" in t:
        parts.append(f"grup {t['groups']}")
    if "amount" in t:
        parts.append(f"suma {t['amount']['sum']}{(' ' + t['amount']['unit']) if t['amount']['unit'] else ''}")
    parts.append(f"typ: {data['archetype']['full_name']}")
    print(" · ".join(parts) + (" · DANE TESTOWE" if data["synthetic"] else ""))
    skipped = {k: s[k] for k in ("filtered_out", "excluded", "skipped_bad_when", "skipped_bad_amount") if s[k]}
    if skipped:
        print("pominięte wiersze: " + ", ".join(f"{k}={v}" for k, v in skipped.items()), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
