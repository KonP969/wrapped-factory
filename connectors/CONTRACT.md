# Kontrakt konektora

Konektor to mały program, który zamienia aktywność w **dowolnym narzędziu** (przez jego API, serwer
MCP, eksport albo dane lokalne) na listę zdarzeń z datą. Tę listę bez żadnych zmian czyta silnik
„Dowolne akta” (`adapters/any_file/extract.py`) ze wspólnym mapowaniem `connectors/STANDARD.mapping.json`
— więc każdy konektor od razu daje stronę Wrapped.

```
narzędzie ──fetch()──▶ surowe rekordy ──to_events()──▶ normalize() ──▶ events.jsonl ──▶ Dowolne akta
            (API/MCP/eksport/lokalnie)   (tylko metadane)  (_kit.py)     + connector.json
```

## Pliki konektora `connectors/<nazwa>/`

| Plik | Co |
|---|---|
| `connector.py` | `fetch(args)` (I/O) + `to_events(raw, args)` (czysta zamiana); CLI daje `_kit.run()` |
| `connector.json` | metadane i deklaracja prywatności (niżej) |
| `fixture.json` | **fikcyjne** surowe rekordy do testu |
| `README.md` | jak uruchomić, skąd wziąć dostęp, czego konektor nie czyta |
| `tests/test_connector_<nazwa>.py` | test na fixture + walidator |

Nazwa: małe litery, cyfry i `_`, zaczyna się literą (np. `git_local`, `strava_api`).
Szkielet tworzy `python3 scripts/new_connector.py <nazwa> --access api|mcp|export|local`.

## `events.jsonl` — jedno zdarzenie na linię

```json
{"when": "2026-03-01T07:15:00+01:00", "item": "poz-3fa1c09b", "group": "adapters", "amount": 4, "source": "git_local"}
```

| Pole | Wymagane | Typ | Znaczenie |
|---|---|---|---|
| `when` | **tak** | napis ISO 8601 **z przesunięciem** (`Z`, `+01:00`) | kiedy zdarzenie się stało; czas naiwny = błąd |
| `item` | nie | napis ≤ 120 znaków albo `null` | *co* (zadanie, utwór, trasa) — **domyślnie maskowane** do `poz-xxxxxxxx` |
| `group` | nie | napis ≤ 120 znaków albo `null` | *w jakiej sprawie* (projekt, katalog, kategoria) — na stronie domyślnie jako „Sprawa nr N” (opt-in niżej) |
| `amount` | nie | liczba albo `null` | ile (pliki, minuty, km) |
| `source` | tak (dopisuje kit) | nazwa konektora | skąd zdarzenie |

**Każda linia ma wszystkie pięć kluczy** — „opcjonalne” znaczy, że wartość może być `null`.
Inne klucze są błędem — konektor wybiera metadane jawnie, nie przepycha całych rekordów.
`_kit.normalize()` zawsze zwraca wszystkie pięć kluczy (brak = `null`), dlatego
`STANDARD.mapping.json` pasuje do każdego konektora; puste pole = brak zależnych slajdów, nie zera.

## `connector.json`

```json
{
  "name": "git_local",
  "version": "0.1.0",
  "tool": "Git (lokalne repozytorium)",
  "access": "local",
  "fields": ["when", "group", "amount"],
  "privacy": {
    "reads": ["czas autora commita", "ścieżki zmienionych plików (tylko katalog najwyższego poziomu)"],
    "does_not_read": ["treść commitów", "e-maile i nazwiska autorów", "zawartość plików", "hashe"]
  }
}
```

- `access`: `api` (oficjalne API, token z env), `mcp` (agent zapisuje wynik narzędzia MCP do pliku),
  `export` (plik eksportu od użytkownika), `local` (lokalna baza/katalog, tylko odczyt).
- `fields`: pola, które konektor wypełnia; pole spoza listy w `events.jsonl` = błąd walidatora.
- `privacy.does_not_read`: niepusta lista tego, czego konektor **celowo nie czyta**.

## Prywatność (domyślnie, fail-closed)

- Tylko metadane: czas, kategoria, liczba. Żadnych treści (body, opisów, notatek, wiadomości), chyba że
  użytkownik wprost poprosi (`--keep-item-text` w konektorze, `--allow-text` w walidatorze).
- `item` maskowany solą losowaną na każde uruchomienie (powtórki zostają, tekst nie).
- Nigdy: URL-e, e-maile, numery telefonów, ciągi ≥ 9 cyfr, tokeny, identyfikatory (hex ≥ 16, UUID).
  `normalize()` odrzuca takie zdarzenie, `scripts/check_connector.py` odrzuca cały plik.
- Tokeny API tylko ze zmiennej środowiskowej; nigdy w pliku, argumencie ani wyniku.
- `events.jsonl` to prywatne dane użytkownika — `.gitignore` go wyklucza; trzymaj go poza repo.
- `STANDARD.mapping.json` ukrywa także **nazwy grup**: na stronie są „Sprawa nr 1, 2…” (ranking częstości),
  bez quizu. Opt-in: skopiuj mapowanie poza repo, zmień `"publish_groups": false` na `true` i podaj kopię:

  ```bash
  cp connectors/STANDARD.mapping.json ~/akta-prywatne/moje.mapping.json   # edytuj: "publish_groups": true
  python3 scripts/build_showcase.py --any-file ~/akta-prywatne/events.jsonl \
      --any-mapping ~/akta-prywatne/moje.mapping.json --out ~/akta-prywatne/strona
  ```

## Sprawdzenie

```bash
python3 -I scripts/check_connector.py connectors/<nazwa> --events /ścieżka/events.jsonl --sample 5
```

Schemat, prywatność i przebieg silnika Dowolne akta z `STANDARD.mapping.json` (niepuste `available`).
Werdykt `OK: …` / `NIE PRZESZŁO: …`, kod wyjścia ≠ 0 przy błędzie; wartości z pliku nigdy nie są wypisywane.
