# Konektor `git_local`

Dostęp: **local** — dowolne lokalne repozytorium git, przez `git log` (tylko odczyt, bez sieci).
Kontrakt: [`connectors/CONTRACT.md`](../CONTRACT.md). Zbudowany szkieletem Connector Kit
(`python3 -I scripts/new_connector.py git_local --access local`), potem uzupełnione `fetch()` i `to_events()`.

Zdarzenie = commit (bez merge'y):

| Pole | Skąd |
|---|---|
| `when` | czas autora `%aI` — ISO 8601 z jego strefą |
| `group` | najczęściej dotykany katalog najwyższego poziomu (`--name-only`); pliki w korzeniu → „(katalog główny)”; remis → alfabetycznie |
| `amount` | liczba zmienionych plików |
| `item` | brak (`null`) — konektor nie pobiera wiadomości |

## Uruchomienie

```bash
python3 -I connectors/git_local/connector.py --repo ~/kod/projekt --author "Imię" --out /prywatny/katalog/events.jsonl --dry-run
python3 -I connectors/git_local/connector.py --repo ~/kod/projekt --author "Imię" --out /prywatny/katalog/events.jsonl [--since 2026-01-01]
python3 -I scripts/check_connector.py connectors/git_local --events /prywatny/katalog/events.jsonl --sample 5
python3 scripts/build_showcase.py --any-file /prywatny/katalog/events.jsonl \
    --any-mapping connectors/STANDARD.mapping.json --any-slug git-local --out /prywatny/katalog/strona
```

`--author` to wzorzec `git log --author` (dopasowuje imię albo e-mail w git); sama wartość nigdy nie trafia
do wyniku. Bez `--author` — commity wszystkich autorów. `--input fixture.json` = tryb offline (testy).

## Prywatność

Czyta tylko: czas autora i ścieżki zmienionych plików (zapisywany jest wyłącznie katalog najwyższego poziomu).
Celowo nie czyta: wiadomości commitów, nazwisk i e-maili autorów, hashy, zawartości plików i diffów, zdalnych
repozytoriów. Nazwa katalogu, która wygląda jak e-mail, URL, numer albo token, staje się „(inny katalog)”.
