#!/usr/bin/env python3
"""Szkielet nowego konektora (kontrakt: connectors/CONTRACT.md).

Użycie:
  python3 -I scripts/new_connector.py NAZWA [--access api|mcp|export|local]

Tworzy connectors/<NAZWA>/{connector.py, connector.json, fixture.json, README.md} oraz
tests/test_connector_<NAZWA>.py. Wygenerowany test przechodzi od razu (fikcyjny fixture → zdarzenia →
walidator), a w connector.py zostaje jedno miejsce do napisania: `fetch()` i dopasowanie `to_events()`.
Nazwa: małe litery, cyfry i _, zaczyna się literą (2–40 znaków). Nigdy nie nadpisuje istniejących plików.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
ACCESS = ("api", "mcp", "export", "local")

ACCESS_LABEL = {
    "api": "oficjalne API narzędzia (token ze zmiennej środowiskowej)",
    "mcp": "serwer MCP — agent zapisuje wynik narzędzia MCP do pliku JSON, konektor go normalizuje",
    "export": "plik eksportu pobrany przez użytkownika (JSON, JSONL albo CSV)",
    "local": "dane lokalne: baza SQLite (tylko odczyt) albo katalog",
}

# ------------------------------------------------------------------ fetch() dla każdego dostępu

FETCH = {
    "api": '''
API_URL = "https://api.example.invalid/v1/items"   # TODO: prawdziwy endpoint listy aktywności
TOKEN_ENV = "{UPPER}_TOKEN"                         # token tylko ze zmiennej środowiskowej


def add_args(ap):
    ap.add_argument("--input", help="zamiast API: plik JSON z zapisanymi stronami odpowiedzi (testy, offline)")
    ap.add_argument("--max-pages", type=int, default=50, help="bezpiecznik paginacji")


def fetch(args):
    """Surowe rekordy z API: urllib + token z env + paginacja kursorem `next`.

    TODO: dopasuj API_URL, nagłówek autoryzacji, parametry (since/until po stronie API) oraz
    nazwy pól `results` / `next` do dokumentacji narzędzia. Proś API tylko o pola metadanych.
    """
    if args.input:
        return _read_json(args.input)
    token = os.environ.get(TOKEN_ENV)
    if not token:
        raise _kit.ConnectorError(f"ustaw zmienną środowiskową {{TOKEN_ENV}} (token nigdy nie trafia do pliku)")
    out, url = [], API_URL + "?" + urllib.parse.urlencode({{"page_size": 100}})
    for _ in range(args.max_pages):
        req = urllib.request.Request(url, headers={{"Authorization": f"Bearer {{token}}",
                                                    "Accept": "application/json",
                                                    "User-Agent": "wrapped-factory-connector"}})
        with urllib.request.urlopen(req, timeout=30) as r:
            page = json.load(r)
        out += page.get("results", [])
        url = page.get("next")          # TODO: kursor/link następnej strony w tym API
        if not url:
            break
    return out
''',
    "mcp": '''

def add_args(ap):
    ap.add_argument("--input", required=True,
                    help="plik JSON z wynikiem narzędzia MCP (agent zapisuje go sam, np. mcp_dump.json)")


def fetch(args):
    """Surowe rekordy z serwera MCP.

    Konektor nie łączy się z MCP sam: agent (Hermes / Claude Code / Codex) wywołuje narzędzie MCP
    tego serwera (np. `list_items`, `search` z zakresem dat), zapisuje WYNIK do pliku JSON i podaje go
    w --input. TODO: wpisz tu, które narzędzie MCP i z jakimi argumentami, oraz gdzie w wyniku
    jest lista rekordów (`results`, `items`, `content[0].text` z JSON-em…).
    """
    data = _read_json(args.input)
    if isinstance(data, dict):
        for key in ("results", "items", "data"):     # TODO: klucz listy w wyniku tego narzędzia MCP
            if isinstance(data.get(key), list):
                return data[key]
        raise _kit.ConnectorError("wynik MCP: nie znalazłem listy rekordów (results/items/data)")
    return data
''',
    "export": '''

def add_args(ap):
    ap.add_argument("--input", required=True, help="plik eksportu (JSON, JSONL albo CSV) pobrany przez użytkownika")


def fetch(args):
    """Surowe rekordy z pliku eksportu. TODO: jeśli eksport to ZIP/HTML/inny układ — rozpakuj/czytaj tutaj."""
    return _read_json(args.input)
''',
    "local": '''

def add_args(ap):
    ap.add_argument("--input", help="plik JSON z rekordami (testy / zrzut)")
    ap.add_argument("--db", help="lokalna baza SQLite narzędzia — otwierana TYLKO do odczytu")
    ap.add_argument("--dir", help="lokalny katalog narzędzia (czytamy tylko daty i nazwy podkatalogów)")


def fetch(args):
    """Surowe rekordy z danych lokalnych — zawsze tylko odczyt.

    TODO: wybierz jedno źródło i dopasuj zapytanie / przejście po katalogu. SELECT wyłącznie kolumn
    metadanych (czas, kategoria, liczba) — nigdy treści, notatek, wiadomości.
    """
    if args.input:
        return _read_json(args.input)
    if args.db:
        uri = Path(args.db).resolve().as_uri() + "?mode=ro"
        con = sqlite3.connect(uri, uri=True)
        try:
            con.row_factory = sqlite3.Row
            rows = con.execute(              # TODO: prawdziwa tabela i kolumny
                "SELECT created_at, project, title, minutes FROM items").fetchall()
        finally:
            con.close()
        return [dict(r) for r in rows]
    if args.dir:
        out = []
        for p in Path(args.dir).rglob("*"):
            if p.is_file():
                st = p.stat()
                out.append({{"created_at": _kit.from_unix(st.st_mtime).isoformat(),
                            "project": p.relative_to(args.dir).parts[0] if len(p.relative_to(args.dir).parts) > 1 else None,
                            "minutes": None}})
        return out
    raise _kit.ConnectorError("podaj --db, --dir albo --input")
''',
}

EXTRA_IMPORTS = {"api": "import os\nimport urllib.parse\nimport urllib.request\n", "mcp": "", "export": "",
                 "local": "import sqlite3\n"}

CONNECTOR = '''#!/usr/bin/env python3
"""Konektor {name} → events.jsonl (kontrakt: connectors/CONTRACT.md).

Dostęp: {access} — {access_label}.

Użycie:
  python3 -I connectors/{name}/connector.py {usage} --out /prywatny/katalog/events.jsonl [--since RRRR-MM-DD] [--until RRRR-MM-DD] [--dry-run]
  python3 -I scripts/check_connector.py connectors/{name} --events /prywatny/katalog/events.jsonl --sample 5

Prywatność: tylko metadane (czas, kategoria, liczba). Pozycje (`item`) są maskowane, dopóki użytkownik
wprost nie poprosi o --keep-item-text. Nigdy: treści, URL-e, e-maile, numery, identyfikatory.
"""
import csv
import io
import json
{extra_imports}import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _kit  # noqa: E402

NAME = "{name}"


def _read_json(path):
    """JSON (lista albo obiekt), JSONL albo CSV → dane. Wejście to niezaufany plik: tylko parsowanie."""
    text = Path(path).read_text(encoding="utf-8-sig")
    if str(path).endswith((".jsonl", ".ndjson")):
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    if str(path).endswith(".csv"):
        return list(csv.DictReader(io.StringIO(text)))
    return json.loads(text)
{fetch}

def to_events(raw, args=None):
    """Surowe rekordy → pola kontraktu. TYLKO metadane; wszystkie inne pola rekordu są pomijane.

    TODO: dopasuj nazwy pól do narzędzia. `when` musi mieć strefę (ISO z Z/+01:00 albo
    _kit.from_unix(ts)); czas naiwny → dodaj strefę świadomie (np. .replace(tzinfo=...)).
    """
    for r in raw:
        if not isinstance(r, dict):
            continue
        yield {{
            "when": r.get("created_at"),          # TODO: pole z datą zdarzenia
            "item": r.get("title"),               # TODO: co (maskowane) — albo None, gdy niepotrzebne
            "group": r.get("project"),            # TODO: w jakiej sprawie (projekt, kategoria) — albo None
            "amount": _kit.number(r.get("minutes")),  # TODO: ile (minuty, pliki, km) — albo None
        }}


def main(argv=None):
    return _kit.run(NAME, fetch, to_events, argv, add_args=add_args)


if __name__ == "__main__":
    sys.exit(main())
'''

TEST = '''"""Konektor {name}: fikcyjny fixture → zdarzenia zgodne z kontraktem → walidator OK.

Wygenerowane przez scripts/new_connector.py. Gdy zmienisz to_events() pod prawdziwe narzędzie,
podmień connectors/{name}/fixture.json na FIKCYJNE rekordy w tym samym kształcie.
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "connectors" / "{name}"


class Connector{camel}Test(unittest.TestCase):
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
                self.assertEqual(set(e), {{"when", "item", "group", "amount", "source"}})
                self.assertEqual(e["source"], "{name}")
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


if __name__ == "__main__":
    unittest.main()
'''

README = '''# Konektor `{name}`

Dostęp: **{access}** — {access_label}. Kontrakt: [`connectors/CONTRACT.md`](../CONTRACT.md).

## Uruchomienie

```bash
python3 -I connectors/{name}/connector.py {usage} --out /prywatny/katalog/events.jsonl --dry-run   # policz, nic nie zapisuj
python3 -I connectors/{name}/connector.py {usage} --out /prywatny/katalog/events.jsonl [--since 2026-01-01] [--until 2026-12-31]
python3 -I scripts/check_connector.py connectors/{name} --events /prywatny/katalog/events.jsonl --sample 5
python3 scripts/build_showcase.py --any-file /prywatny/katalog/events.jsonl \\
    --any-mapping connectors/STANDARD.mapping.json --any-slug {slug} --out /prywatny/katalog/strona
```

{access_note}

## Prywatność

Czyta: TODO (uzupełnij też `connector.json` → `privacy.reads`).
Celowo nie czyta: treści, opisów, notatek, załączników, e-maili, URL-i, identyfikatorów
(`privacy.does_not_read`). Pozycje są maskowane (`poz-xxxxxxxx`) — tekst tylko z `--keep-item-text`.

## TODO

1. `fetch()` w `connector.py` — prawdziwe źródło.
2. `to_events()` — pola `when` (ze strefą), `item`, `group`, `amount`.
3. `fixture.json` — fikcyjne rekordy w kształcie źródła; `connector.json` → `fields`, `privacy`.
4. `python3 -m unittest tests/test_connector_{name}.py` i `check_connector.py` na prawdziwym wyniku.
'''

ACCESS_NOTE = {
    "api": "Token: `export {UPPER}_TOKEN=…` w swojej powłoce (nigdy w pliku ani w czacie). Zanim zaczniesz, "
           "sprawdź w dokumentacji API limit zapytań i paginację; `--input` pozwala testować na zapisanych "
           "odpowiedziach bez sieci.",
    "mcp": "Agent wywołuje narzędzie MCP serwera tego narzędzia, zapisuje wynik do pliku JSON (poza repo) i "
           "podaje go w `--input`. Konektor nie łączy się z niczym — tylko normalizuje zapisany wynik.",
    "export": "Użytkownik sam pobiera eksport z narzędzia i trzyma go w osobnym katalogu (niezaufane dane).",
    "local": "Baza otwierana z `?mode=ro` (tylko odczyt); najlepiej na kopii pliku. Katalog: tylko daty i nazwy.",
}

FIXTURE = [
    {"created_at": "2026-01-05T08:10:00+01:00", "title": "Fikcyjna pozycja A", "project": "Alfa", "minutes": 25},
    {"created_at": "2026-01-05T21:40:00+01:00", "title": "Fikcyjna pozycja B", "project": "Beta", "minutes": 10},
    {"created_at": "2026-01-06T07:55:00+01:00", "title": "Fikcyjna pozycja A", "project": "Alfa", "minutes": 30},
    {"created_at": "2026-01-08T12:00:00Z", "title": "Fikcyjna pozycja C", "project": "Gamma", "minutes": 45},
    {"created_at": "2026-01-09T09:05:00+01:00", "title": "Fikcyjna pozycja A", "project": "Alfa", "minutes": 20},
    {"created_at": "2026-01-09T23:30:00+01:00", "title": "Fikcyjna pozycja D", "project": "Beta", "minutes": 5},
]


def scaffold(name: str, access: str, root: Path) -> list[Path]:
    if not NAME_RE.match(name):
        raise ValueError("nazwa: małe litery, cyfry i _, zaczyna się literą, 2–40 znaków (np. moj_tracker)")
    if access not in ACCESS:
        raise ValueError(f"--access: jedno z {', '.join(ACCESS)}")
    d = root / "connectors" / name
    test = root / "tests" / f"test_connector_{name}.py"
    for p in (d, test):
        if p.exists():
            raise FileExistsError(f"{p} już istnieje — nie nadpisuję (wybierz inną nazwę albo edytuj istniejący)")
    if not (root / "connectors" / "_kit.py").is_file():
        raise FileNotFoundError(f"brak {root / 'connectors' / '_kit.py'} — to nie jest repo wrapped-factory")
    upper = name.upper()
    usage = "--input PLIK" if access != "api" else ""
    ctx = {"name": name, "slug": name.replace("_", "-"),     # --any-slug: litery, cyfry, myślniki
           "access": access, "access_label": ACCESS_LABEL[access], "usage": usage,
           "extra_imports": EXTRA_IMPORTS[access], "camel": "".join(w.capitalize() for w in name.split("_")),
           "UPPER": upper}
    files = {
        d / "connector.py": CONNECTOR.format(**ctx, fetch=FETCH[access].format(UPPER=upper)),
        d / "connector.json": json.dumps({
            "name": name, "version": "0.1.0", "tool": f"TODO: nazwa narzędzia ({name})", "access": access,
            "fields": ["when", "item", "group", "amount"],
            "privacy": {"reads": ["TODO: data zdarzenia", "TODO: kategoria", "TODO: liczba"],
                        "does_not_read": ["treści i opisy", "załączniki", "e-maile i nazwiska",
                                          "URL-e i identyfikatory"]}}, ensure_ascii=False, indent=2) + "\n",
        d / "fixture.json": json.dumps(FIXTURE, ensure_ascii=False, indent=1) + "\n",
        d / "README.md": README.format(**ctx, access_note=ACCESS_NOTE[access].format(UPPER=upper)),
        test: TEST.format(**ctx),
    }
    d.mkdir(parents=True)
    test.parent.mkdir(parents=True, exist_ok=True)
    for p, text in files.items():
        p.write_text(text, encoding="utf-8")
    (d / "connector.py").chmod(0o755)
    return list(files)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Szkielet konektora do dowolnego narzędzia (connectors/CONTRACT.md)")
    ap.add_argument("name", help="nazwa: małe litery, cyfry, _ (np. moj_tracker)")
    ap.add_argument("--access", choices=ACCESS, default="export",
                    help="api = oficjalne API, mcp = wynik narzędzia MCP, export = plik, local = baza/katalog")
    ap.add_argument("--root", type=Path, default=REPO, help=argparse.SUPPRESS)   # testy: kopia repo
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return int(e.code or 2)
    try:
        files = scaffold(a.name, a.access, a.root)
    except (ValueError, FileExistsError, FileNotFoundError) as e:
        print(f"BŁĄD: {e}", file=sys.stderr)
        return 2
    for p in files:
        print(f"utworzono {p.relative_to(a.root)}")
    print(f"Dalej: uzupełnij fetch()/to_events() (TODO), potem\n"
          f"  python3 -m unittest tests/test_connector_{a.name}.py\n"
          f"  python3 -I scripts/check_connector.py connectors/{a.name} --events /prywatny/events.jsonl --sample 5")
    return 0


if __name__ == "__main__":
    sys.exit(main())
