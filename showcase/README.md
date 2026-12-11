# showcase/ — kuratorowane dane publicznej strony

GitHub Pages budują stronę poleceniem:

```bash
python3 scripts/build_showcase.py --published showcase --out dist
```

| Plik | Co robi |
|---|---|
| `hermes.json` | gotowy `data.json` z `adapters/hermes_state/extract.py` (prawdziwy sezon autora) — trafia 1:1 do `dist/hermes/` |
| `youtube.json` | **nie commitujemy** — YouTube na publicznej stronie zostaje fikcyjny (fixture); test pilnuje, że plik, jeśli jest, ma `synthetic: true` |
| `*_exclude.txt` | lokalne listy wykluczeń (nazwy kanałów / frazy tytułów) — **ignorowane przez git**, nigdy nie trafiają do repo |

Brak pliku `<teczka>.json` → ta teczka jest budowana z fikcyjnego fixture'a (oznaczenie „DANE TESTOWE”).

Każdy plik stąd przed kopiowaniem i cały wynik po buildzie przechodzą `scripts/publish_guard.py`
(fail-closed): żadnych linków do filmów, URL-i poza stroną kanału pod kluczem `url`, ciągów ≥ 9 cyfr,
numerów telefonów, e-maili, tokenów, ścieżek systemowych, tuneli. Jeśli obok leży `<teczka>_exclude.txt`,
żadna nazwa z tej listy nie może się pojawić w danych ani w wyniku.

Przygotowanie `hermes.json` (na kopii bazy, prywatne frazy w pliku poza gitem):

```bash
python3 -I adapters/hermes_state/extract.py --db ~/kopia/state.db --out showcase/hermes.json \
    --exclude-titles showcase/hermes_exclude.txt
python3 scripts/publish_guard.py showcase/hermes.json --exclude-list showcase/hermes_exclude.txt
```
