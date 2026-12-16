# Dowolne akta — schemat mapowania

Mapowanie to mały plik JSON, który mówi ekstraktorowi `adapters/any_file/extract.py`, co jest czym
w Twoim eksporcie. Jeden adapter, dowolne narzędzie: wszystko, co umie wyeksportować CSV, TSV, JSON
albo JSONL (arkusz, Notion, tracker treningów, menedżer zadań, dziennik czytania…).

```bash
python3 -I adapters/any_file/extract.py --input eksport.csv --mapping mapowanie.json --out data.json \
    [--year 2026] [--tz Europe/Warsaw] [--synthetic] [--exclude-values wykluczenia.txt]
```

Przykłady: `examples/any_file/treningi.mapping.json` (CSV z arkusza) i `zadania.mapping.json`
(JSON w stylu Notion API). Oba wejścia są fikcyjne — generuje je `adapters/any_file/make_fixture.py`.

## Klucze

Nieznany klucz (na każdym poziomie) = błąd. Literówka nie przejdzie po cichu.

| Klucz | Wymagany | Znaczenie |
|---|---|---|
| `fields.when` | **tak** | kolumna z datą/czasem — nazwa albo lista 1–3 kolumn sklejanych spacją (np. `["data", "godzina"]`) |
| `fields.item` | nie | *co* zrobiono / obejrzano / zagrano (trasa, tytuł zadania, gra) — powtórki i rytuały |
| `fields.group` | nie | *w jakiej sprawie* (kanał, projekt, kategoria, osoba) — podejrzany nr 1, top grup, grupa miesiąca, nowe grupy, quiz |
| `fields.amount` | nie | liczba (minuty, km, strony, zł) — sumy i średnie; przecinek dziesiętny działa |
| `amount_unit` | nie | krótka jednostka do podpisów, np. `"min"`, `"km"` (ignorowana bez `fields.amount`) |
| `title` | nie | tytuł akt, np. `"Akta: treningi"` (domyślnie „Dowolne akta”) |
| `subject` | nie | trzy formy rzeczownika: `{"one": "zadanie", "few": "zadania", "many": "zadań"}` — 1 / 2–4 / 5+ (domyślnie wpis/wpisy/wpisów) |
| `when_format` | nie | wzorzec `strptime`, np. `"%d.%m.%Y %H:%M"`; bez niego — rozpoznanie automatyczne (niżej) |
| `tz_of_input` | nie | strefa czasów **naiwnych** (bez `Z`/`+01:00`), np. `"UTC"`; domyślnie czas lokalny z `--tz` |
| `filters` | nie | lista `{"field": "status", "in": ["Done"]}` albo `{"field": …, "not_in": […]}` — wszystkie muszą przejść |
| `privacy.publish_items` | nie | `false` (domyślnie): tekst pozycji **nigdy** nie trafia do wyniku — zamiast niego „Pozycja nr N” |
| `privacy.publish_groups` | nie | `false` (domyślnie): nazwy grup zastępują etykiety „Sprawa nr N”, bez quizu; `true` → prawdziwe nazwy grup na stronie |
| `records_path` | dla JSON-obiektu | kropkowana ścieżka do listy rekordów, np. `"results"` albo `"data.items"` |
| `delimiter` | nie | separator CSV, gdy autodetekcja się myli (`";"`, `"\t"`) |

Pola w JSON mogą być ścieżkami z kropkami (`"properties.Status"`, `"tags.0"`). Lista (np. relacja
w Notion) → pierwsza niepusta wartość. Kolumna wymieniona w mapowaniu, której nie ma w pliku = błąd
z listą dostępnych kolumn.

Minimalne mapowanie:

```json
{"fields": {"when": "created_at"}}
```

Pełniejsze:

```json
{
  "title": "Akta: zadania",
  "subject": {"one": "zadanie", "few": "zadania", "many": "zadań"},
  "records_path": "results",
  "fields": {"when": "created_time", "item": "properties.Nazwa", "group": "properties.Projekt"},
  "filters": [{"field": "properties.Status", "in": ["Done"]}],
  "privacy": {"publish_items": false, "publish_groups": true}
}
```

## Wejście

- Format po rozszerzeniu: `.csv`, `.tsv`/`.tab`, `.json`, `.jsonl`/`.ndjson`; inne — po treści.
- CSV: UTF-8 (BOM tolerowany), awaryjnie cp1250 (polski Excel); separator wykrywany spośród `, ; TAB |`.
- Limity: **50 MB** i **500 000 wierszy** — powyżej jasny błąd („wytnij zakres dat”).
- Puste wiersze są pomijane; wiersze z nieczytelną datą liczone w `source.skipped_bad_when`.

## Czas

Bez `when_format` rozpoznawane są: ISO 8601 (`2026-03-01T07:15:00Z`, `2026-03-01 07:15`), sama data
`2026-03-01`, `20260301`, `01.03.2026 [07:15[:00]]`, unix w sekundach albo milisekundach.

- Czas ze strefą (`Z`, `+01:00`) i unix → przeliczany do `--tz` (domyślnie Europe/Warsaw).
- Czas **naiwny** → strefa `tz_of_input`; bez niej traktowany jako czas lokalny `--tz` (tak zapisuje
  większość arkuszy i aplikacji). Jeśli eksport jest w UTC bez `Z`, ustaw `"tz_of_input": "UTC"`.
- Same daty nie są przesuwane. Gdy **każdy** rekord z godziną ma 00:00:00, plik traktujemy jako
  „tylko daty” (arkusze zapisują daty jako północ).
- Zegar godzin (i „nocna zmiana”) pojawia się tylko, gdy ≥ 50% rekordów okna ma prawdziwą godzinę.

Rok edycji: `--year`; domyślnie rok ostatniego rekordu. Rok bez danych → ostatnie 12 miesięcy.
`all_time` = całe akta do końca okna edycji (jak w YouTube Wrapped).

## Wynik (`data.json`, `kind: "any_file"`)

Najważniejsze klucze: `schema_version`, `synthetic`, `title`, `subject`, `edition`, `range`, `source`
(format, kodowanie, separator, liczby pominiętych wierszy), `privacy`, `totals`, `all_time` (te same
sekcje dla całych akt + `per_year`, `peak_year`), sekcje okna edycji i **`available`** — lista sekcji,
które istnieją **i coś mówią**, żeby strona mogła po prostu pominąć slajd albo linię bez treści:

| Sekcja | Klucz | Wymaga |
|---|---|---|
| `per_year`, `per_month`, `weekdays`, `first_record`, `archetype` | … | tylko `when` |
| `streak` / `all_streak` | `longest_streak` (okno / całe akta) | seria ≥ 2 dni |
| `busiest_day` / `all_busiest_day` | `busiest_day` (okno / całe akta) | rekordowa doba ≥ 2 rekordy |
| `clock` | `hours`, `peak_hour` | godzin w ≥ 50% rekordów |
| `night` / `all_night` | `night` (okno / całe akta) | zegar i ≥ 1 rekord między 00:00 a 04:59 |
| `amount` | `totals.amount` (`sum`, `avg`, `unit`) | `fields.amount` i suma ≠ 0 |
| `top_groups`, `top_group`, `group_of_month`, `groups` | … | `fields.group` |
| `items` | `totals.distinct_items` | `fields.item` |
| `filtered` | `source.filtered_out` | filtr odsiał ≥ 1 wiersz |
| `new_groups` | `new_groups` | grupy + wcześniejsza historia + ≥ 1 nowa grupa |
| `quiz` | `quiz` | ≥ 3 grupy i `publish_groups: true` |
| `repeats` | `repeats` | `fields.item` i pozycje powtórzone ≥ 2 razy |
| `rituals` | `rituals` | `item` + `group`: jedna pozycja ≥ 60% rekordów grupy, ≥ 20 razy w oknie, grupa ma ≥ 2 różne pozycje |
| `yoy` | `yoy` | rekordy z poprzedniego roku w tym samym okresie (do tej samej daty) |

Brak pola w mapowaniu = brak zależnych sekcji (nie zera). Prawdziwe, ale puste fakty („0 nowych grup”,
„najwyżej 1 dziennie”, „0% nocą”, „seria 1 dnia”, porównanie z pustym okresem) też nie trafiają do `available`
(`informative()` w extract.py) — klucz w `data.json` może zostać, ale strona i licznik slajdów w katalogu go
pomijają. Slajd łączący kilka faktów (rekordy archiwum, seria i noc) znika dopiero, gdy puste są wszystkie.

Typ (`archetype`) — pierwsza spełniona reguła daje nazwę, pozostałe to odznaki:
1. **Nocna zmiana** — zegar i ≥ 20% rekordów między 00:00 a 04:59;
2. **Człowiek rytuału** — wykryto rytuał;
3. **Maratończyk** — seria ≥ 30 dni albo aktywność w ≥ 75% dni okresu;
4. **Wierny jednej sprawie** — grupa nr 1 ma ≥ 40% rekordów z grupą;
5. **Weekendowy śledczy** — sobota + niedziela ≥ 45%;
6. **Archiwista** — ≥ 12 grup i trzy największe < 50%;
7. **Śledczy z doskoku** — domyślnie. Epitet z pory szczytu („z porannej zmiany”), gdy jest zegar.

## Prywatność

**Domyślnie ukryte jest wszystko, co tekstowe.** Bez sekcji `privacy` w mapowaniu strona pokazuje tylko
liczby, daty i etykiety zastępcze:

| Co | Domyślnie | Jak pokazać prawdziwe nazwy (opt-in) |
|---|---|---|
| pozycje (`fields.item`: tytuły zadań, trasy, utwory) | „Pozycja nr 1”, „Pozycja nr 2”… | `"privacy": {"publish_items": true}` |
| grupy (`fields.group`: projekty, kategorie, osoby, klienci) | „Sprawa nr 1”, „Sprawa nr 2”…, bez quizu | `"privacy": {"publish_groups": true}` |

Numer = miejsce w rankingu częstości (nr 1 to najczęstsza), więc rankingi, powtórki, rytuały i „grupa
miesiąca” zostają jako struktura. Grupy są ukryte domyślnie, bo w wielu eksportach to nazwiska, klienci
albo nazwy projektów, których nie chcesz pokazać. Przykłady w `examples/any_file/` włączają to jawnie:
`treningi.mapping.json` — grupy i pozycje (`"Bieg"`, `"Poranna pętla"`), `zadania.mapping.json` — tylko
grupy (projekty), tytuły zadań zostają ukryte.

- Żadnych surowych wierszy ani nazw kolumn w wyniku; tylko liczby, daty i (po opt-in) nazwy.
- `publish_items: false` (domyślnie) — tekst pozycji zastępują etykiety „Pozycja nr N”.
- `publish_groups: false` (domyślnie) — nazwy grup zastępują „Sprawa nr N”; quiz znika.
- Z każdej nazwy usuwane są URL-e, e-maile, numery telefonów, ciągi ≥ 9 cyfr i tokeny; ekstraktor
  i `scripts/publish_guard.py` odrzucają wynik z jakimkolwiek URL-em (ten adapter nie ma wyjątków).
- `--exclude-values plik.txt` — jedna wartość na linię (`#` = komentarz): rekord znika **przed**
  agregacją, gdy grupa jest jej równa albo pozycja ją zawiera (bez wielkości liter).
