# showcase/ — kuratorowane dane publicznej strony

GitHub Pages budują stronę poleceniem:

```bash
python3 scripts/build_showcase.py --published showcase --out dist
```

| Plik | Co robi |
|---|---|
| `hermes.json` | gotowy `data.json` z `adapters/hermes_state/extract.py` (prawdziwy sezon autora) — trafia 1:1 do `dist/hermes/` |
| `github.json` | opcjonalny `data.json` z `adapters/github_public/extract.py` (tylko publiczne repo) — trafia 1:1 do `dist/github/`; strażnik dopuszcza pod kluczem `url` wyłącznie `https://github.com/<user>/<repo>` tego samego użytkownika |
| `youtube.json` | **nie commitujemy** — YouTube na publicznej stronie zostaje fikcyjny (fixture); test pilnuje, że plik, jeśli jest, ma `synthetic: true` |
| `hermes_library.txt` | lokalna lista nazw skilli z własnej biblioteki autora (`--library-list`) — **ignorowana przez git** |
| `*_exclude.txt` | lokalne listy wykluczeń (nazwy kanałów / frazy tytułów) — **ignorowane przez git**, nigdy nie trafiają do repo |

Brak pliku `<teczka>.json` → ta teczka jest budowana z fikcyjnego fixture'a (oznaczenie „DANE TESTOWE”).

Każdy plik stąd przed kopiowaniem i cały wynik po buildzie przechodzą `scripts/publish_guard.py`
(fail-closed): żadnych linków do filmów, URL-i poza stroną kanału / repo GitHub pod kluczem `url`, ciągów ≥ 9 cyfr,
numerów telefonów, e-maili, tokenów, ścieżek systemowych, tuneli. Jeśli obok leży `<teczka>_exclude.txt`,
żadna nazwa z tej listy nie może się pojawić w danych ani w wyniku.

Przygotowanie `hermes.json` (na kopii bazy, prywatne frazy w pliku poza gitem):

```bash
python3 -I adapters/hermes_state/extract.py --db ~/kopia/state.db --out showcase/hermes.json \
    --skills-dir ~/.hermes/skills --plugins-dir ~/.hermes/plugins \
    --extra-skills-dir ~/.agents/skills --extra-skills-dir ~/.claude/skills \
    --library-list showcase/hermes_library.txt \
    --exclude-titles showcase/hermes_exclude.txt
python3 scripts/publish_guard.py showcase/hermes.json --exclude-list showcase/hermes_exclude.txt
```

`--skills-dir` + pliki pochodzenia Hermesa (`.bundled_manifest`, `.hub/lock.json`, `.usage.json`) dają
klucz `skills_origin` i slajd „Twój podpis pod nakazem” (strona ma wtedy 13 slajdów, katalog liczy to sam).
`--extra-skills-dir` (można powtarzać) wskazuje dodatkowe katalogi skilli zainstalowanych ręcznie, np. przez
`npx … skills install` — wszystko stamtąd liczy się jako „zainstalowane na polecenie” (data = data katalogu).
Skill bez metryki i bez autora: w katalogu kategorii (`skills/<kategoria>/<nazwa>/`) → napisał go Hermes,
na najwyższym poziomie → przyniesiony z zewnątrz.
`--plugins-dir` dolicza wtyczki (bez wtyczek dostawców: „directsdk”/„subscription” w nazwie).
`--library-list` to prywatny plik (jedna nazwa skilla na linię) z nazwami skilli z własnej biblioteki
autora — leży w `showcase/hermes_library.txt`, który jest w `.gitignore`. Do JSON-a trafiają tylko liczby,
top 3 na kubełek i lista świadomie zainstalowanych skilli/wtyczek, nie pełna lista biblioteki.
Przed commitem przejrzyj `skills_origin.installed` i `top_used` — to nazwy, które będą publiczne.
