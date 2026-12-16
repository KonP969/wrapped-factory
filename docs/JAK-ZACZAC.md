# Jak zacząć — Wrapped Factory krok po kroku

Ten przewodnik jest dla osoby, która **nie programuje**. Zrobisz z niego własne podsumowanie
w stylu „Wrapped” (slajdy jak w Spotify Wrapped) z historii YouTube, z GitHuba albo z dowolnego pliku
CSV/JSON. Wszystko dzieje się **na Twoim komputerze** — nic nie jest nigdzie wysyłane.

Polecenia wpisujesz w **terminalu** (Mac: aplikacja *Terminal*; Windows: *PowerShell*; Linux: *Terminal*).
Każde polecenie z ramki można skopiować i wkleić w całości.

---

## Co potrzebujesz

1. **Komputer** z Windows, macOS albo Linuksem.
2. **Python 3.11 lub nowszy.** Sprawdź, czy już go masz:

   ```bash
   python3 --version
   ```

   Jeśli widzisz `Python 3.11.x`, `3.12.x` albo wyższy — gotowe. Jeśli błąd albo starsza wersja:

   - **Windows:** pobierz instalator z <https://www.python.org/downloads/windows/>, uruchom i **zaznacz
     „Add python.exe to PATH”**. Na Windows zamiast `python3` wpisuj w poleceniach poniżej `py`,
     a zamiast `~/…` pełną ścieżkę (np. `C:\Users\Ania\Downloads\…`) — najprościej przeciągając plik do okna.
   - **Mac:** pobierz instalator „macOS 64-bit universal2” z <https://www.python.org/downloads/macos/> i przeklikaj go.

3. Przeglądarka (dowolna) — do oglądania wyniku.

## Pobierz fabrykę

**Sposób 1 — bez gita (najprościej):** na stronie repozytorium na GitHubie kliknij zielony przycisk
**Code → Download ZIP**, rozpakuj archiwum (powstanie folder `wrapped-factory-main`) i w terminalu
wejdź do niego, np.:

```bash
cd ~/Downloads/wrapped-factory-main
```

(Wskazówka: wpisz `cd ` ze spacją i przeciągnij folder z okna plików do terminala — ścieżka wklei się sama.)

**Sposób 2 — z gitem:**

```bash
git clone https://github.com/KonP969/wrapped-factory.git
cd wrapped-factory
```

Wszystkie polecenia poniżej uruchamiasz **z tego folderu**. Nic nie trzeba instalować — fabryka używa
tylko samego Pythona.

> **Ważne:** wynik (Twoją stronę) zawsze zapisujesz w **nowym folderze poza folderem fabryki**,
> np. `~/wrapped-youtube`. Fabryka odmówi zapisu do swojego folderu i nie nadpisze folderu, w którym
> już coś jest — to celowe zabezpieczenie Twoich danych.

---

## Przepis A — YouTube z Google Takeout

**1. Pobierz historię oglądania.**

1. Wejdź na <https://takeout.google.com>.
2. Kliknij **Odznacz wszystko**.
3. Przewiń do **YouTube i YouTube Music** i zaznacz to pole.
4. Kliknij przycisk z listą danych YouTube (np. „Uwzględniono wszystkie dane…”) → odznacz wszystko poza
   **historią** → OK.
5. Kliknij przycisk formatów (np. „Wiele formatów”) i przy **historii** wybierz **JSON** (domyślnie jest
   HTML — z nim nie zadziała).
6. **Następny krok** → „Wyślij link do pobrania e-mailem”, typ pliku **.zip** → **Utwórz eksport**.
7. Po chwili (minuty–godziny) przyjdzie e-mail. Pobierz plik `takeout-…zip` — **nie rozpakowuj go**.

(Napisy na stronie Google mogą się nieco różnić — ważne są trzy rzeczy: tylko YouTube, tylko historia, format JSON.)

**2. Zbuduj stronę** (podmień nazwę pliku na swoją — najprościej przeciągnij plik do terminala):

```bash
python3 scripts/build_showcase.py --youtube ~/Downloads/takeout-20261216T101500Z-001.zip --out ~/wrapped-youtube
```

**3. Gdzie jest wynik i jak go otworzyć.** Strona leży w folderze `~/wrapped-youtube`. Uruchom podgląd:

```bash
python3 -m http.server 8000 --directory ~/wrapped-youtube
```

i otwórz w przeglądarce **<http://127.0.0.1:8000/>** → „Otwórz akta”. Podgląd zatrzymasz w terminalu
skrótem **Ctrl+C**. (Samo dwukrotne kliknięcie `index.html` nie wystarczy — przeglądarka blokuje
wtedy wczytanie danych; potrzebny jest ten mały lokalny serwer.)

Rok edycji domyślnie to bieżący rok; inny wybierzesz dopisując np. `--year 2025`.

## Przepis B — GitHub (publiczne repozytoria)

Nie potrzebujesz konta ani tokenu — fabryka czyta **wyłącznie publiczne** repozytoria (bez prywatnych i forków).
Podmień `TWOJ-LOGIN` na swój login z GitHuba:

```bash
python3 scripts/build_showcase.py --github-user TWOJ-LOGIN --out ~/wrapped-github
python3 -m http.server 8000 --directory ~/wrapped-github
```

Otwórz **<http://127.0.0.1:8000/>**.

**Opcjonalnie — token** (gdy masz dużo repozytoriów i GitHub zgłasza limit zapytań). Utwórz na
<https://github.com/settings/tokens> token **bez żadnych uprawnień** (fine-grained, „Public repositories”)
i ustaw go tylko w swoim terminalu — **nigdy nie wklejaj go do czatu ani do pliku**:

```bash
export GH_TOKEN=tu-wklej-token          # Windows PowerShell: $env:GH_TOKEN="tu-wklej-token"
python3 scripts/build_showcase.py --github-user TWOJ-LOGIN --out ~/wrapped-github-2
```

## Przepis C — dowolny plik CSV albo JSON

Prawie każda aplikacja (arkusz, Notion, tracker treningów, lista zadań, dziennik czytania) umie
wyeksportować dane do **CSV** albo **JSON**. Wystarczy w pliku **kolumna z datą**; przydają się też
„co” (np. tytuł), „w jakiej sprawie” (projekt, kategoria) i „ile” (minuty, km).

**1. Wyeksportuj dane** ze swojej aplikacji (zwykle *Eksport → CSV*) i zapisz np. w `~/moje-akta/eksport.csv`.

**2. Skopiuj gotowe mapowanie** z przykładów i zmień w nim nazwy kolumn na te z Twojego pliku:

```bash
mkdir -p ~/moje-akta
cp examples/any_file/treningi.mapping.json ~/moje-akta/mapowanie.json
```

Otwórz `~/moje-akta/mapowanie.json` w Notatniku / TextEdit i zmień nazwy kolumn w części `fields`.
Przykład dla pliku z kolumnami `Data;Godzina;Projekt;Zadanie;Minuty`:

```json
{
  "title": "Akta: dom i praca",
  "subject": {"one": "zadanie", "few": "zadania", "many": "zadań"},
  "fields": {"when": ["Data", "Godzina"], "item": "Zadanie", "group": "Projekt", "amount": "Minuty"},
  "amount_unit": "min",
  "when_format": "%d.%m.%Y %H:%M"
}
```

- `when` — kolumna z datą (albo dwie: data i godzina); `when_format` opisuje zapis daty
  (`%d.%m.%Y %H:%M` = `31.12.2026 18:30`; usuń tę linię, jeśli daty są jak `2026-12-31`).
- `item`, `group`, `amount` są opcjonalne — usuń linię, jeśli takiej kolumny nie masz.
- Wszystkie klucze opisuje [adapters/any_file/MAPPING.md](../adapters/any_file/MAPPING.md);
  drugi przykład (JSON w stylu Notion) to `examples/any_file/zadania.mapping.json`.

**3. Zbuduj stronę i otwórz ją:**

```bash
python3 scripts/build_showcase.py --any-file ~/moje-akta/eksport.csv --any-mapping ~/moje-akta/mapowanie.json --any-slug dom --out ~/moje-akta/strona
python3 -m http.server 8000 --directory ~/moje-akta/strona
```

Otwórz **<http://127.0.0.1:8000/any/>**. Fabryka sama wypisuje dokładne polecenie podglądu na końcu budowania.

**Co jest domyślnie ukryte.** Na stronie nie ma żadnych nazw z Twojego pliku: grupy (projekty,
kategorie, osoby) widać jako „Sprawa nr 1, 2…”, a pozycje (tytuły zadań, trasy) jako „Pozycja nr 1, 2…”.
Liczby, rankingi i wykresy zostają. Jeśli chcesz pokazać prawdziwe nazwy, dopisz do mapowania
(przed ostatnim `}` i po przecinku):

```json
  "privacy": {"publish_groups": true, "publish_items": true}
```

`publish_groups` odsłania nazwy grup, `publish_items` — tytuły pozycji. Potem zbuduj stronę ponownie
do **nowego** folderu (np. `--out ~/moje-akta/strona-2`).

## Przepis D — z agentem AI

Jeśli używasz agenta, który pracuje na plikach na Twoim komputerze (**Claude Code**, **Codex**,
**Hermes Agent**), otwórz w nim folder fabryki i wklej jedno z poleceń:

```text
Przeczytaj AGENTS.md i zrób mój Wrapped z pliku ~/Downloads/eksport.csv. Wynik zapisz w ~/moje-wrapped.
Zanim zbudujesz stronę, pokaż mi proponowane mapowanie; nazwy grup i pozycji zostaw ukryte.
```

```text
Przeczytaj AGENTS.md i zrób konektor do <nazwa narzędzia> według Connector Kit (connectors/CONTRACT.md).
Tylko metadane, token tylko ze zmiennej środowiskowej, wynik i strona poza repozytorium.
```

Agent ma w repozytorium instrukcje (AGENTS.md i skill `skills/wrapped-factory/`): pokaże próbkę pliku
z zamazanymi tekstami, zaproponuje mapowanie do akceptacji i zbuduje stronę w folderze poza repozytorium.
**Nie podawaj agentowi haseł ani tokenów w czacie.**

**Dla użytkowników Hermes Agent:** skill `wrapped-factory` działa tak samo — wystarczy napisać
„zrób mój Wrapped z pliku …”. Własne podsumowanie pracy z Hermesem zbudujesz z kopii bazy:
`cp ~/.hermes/state.db ~/kopia-state.db`, a potem
`python3 scripts/build_showcase.py --hermes-db ~/kopia-state.db --out ~/hermes-wrapped`.

---

## Prywatność w 5 punktach

1. **Wszystko dzieje się lokalnie.** Fabryka czyta plik na Twoim komputerze i zapisuje stronę na Twoim
   komputerze. Jedyny wyjątek to przepis B: pobiera publiczne dane z GitHuba (i nic tam nie wysyła).
2. **Strona nic nie wysyła.** Jest w pełni statyczna: bez zewnętrznych skryptów, czcionek i liczników.
3. **Własne wyniki nie wejdą do repozytorium.** Build odmawia zapisu w folderze fabryki i nie
   nadpisuje niepustego folderu.
4. **Sprawdź przed udostępnieniem.** Zanim komuś wyślesz albo opublikujesz stronę, uruchom strażnika:

   ```bash
   python3 scripts/publish_guard.py ~/moje-akta/strona
   ```

   `publish_guard: 0 naruszeń` = nie znalazł linków, e-maili, numerów telefonów, tokenów ani ścieżek
   systemowych. Strażnik nie zna Twoich danych — sam przejrzyj slajdy, czy chcesz je pokazać.
5. **Nigdy nie commituj swoich plików wejściowych** (eksportów, `takeout-….zip`, `state.db`,
   `events.jsonl`) do żadnego repozytorium. Trzymaj je poza folderem fabryki.

## Coś nie działa

| Komunikat | Co zrobić |
|---|---|
| `BŁĄD: … Archiwum ma historię w HTML. W Takeout wybierz „Format: JSON”…` | Takeout domyślnie eksportuje HTML. Zrób eksport ponownie, w kroku 5 przepisu A wybierz **JSON**. |
| `BŁĄD: potrzebny Python 3.11 lub nowszy` albo `SyntaxError` / `No module named 'zoneinfo'` | Masz za stary Python. Zainstaluj nowy z <https://www.python.org/downloads/> i sprawdź `python3 --version`. |
| `OSError: [Errno 98] Address already in use` (Mac: `Errno 48`, Windows: `10048`) | Port 8000 jest zajęty (np. poprzedni podgląd wciąż działa). Zamknij go **Ctrl+C** albo użyj innego portu: `python3 -m http.server 8001 --directory …` i otwórz `http://127.0.0.1:8001/`. |
| `Przekroczono limit zapytań GitHub API …` (GitHub) | GitHub bez tokenu pozwala na 60 zapytań na godzinę. Poczekaj godzinę albo ustaw token (przepis B, „Opcjonalnie”). |
| `… nie jest pusty — nie nadpisuję` | Podaj nowy folder w `--out` (np. dopisz `-2`). |
| `Mapowanie fields.…: nie ma kolumny „…”. Dostępne: …` | Nazwa kolumny w mapowaniu różni się od nagłówka pliku. Skopiuj nazwę dokładnie z listy „Dostępne”. |

---

Więcej szczegółów (wszystkie opcje, publikacja na GitHub Pages, konektory): [README](../README.md).
