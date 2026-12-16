#!/usr/bin/env python3
"""Dwa fikcyjne eksporty + mapowania dla „Dowolnych akt” (examples/any_file/).

NIE są to prawdziwe dane. Wszystko jest wymyślone i generowane deterministycznie (stałe ziarno),
więc wynik jest identyczny przy każdym uruchomieniu (test porównuje go z plikami w repo).

  treningi.csv  — dziennik treningów z arkusza (separator „;”, daty DD.MM.RRRR, osobna kolumna godziny,
                  przecinek dziesiętny); 2024 – lis 2026; rytuał: „Poranna pętla” w grupie „Bieg”.
  zadania.json  — eksport w stylu Notion API ({"results": [...]}, created_time ISO w UTC, właściwości
                  w „properties”, projekt jako relacja-lista); 2025 – lis 2026; filtr Status = Done;
                  co poniedziałek „Cotygodniowy przegląd” w projekcie „Admin” (rytuał; tytuły ukryte).

Obok leży znacznik HERMES-SYNTHETIC-FIXTURE.txt — ekstraktor oznacza wtedy wynik jako DANE TESTOWE.

Użycie:  python3 adapters/any_file/make_fixture.py [--out examples/any_file]
"""
import argparse
import json
import random
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

MARKER_NAME = "HERMES-SYNTHETIC-FIXTURE.txt"
MARKER_TEXT = "Fikcyjne przykłady wygenerowane przez adapters/any_file/make_fixture.py — nie są to prawdziwe dane.\n"
WAW = ZoneInfo("Europe/Warsaw")
END = date(2026, 11, 28)

TRENINGI_MAPPING = {
    "title": "Akta: treningi",
    "subject": {"one": "trening", "few": "treningi", "many": "treningów"},
    "fields": {"when": ["data", "godzina"], "item": "trasa", "group": "aktywnosc", "amount": "czas_min"},
    "amount_unit": "min",
    "when_format": "%d.%m.%Y %H:%M",
    "privacy": {"publish_items": True, "publish_groups": True},
}
ZADANIA_MAPPING = {
    "title": "Akta: zadania",
    "subject": {"one": "zadanie", "few": "zadania", "many": "zadań"},
    "records_path": "results",
    "fields": {"when": "created_time", "item": "properties.Nazwa", "group": "properties.Projekt"},
    "filters": [{"field": "properties.Status", "in": ["Done"]}],
    "privacy": {"publish_items": False, "publish_groups": True},
}


def _days(start, end):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def treningi(rng):
    """Wiersze CSV: data;godzina;aktywnosc;trasa;czas_min;dystans_km;tetno_sr."""
    rows = []
    for d in _days(date(2024, 1, 3), END):
        summer = d.month in (5, 6, 7, 8, 9)
        growth = 1 + 0.12 * (d.year - 2024)
        wd = d.weekday()
        p = (0.66 if wd in (1, 3, 5) else 0.50 if wd == 6 else 0.36) * growth
        if d.month in (12, 1) and rng.random() < 0.3:
            p *= 0.5                                            # zimowe lenistwo
        if rng.random() > p:
            continue
        r = rng.random()
        winter = d.month in (11, 12, 1, 2)
        weights = [("Bieg", 0.32 if summer or winter else 0.50), ("Rower", 0.42 if summer else 0.04),
                   ("Siłownia", 0.40 if winter else 0.10), ("Joga", 0.08), ("Basen", 0.07 if summer else 0.12),
                   ("Spacer z kijkami", 0.03)]
        tot = sum(w for _, w in weights)
        acc, act = 0.0, "Bieg"
        for a, w in weights:
            acc += w / tot
            if r < acc:
                act = a
                break
        hour = rng.choice([16, 17, 18, 19, 20, 21])
        dist = None
        if act == "Bieg":
            if wd == 6 and rng.random() < 0.4:
                trasa, mins, hour = "Długie wybieganie", rng.randint(80, 115), rng.choice([8, 9, 10])
            elif rng.random() < 0.82:
                trasa, mins, hour = "Poranna pętla", rng.randint(34, 46), 6
            else:
                trasa, mins = rng.choice(["Las Kabacki", "Wał nad rzeką", "Interwały na stadionie"]), rng.randint(40, 60)
            dist = mins / rng.uniform(5.4, 6.4)
        elif act == "Rower":
            trasa, mins = rng.choice(["Do pracy", "Do pracy", "Pętla przez sady", "Szuter za miastem"]), rng.randint(35, 130)
            dist = mins / 60 * rng.uniform(18, 26)
            if trasa == "Do pracy":
                hour = 7
        elif act == "Siłownia":
            trasa, mins = rng.choice(["Góra", "Dół", "Całe ciało"]), rng.randint(50, 75)
        elif act == "Joga":
            trasa, mins = rng.choice(["Joga wieczorna", "Joga wieczorna", "Rozciąganie"]), rng.randint(20, 40)
            hour = rng.choice([20, 21, 21])
        elif act == "Basen":
            trasa, mins = "Kryta pływalnia", rng.randint(30, 50)
            dist = mins / 60 * rng.uniform(1.6, 2.2)
        else:
            trasa, mins = rng.choice(["Park miejski", "Nad stawami"]), rng.randint(45, 90)
            dist = mins / 60 * rng.uniform(4.5, 5.5)
        minute = rng.randint(0, 59)
        rows.append([d.strftime("%d.%m.%Y"), f"{hour:02d}:{minute:02d}", act, trasa, str(mins),
                     f"{dist:.1f}".replace(".", ",") if dist else "", str(rng.randint(118, 158))])
    head = ["data", "godzina", "aktywnosc", "trasa", "czas_min", "dystans_km", "tetno_sr"]
    return "\n".join(";".join(r) for r in [head] + rows) + "\n"


PROJECTS = [  # (nazwa, od, do, waga, tytuły)
    ("Remont kuchni", date(2025, 1, 10), date(2025, 6, 20), 1.2,
     ["Wycena płytek", "Zamówić fronty", "Umówić hydraulika", "Wybrać baterię", "Odebrać blat", "Fugowanie"]),
    ("Strona dla piekarni", date(2025, 3, 1), date(2025, 10, 31), 1.0,
     ["Makieta strony głównej", "Zdjęcia chleba", "Cennik", "Formularz zamówień", "Poprawki od klienta"]),
    ("Przeprowadzka", date(2025, 8, 20), date(2025, 12, 10), 1.4,
     ["Kartony", "Przepisać liczniki", "Wynająć bus", "Zmiana adresu w banku", "Pakowanie książek"]),
    ("Książka kucharska", date(2026, 1, 5), date(2026, 11, 28), 1.1,
     ["Rozdział o zupach", "Test przepisu", "Sesja zdjęciowa", "Korekta rozdziału", "Spis treści"]),
    ("Ogród", date(2025, 3, 15), date(2025, 6, 30), 0.6, ["Siew pomidorów", "Przyciąć żywopłot", "Kompostownik"]),
    ("Ogród", date(2026, 3, 15), date(2026, 7, 15), 0.7, ["Siew pomidorów", "Podlewanie kropelkowe", "Grządka ziół"]),
    ("Kurs hiszpańskiego", date(2026, 2, 1), date(2026, 9, 30), 0.8, ["Lekcja", "Słówka", "Zadanie domowe"]),
    ("Admin", date(2025, 1, 2), END, 0.2, ["Faktury", "Opłacić rachunki", "Przegląd auta", "Ubezpieczenie"]),
]


def _page_id(rng):
    """UUID w stylu Notion, bez ≥ 9 cyfr z rzędu (strażnik publikacji traktuje je jak numery)."""
    while True:
        h = "%032x" % rng.getrandbits(128)
        pid = f"{h[:8]}-{h[8:12]}-4{h[13:16]}-a{h[17:20]}-{h[20:]}"
        if not re.search(r"\d{9,}", pid):
            return pid


def zadania(rng):
    """Eksport w stylu Notion: {"object": "list", "results": [...], "has_more": false}."""
    pages = []

    def page(d, project, title, done_p):
        hh = rng.choice([8, 9, 9, 10, 11, 13, 14, 15, 16, 17, 20])
        local = datetime(d.year, d.month, d.day, hh, rng.randint(0, 59), tzinfo=WAW)
        t = local.astimezone(timezone.utc)
        status = "Done" if rng.random() < done_p else rng.choice(["In progress", "Not started"])
        pages.append({
            "object": "page",
            "id": _page_id(rng),
            "created_time": t.strftime("%Y-%m-%dT%H:%M:00.000Z"),
            "properties": {"Nazwa": title, "Status": status, "Projekt": [project],
                           "Priorytet": rng.choice(["Wysoki", "Średni", "Niski"])},
        })

    for d in _days(date(2025, 1, 2), END):
        age = (END - d).days
        done_p = 0.5 if age < 30 else 0.82
        if d.weekday() == 0 and rng.random() < 0.95:
            page(d, "Admin", "Cotygodniowy przegląd", 0.97)
        weekend = d.weekday() >= 5
        for name, a, b, w, titles in PROJECTS:
            if a <= d <= b and rng.random() < w * (0.25 if weekend else 0.55) / 1.6:
                page(d, name, rng.choice(titles) + ("" if rng.random() < 0.5 else f" ({rng.randint(2, 9)})"), done_p)
    pages.sort(key=lambda p: p["created_time"], reverse=True)      # API zwraca od najnowszych
    return {"object": "list", "results": pages, "next_cursor": None, "has_more": False}


def write(out, seed=11):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    (out / "treningi.csv").write_text(treningi(rng), encoding="utf-8", newline="\n")
    (out / "zadania.json").write_text(json.dumps(zadania(rng), ensure_ascii=False, indent=1) + "\n",
                                      encoding="utf-8", newline="\n")
    for name, m in (("treningi.mapping.json", TRENINGI_MAPPING), ("zadania.mapping.json", ZADANIA_MAPPING)):
        (out / name).write_text(json.dumps(m, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    (out / MARKER_NAME).write_text(MARKER_TEXT, encoding="utf-8", newline="\n")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Fikcyjne przykłady dla adapters/any_file")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[2] / "examples" / "any_file"))
    ap.add_argument("--seed", type=int, default=11)
    a = ap.parse_args(argv)
    out = write(a.out, a.seed)
    print(f"{out}: treningi.csv, zadania.json + mapowania (DANE TESTOWE)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
