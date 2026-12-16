# Wrapped Factory — akta w stylu noir

**▶ Na żywo: https://konp969.github.io/wrapped-factory/** (Hermes i GitHub: prawdziwe, kuratorowane dane autora; YouTube i Dowolne akta: dane fikcyjne)

**▶ Nie programujesz? Zacznij tutaj: [docs/JAK-ZACZAC.md](docs/JAK-ZACZAC.md)** — instalacja Pythona, pobranie fabryki
i cztery przepisy krok po kroku (YouTube z Takeout, GitHub, dowolny plik CSV/JSON, z agentem AI).

![Katalog](evidence/catalog-desktop.png)

| YouTube Wrapped (fikcyjne) | Hermes Wrapped (autor) | GitHub Wrapped (autor) | Dowolne akta (fikcyjne) |
|---|---|---|---|
| ![YouTube Wrapped](evidence/youtube-desktop-1.png) | ![Hermes Wrapped](evidence/hermes-desktop-1.png) | ![GitHub Wrapped](evidence/github-desktop-1.png) | ![Dowolne akta](evidence/any-desktop-1.png) |

Pełnoekranowe podsumowania „Wrapped” w stylu filmu noir — wielkie filmowe tytuły, czerwona
pieczątka, slajd po slajdzie — budowane **lokalnie** z Twoich eksportów, jako w pełni statyczna strona.

| Showcase | Źródło | Slajdy |
|---|---|---|
| **YouTube Wrapped** | Google Takeout (historia YouTube, JSON) | 25: część I — całe akta (9), przerywnik „Rok 2026”, część II — rok (15: rytuał, quiz, kanał miesiąca, typ widza…) |
| **Hermes Wrapped** | lokalna baza Hermes `state.db` (tylko odczyt) | 12–13: sezon pracy z agentem (narzędzia, modele, godziny, skąd się wzięły skille, ty kontra automaty, typ detektywa) |
| **GitHub Wrapped** | publiczne repozytoria GitHub przez REST — **wyłącznie publiczne** (bez prywatnych i forków) | 12: kronika commitów, pierwsze repo, podejrzany nr 1, języki, seria i rekordowy dzień, zegar, repo miesiąca, nowe repo, quiz, typ programisty |
| **Dowolne akta** | dowolny CSV/TSV/JSON/JSONL + plik mapowania; na stronie dwie fikcyjne teczki z przełącznikiem: `treningi.csv` i `zadania.json` (eksport w stylu Notion) | tyle, ile sekcji plik umie zasilić (treningi 25, zadania 24 — bez kolumny „ile” znika „Rachunek”); slajd 2 „Rozdział 0 · Jak czytamy plik” pokazuje typ pliku, zamazane kolumny i mapowanie |

Przykład YouTube jest **fikcyjny** (oznaczony „DANE TESTOWE”, kanały bez linków do youtube.com).
Teczki Hermes i GitHub na publicznej stronie pokazują **prawdziwe, kuratorowane dane autora**
(`showcase/hermes.json`, `showcase/github.json`); bez tych plików też byłyby fikcyjne.

### Tryb publikacji

`python3 scripts/build_showcase.py --published showcase --out dist` (tak budują GitHub Pages) kopiuje
`showcase/<teczka>.json` 1:1 do `dist/<teczka>/data.json` zamiast generować fixture; brakujący plik →
fikcyjny przykład dla tej teczki. Każdy plik i cały wynik przechodzą `scripts/publish_guard.py`
(fail-closed, reguły strukturalne). Prywatne listy wykluczeń (`showcase/*_exclude.txt`) są ignorowane przez git — szczegóły w `showcase/README.md`.

## Demo w 30 sekund

Wymagania: Python 3.11+ (tylko biblioteka standardowa). Bez npm, bez kont, bez sieci.

```bash
python3 scripts/build_showcase.py --out dist
python3 -m http.server 8799 --bind 127.0.0.1 --directory dist
# otwórz http://127.0.0.1:8799/
```

`dist/` to gotowa strona statyczna: `index.html` (katalog z czterema teczkami), `youtube/`, `hermes/`, `github/`,
`any/` (Dowolne akta: `any/treningi/` i `any/zadania/` z `data.json` + oczyszczonym `mapping.json` — same nazwy kolumn,
zero wierszy) oraz instrukcje `make-youtube.html` / `make-hermes.html` / `make-github.html` / `make-any.html`. Teczki mają ten sam noir,
różnią się tylko subtelnym odcieniem (zmienne CSS `--acc`/`--paper`): Hermes — czerwień pieczątki,
YouTube — odrobinę cieplejsza czerwień i sepiowy papier, GitHub — stalowoniebieski akcent i chłodniejszy papier, Dowolne akta — przygaszona oliwka. Same ścieżki względne, CSP w `<meta>`,
zero zewnętrznych zasobów — można ją wrzucić np. na GitHub Pages (jest `.nojekyll`).

## Zrób własny — YouTube {#youtube}

1. [takeout.google.com](https://takeout.google.com) → tylko „YouTube i YouTube Music” → w danych YouTube
   zostaw **historię** → w „Formaty” ustaw historię na **JSON** (HTML nie zadziała) → pobierz `.zip`.
2. Zbuduj stronę do **pustego katalogu poza repozytorium**:

   ```bash
   python3 scripts/build_showcase.py --youtube ~/Pobrane/takeout.zip --out ~/wrapped-prywatne
   python3 -m http.server 8000 --bind 127.0.0.1 --directory ~/wrapped-prywatne
   ```

   Rok edycji to domyślnie bieżący rok (`--year 2026` żeby wymusić); bez danych z tego roku strona
   pokazuje ostatnie 12 miesięcy. Strefa czasowa: `--tz Europe/Warsaw`.

## Zrób własny — GitHub {#github}

```bash
export GH_TOKEN=…   # opcjonalnie: tylko na limit zapytań (bez tokenu 60/h); nigdy nie trafia do plików
python3 -I adapters/github_public/extract.py --user TWOJ-LOGIN --dump ~/gh-zrzut --out ~/gh-data.json
python3 scripts/build_showcase.py --github-input ~/gh-zrzut --out ~/github-prywatne   # albo --github-user LOGIN
```

Pobierane są tylko publiczne endpointy (`/users/{u}`, `/users/{u}/repos`, `/repos/{u}/{r}/languages`,
`/repos/{u}/{r}/commits?author={u}`) — nigdy `/user`, `/search`, zdarzenia ani GraphQL (sumy z
`contributionsCollection` obejmują prywatne repo). Z commitów zapisywana jest wyłącznie data autora;
treści commitów, e-maile, SHA — nigdzie. `--github-exclude-repos plik.txt` ukrywa wybrane repo,
`--year` wybiera rok edycji. Zrzut (`--dump`) pozwala przeliczać offline.

## Zrób własny — Hermes {#hermes}

```bash
cp ~/.hermes/state.db ~/kopia-state.db      # pracuj na kopii
python3 scripts/build_showcase.py --hermes-db ~/kopia-state.db \
    --hermes-skills-dir ~/.hermes/skills --hermes-plugins-dir ~/.hermes/plugins \
    --out ~/hermes-wrapped-prywatne
```

**Pochodzenie skilli** (slajd „Twój podpis pod nakazem”, opcjonalny). Gdy katalog skilli ma pliki
Hermesa `.bundled_manifest`, `.hub/lock.json` albo `.usage.json`, każdy *aktywny* skill (SKILL.md poza
ukrytymi katalogami typu `.archive/`) trafia do dokładnie jednego kubełka — pierwsza pasująca reguła wygrywa:

1. **zainstalowane** — wpis w `.hub/lock.json` albo `created_by: installed` w `.usage.json`;
2. **fabryczne** — nazwa w `.bundled_manifest` (przyszły z Hermesem);
3. **biblioteka** — nazwa w prywatnym pliku `--hermes-library-list` (jedna nazwa na linię; Twoja własna biblioteka skilli);
4. **Hermes sam** — `created_by: agent`;
5. bez `created_by`: autor we frontmatterze zawiera „Hermes” → Hermes sam; brak autora albo obcy autor → zainstalowane.

Wtyczki z `--hermes-plugins-dir` liczą się osobno jako zainstalowane (pomijane są wtyczki dostawców
z „directsdk”/„subscription” w nazwie). Do `data.json` trafiają tylko liczby, top 3 na kubełek, liczba
skilli agenta zarchiwizowanych przez kuratora i pełna lista świadomie zainstalowanych — nigdy pełna
lista biblioteki ani skilli agenta. Bez plików pochodzenia slajd znika (strona ma 12 slajdów).

Baza jest otwierana w trybie `mode=ro`. Czytane są tylko kolumny wymienione w
`adapters/hermes_state/extract.py` (metadane sesji, role i nazwy narzędzi) — nigdy treść wiadomości,
rozumowanie, prompty, identyfikatory czatów. Tytuły rozmów przechodzą filtr (e-maile, linki, numery,
klucze, „hasło”, „token”… odpadają); prywatne frazy trzymaj w pliku poza repo i podaj
`--hermes-exclude-titles plik.txt` (podciąg, bez wielkości liter; tytuł znika, statystyki zostają).
Wszystkie tytuły naraz ukryje sam ekstraktor: `python3 -I adapters/hermes_state/extract.py --db KOPIA.db
--out data.json --hide-titles` — tytuły spraw i najdłuższej sesji stają się „Sprawa nr N”, liczby zostają.

Wykluczenia YouTube (przed całą agregacją — sumy, rankingi, quiz liczą się, jakby rekordów nie było):
`--youtube-exclude-channels kanaly.txt` (dokładna nazwa kanału na linię) i `--youtube-exclude-titles frazy.txt`
(podciąg tytułu). Same ekstraktory przyjmują `--exclude-channels` / `--exclude-titles`.

Można podać oba wejścia naraz (`--youtube … --hermes-db …`) — katalog pokaże wtedy dwie teczki.

## Dowolne akta — podłącz prawie wszystko {#dowolne-akta}

Nie trzeba adaptera na każdą aplikację: wyeksportuj dane z dowolnego narzędzia do **CSV/TSV/JSON/JSONL**,
napisz krótkie mapowanie (która kolumna to „kiedy”, „co”, „w jakiej sprawie”, „ile”) i uruchom:
`python3 scripts/build_showcase.py --any-file eksport.csv --any-mapping mapowanie.json --out ~/akta-prywatne`.
Powstaje gotowa strona jednej teczki `~/akta-prywatne/any/` (dane w `any/akta/`, nazwę zmienia `--any-slug`);
skrypt wypisuje polecenie podglądu: `python3 -m http.server 8000 --directory ~/akta-prywatne`, potem
http://127.0.0.1:8000/any/. W katalogu demo ta sama strona `themes/noir/any/` to teczka IV — przełącza dwa
fikcyjne pliki z `examples/any_file/` i pokazuje, jak każdy został przeczytany.
Agent ze skillem `wrapped-factory` naszkicuje mapowanie z próbki pliku (tekst pozycji zamaskowany) i da Ci je do akceptacji.
Schemat, reguły czasu i prywatności: [adapters/any_file/MAPPING.md](adapters/any_file/MAPPING.md); fikcyjne przykłady: `examples/any_file/`.

**Co jest domyślnie ukryte.** Bez sekcji `privacy` w mapowaniu na stronie nie ma żadnych nazw z pliku:
pozycje (tytuły zadań, trasy) to „Pozycja nr 1, 2…”, a grupy (projekty, kategorie, osoby) to „Sprawa nr 1, 2…”
(numer = miejsce w rankingu; quiz znika). Prawdziwe nazwy pokażesz świadomie, dopisując do mapowania
`"privacy": {"publish_groups": true}` (grupy) i/lub `"publish_items": true` (pozycje). Przykłady robią to jawnie:
`treningi.mapping.json` — grupy i pozycje, `zadania.mapping.json` — tylko grupy. To samo dotyczy konektorów:
`connectors/STANDARD.mapping.json` ukrywa grupy, opt-in opisuje [connectors/CONTRACT.md](connectors/CONTRACT.md).

## Podłącz dowolne narzędzie — Connector Kit {#konektory}

Gdy narzędzie nie ma wygodnego eksportu albo chcesz pobierać dane regularnie, napisz **konektor**:
mały program, który przez API, serwer MCP, eksport albo dane lokalne zapisuje `events.jsonl` —
zdarzenia z datą (`when`), opcjonalnie „co” (`item`, domyślnie maskowane), „w jakiej sprawie” (`group`)
i „ile” (`amount`). Ten plik bez zmian czyta silnik Dowolne akta ze wspólnym
[`connectors/STANDARD.mapping.json`](connectors/STANDARD.mapping.json). Trzy kroki:

```bash
python3 -I scripts/new_connector.py moj_tracker --access api        # 1. szkielet: api | mcp | export | local
#                                                                    # 2. uzupełnij fetch() — tylko metadane
python3 -I connectors/moj_tracker/connector.py --out ~/akta-prywatne/events.jsonl --dry-run
python3 -I connectors/moj_tracker/connector.py --out ~/akta-prywatne/events.jsonl
python3 -I scripts/check_connector.py connectors/moj_tracker --events ~/akta-prywatne/events.jsonl --sample 5   # 3. sprawdź
python3 scripts/build_showcase.py --events ~/akta-prywatne/events.jsonl --any-slug moj-tracker --out ~/akta-prywatne/strona
```

Szkielet daje gotowe CLI (`--out`, `--since`, `--until`, `--dry-run`), przykład dostępu dla wybranego
trybu (API: `urllib` + token ze zmiennej środowiskowej + paginacja; MCP: agent zapisuje wynik narzędzia MCP
do pliku, konektor go normalizuje; eksport: plik; lokalnie: SQLite tylko do odczytu albo katalog),
fikcyjny fixture i test, który przechodzi od razu. `check_connector.py` sprawdza schemat, prywatność
(e-maile, URL-e, numery, tokeny, identyfikatory, tekst > 120 znaków) i to, czy Dowolne akta coś z tego
pokażą; nigdy nie wypisuje wartości. Kontrakt: [connectors/CONTRACT.md](connectors/CONTRACT.md).

Nie musisz pisać kodu sam: agent (Hermes, Claude Code, Codex) ze skillem `wrapped-factory` przeprowadzi
krótki wywiad i zbuduje konektor według przepisu „Nowy konektor do dowolnego narzędzia”
([skills/wrapped-factory/SKILL.md](skills/wrapped-factory/SKILL.md); wskaźnik w [AGENTS.md](AGENTS.md)).

Dowód: [`connectors/git_local`](connectors/git_local/) — commity z **dowolnego lokalnego repozytorium git**
(czas, najczęściej zmieniany katalog, liczba plików; bez wiadomości, autorów, e-maili i hashy), zbudowany
właśnie tym szkieletem. **Uczciwie:** konektory działają lokalnie albo przez agenta na Twoim komputerze —
nie z publicznej strony; w repo jest dziś jeden prawdziwy konektor (`git_local`), reszta to szkielet do
wypełnienia. `--events` to skrót dla `--any-file … --any-mapping connectors/STANDARD.mapping.json`; wynik to strona
`any/` jak przy każdym własnym pliku.

## Zasady prywatności

- Własne dane: build **odmawia** zapisu w repozytorium i **nigdy nie nadpisuje** niepustego katalogu.
  Tryb demo czyści katalog wyjściowy tylko, gdy ma znacznik poprzedniego builda demo.
- YouTube: w `data.json` są agregaty, tytuły filmów i nazwy kanałów; bez adresów i ID filmów, bez
  wyszukiwanych fraz. Jedyny dozwolony URL to strona kanału (`/channel/UC…`), i tylko dla danych
  prawdziwych. Reklamy są odsiewane. `assert_no_urls` zatrzymuje zapis przy każdym innym wycieku.
- `.gitignore` wyklucza `dist/`, `inputs/`, `private/`, `state/`, `*.zip`, `*.db`, `data.json`, `events.jsonl`.
- `tests/test_privacy.py` + `scripts/publish_guard.py`: reguły strukturalne dla `showcase/` i `dist/`
  (żadnych linków do filmów, URL-i poza stroną kanału, ciągów ≥ 9 cyfr, telefonów, e-maili, tokenów,
  ścieżek systemowych, tuneli; nazwy z lokalnych list wykluczeń nigdzie). YouTube zostaje fikcyjny.
  Prawdziwe nazwy kanałów nie są zapisane w repo: skan używa lokalnej, ignorowanej przez git
  `showcase/youtube_exclude.txt` (bez niej ten jeden test jest pomijany z komunikatem).
- `scripts/scan_changes.py` (krok CI): te same wzorce — tunele, ścieżki systemowe, tokeny, e-maile —
  w liniach **dodanych przez nowe commity** (push/PR), więc sekret dodany i zaraz usunięty też zostanie złapany.

## Struktura

```
adapters/youtube_takeout/   extract.py (Takeout → data.json), make_fixture.py (syntetyczny Takeout)
adapters/hermes_state/      extract.py (state.db → data.json), make_fixture.py (syntetyczna baza), title_denylist.txt
adapters/any_file/          extract.py (dowolny CSV/JSON + mapowanie → data.json), make_fixture.py, MAPPING.md
connectors/                 Connector Kit: CONTRACT.md, _kit.py, STANDARD.mapping.json, git_local/ (konektor-dowód)
scripts/new_connector.py    szkielet konektora (api | mcp | export | local) + test
scripts/check_connector.py  walidator konektora: schemat, prywatność, przebieg Dowolnych akt
examples/any_file/          fikcyjne eksporty z mapowaniami (treningi.csv, zadania.json)
themes/noir/youtube|hermes  index.html, app.js, style.css — oryginalne strony, vanilla JS, ścisły CSP
themes/noir/any/            ogólna strona Dowolnych akt: slajdy z `available`, przełącznik teczek, slajd mapowania
themes/noir/catalog/        katalog i strony „Zrób własny”
scripts/build_showcase.py   build statyczny (demo, publikacja z showcase/ albo własne dane)
scripts/publish_guard.py    strażnik publikacji (struktura, nie treść) — używany przez build i testy
showcase/                   kuratorowane data.json publicznej strony (README w środku)
scripts/screenshots.py      zrzuty slajdów przez lokalny headless Chromium
scripts/contact_sheets.py   arkusze kontaktowe (HTML + Chromium, bez PIL)
skills/wrapped-factory/     przenośny skill: wywiad → źródło → adapter → build → weryfikacja
tests/                      unittest (ekstraktory, fixture'y, build, strony w Chromium, prywatność)
evidence/                   arkusze kontaktowe desktop 1440×900 i mobile 390×844
```

## Testy i weryfikacja

```bash
python3 -m unittest discover -s tests -v          # testy stron w Chromium pomijane, gdy brak przeglądarki
python3 scripts/build_showcase.py --out dist
python3 -m http.server 8799 --bind 127.0.0.1 --directory dist &
python3 scripts/screenshots.py --url http://127.0.0.1:8799/youtube/ --out /tmp/s/yt --slides 25 --quiz 14 --size 1440,900
python3 scripts/screenshots.py --url http://127.0.0.1:8799/hermes/  --out /tmp/s/h  --slides 13 --quiz 12 --size 390,844   # demo: 13 slajdów
python3 scripts/contact_sheets.py --screens /tmp/s/yt --out evidence --prefix youtube-desktop --layout grid
```

Każda strona slajdów obsługuje `?static=1` (bez animacji), `?slide=N`, `?reveal=1` (quiz) i
`?check=1` (raport elementów wystających poza slajd).

---

## English summary

Wrapped Factory builds noir-styled, full-screen "Wrapped" recaps from your own exports, fully locally,
as a static site (relative paths, meta CSP, no external requests, GitHub Pages-ready). Two showcases:
**YouTube Wrapped** (Google Takeout JSON, 25 slides: all-time archive + current year) and
**Hermes Wrapped** (a Hermes agent `state.db`, opened read-only, 12 slides + an optional skill-provenance slide: skills you installed vs ones Hermes wrote itself vs bundled). The demo uses fictional
fixture data: `python3 scripts/build_showcase.py --out dist`. The public site is built with
`--published showcase`, which copies curated aggregate JSON (`showcase/hermes.json`) instead of a fixture
and runs a structural publish guard; YouTube stays fictional. For your own data pass
`--youtube takeout.zip` and/or `--hermes-db state.db` with an empty `--out` directory outside the repo
(the builder refuses in-repo output and never overwrites a non-empty directory). Python stdlib +
vanilla JS only. Tests: `python3 -m unittest discover -s tests`. License: MIT.

**Connector Kit:** to connect any tool (API, MCP server, export or local data), scaffold with
`scripts/new_connector.py NAME --access api|mcp|export|local`, fill in `fetch()` (metadata only), and validate with
`scripts/check_connector.py`; the resulting `events.jsonl` feeds the generic "Dowolne akta" engine unchanged via
`connectors/STANDARD.mapping.json`. Proof: `connectors/git_local` (commit timestamps from any local git repo).
Connectors run locally or through your agent, never from the public page. See `connectors/CONTRACT.md` and `AGENTS.md`.
