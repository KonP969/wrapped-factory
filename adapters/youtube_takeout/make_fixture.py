#!/usr/bin/env python3
"""Syntetyczny eksport Google Takeout (YouTube → historia, JSON) do testów i podglądu.

NIE są to prawdziwe dane. Kanały i tytuły są wymyślone; ID filmów są losowe.
Archiwum zawiera plik-znacznik `Takeout/HERMES-SYNTHETIC-FIXTURE.txt`, po którym
ekstraktor oznacza wynik jako „DANE TESTOWE”.

Użycie (wrapped-factory):
  python3 adapters/youtube_takeout/make_fixture.py --out /tmp/takeout-synthetic.zip --history --ritual
  python3 adapters/youtube_takeout/make_fixture.py --locale en --n 400 --format json --out /tmp/watch-history.json

Realizm (showcase): roczny wolumen archiwum rośnie łagodnie aż do roku edycji (+~10% r/r),
„kanał miesiąca” zmienia się w ciągu roku (miesięczne „maratony” jednego kanału),
a kanał-rytuał jest obecny i w całym archiwum, i w roku edycji.

Format odtworzony z dokumentacji/obserwacji Takeout (patrz README → Założenia):
  {"header": "YouTube" | "YouTube Music",
   "title": "Obejrzano <tytuł>" (EN: "Watched <title>"),
   "titleUrl": "https://www.youtube.com/watch?v=<id>",
   "subtitles": [{"name": "<kanał>", "url": "https://www.youtube.com/channel/<id>"}],
   "time": "2026-03-01T18:22:11.123Z",
   "products": ["YouTube"], "activityControls": ["YouTube watch history"],
   "details": [{"name": "Z reklam Google"}]   # tylko reklamy}
Rekordy są posortowane od najnowszego (jak w Takeout).
"""
import argparse
import json
import random
import string
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

MARKER_NAME = "HERMES-SYNTHETIC-FIXTURE.txt"
MARKER_TEXT = "Syntetyczny eksport wygenerowany przez scripts/make_fixture.py — nie są to prawdziwe dane.\n"

LOCALES = {
    "pl": {
        "dir": "Takeout/YouTube i YouTube Music/historia/",
        "watch_file": "historia oglądania.json",
        "search_file": "historia wyszukiwania.json",
        "watched": "Obejrzano ",
        "searched": "Wyszukano ",
        "removed": "Obejrzano film, który został usunięty",
        "ads": "Z reklam Google",
        "topic": " – temat",
    },
    "en": {
        "dir": "Takeout/YouTube and YouTube Music/history/",
        "watch_file": "watch-history.json",
        "search_file": "search-history.json",
        "watched": "Watched ",
        "searched": "Searched for ",
        "removed": "Watched a video that has been removed",
        "ads": "From Google Ads",
        "topic": " - Topic",
    },
}

# 60 wymyślonych kanałów: tech / gaming / muzyka / noir-film
CHANNELS = {
    "tech": ["Krzemowy Detektyw", "Pętla Zwrotna", "Bit po Bicie", "Terminal Nocą", "Kod i Kawa",
             "Serwerownia 404", "Lutownica Prawdy", "Cichy Kompilator", "Rdza i Pamięć", "Linux w Deszczu",
             "Kernel Panic Room", "Algorytm Ulicy", "Kabel Zero", "Dym z Procesora", "Pythonowy Gabinet"],
    "gaming": ["Pad w Mroku", "Speedrun Sledczy", "Ostatni Checkpoint", "Respawn Noir", "Pikselowy Glina",
               "Boss Fight Bureau", "Save Point 1947", "Kasyno Pikseli", "Lag w Alejce", "Kampania Bez Mapy",
               "Neonowy Joystick", "Gracz z Bramy", "Hitbox Konfidencjonalny", "Tryb Hardcore", "Quest w Archiwum"],
    "music": ["Saksofon po Północy", "Winyl i Mgła", "Jazz z Komisariatu", "Kontrabas Noir", "Synthwave Śledczy",
              "Szeptem w Mono", "Bluesowy Informator", "Fortepian w Deszczu", "Lo-fi na Posterunku", "Ballady z Ciemni",
              "Trąbka Bez Świadków", "Orkiestra Cieni", "Basem po Bruku", "Taśma Magnetofonowa", "Neonowe Smyczki"],
    "noir": ["Kino Czarno-Białe", "Klatka 24", "Trencz i Kapelusz", "Montażownia Noir", "Reżyser w Cieniu",
             "Filmowy Kryminał PL", "Światłocień", "Kadr Podejrzany", "Archiwum Kinoteki", "Ostatni Seans",
             "Kamera Obscura", "Szpula 35mm", "Zbrodnia w Kadrze", "Kino Nocne Zjawy", "Napisy Końcowe"],
}
TITLE_TEMPLATES = {
    "tech": ["Jak działa {x} — wyjaśniam w 12 minut", "{x}: 10 błędów, które robisz codziennie",
             "Budujemy {x} od zera", "Czy {x} jest martwy w 2026?", "{x} na starym laptopie — test",
             "Debugowanie {x} o 3 w nocy", "Recenzja: {x} po roku używania"],
    "gaming": ["{x} — speedrun any% (rekord?)", "Kończę {x} bez obrażeń", "{x}: wszystkie sekrety",
               "Najgorszy boss w {x}", "{x} — pierwsze wrażenia", "Gram w {x} do rana", "{x} | odcinek {n}"],
    "music": ["{x} — 1 godzina muzyki do pracy", "{x} (live w piwnicy)", "Nocny mix: {x}",
              "{x} — wersja akustyczna", "Playlista: {x}", "{x} — sesja nagraniowa"],
    "noir": ["Analiza kadru: {x}", "Dlaczego {x} to arcydzieło noir", "{x} — oświetlenie krok po kroku",
             "Historia filmu {x}", "{x}: scena, którą wszyscy kopiują", "Ranking: {x} i reszta", "{x} — esej wideo"],
}
SUBJECTS = {
    "tech": ["Kubernetes", "Rust", "SQLite", "terminal", "Wi-Fi", "Raspberry Pi", "kompilator", "kopie zapasowe",
             "sieć domowa", "Python", "edytor Vim", "dysk SSD", "router", "Git"],
    "gaming": ["Mroczny Port", "Cyber Alejka", "Detektyw 2049", "Dzielnica Cieni", "Ostatni Tramwaj",
               "Kryptonim Mgła", "Neonowy Rewir", "Zimny Ślad"],
    "music": ["Deszczowy wieczór", "Bar Pod Latarnią", "Ulica Mokra", "Północny Ekspres", "Dym i Saksofon",
              "Ostatnia Zmiana", "Szkło i Neon"],
    "noir": ["Sokół maltański", "Podwójne ubezpieczenie", "Trzeci człowiek", "Bulwar Zachodzącego Słońca",
             "Wielki sen", "Laura", "Nocny kowboj", "Chinatown"],
}
ARTISTS = ["Mgła nad Wisłą", "Duet Latarnia", "Kwartet Tramwaj", "Pani Noc", "Zespół Trencz",
           "Saksofonista X", "Neon Warszawa", "Bracia Cień"]
SHORT_TEMPLATES = ["#shorts {x} w 30 sekund", "{x} — szybki trik #shorts", "POV: {x} o północy", "{x} — szok! #shorts"]
AD_TITLES = ["Nowy smartfon Klisza 9 — premiera", "Kurs programowania w 30 dni", "Kawa Ciemna Strona — promocja",
             "Ubezpieczenie dla graczy", "Bank Mgła: konto bez opłat"]

YT = "https://www.youtube.com"
MUSIC = "https://music.youtube.com"


def rid(rng, n=11):
    return "".join(rng.choice(string.ascii_letters + string.digits + "-_") for _ in range(n))


def iso(dt_utc, rng):
    s = dt_utc.strftime("%Y-%m-%dT%H:%M:%S")
    if rng.random() < 0.9:  # Takeout zwykle ma milisekundy, ale nie zawsze
        s += ".%03d" % rng.randrange(1000)
    return s + "Z"


def pick_time(rng, start, end, tz, blocked=frozenset()):
    """Losowy moment z rozkładem wieczorno-nocnym, z przewagą weekendów (czas lokalny).
    Dni z `blocked` (urlop, dni bez YouTube) są pomijane."""
    hour_w = [5, 3, 2, 1.5, 1, 0.4, 0.3, 0.6, 1, 1.2, 1.5, 1.8, 2.5, 2.4, 2.2, 2.6, 3.2, 4, 5.5, 7, 8.5, 9, 8.5, 7]
    days = (end - start).days
    while True:
        d = start + timedelta(days=rng.randrange(days))
        if d.date() in blocked:
            continue
        if d.weekday() >= 5 or rng.random() < 0.72:
            break
    h = rng.choices(range(24), weights=hour_w)[0]
    local = datetime(d.year, d.month, d.day, h, rng.randrange(60), rng.randrange(60), tzinfo=tz)
    return local.astimezone(timezone.utc)


def build_records(locale="pl", n=3000, seed=2026, year=2026, end_month_day=(12, 4)):
    L = LOCALES[locale]
    rng = random.Random(seed)
    tz = ZoneInfo("Europe/Warsaw")
    start = datetime(year, 1, 1)
    end = datetime(year, *end_month_day) + timedelta(days=1)

    # przerwy: ~18% losowych dni + dwutygodniowy „urlop” w sierpniu → realistyczne serie
    blocked = {(start + timedelta(days=i)).date() for i in range((end - start).days) if rng.random() < 0.18}
    blocked |= {datetime(year, 8, 3).date() + timedelta(days=i) for i in range(14)}

    chans = []
    for flav, names in CHANNELS.items():
        for name in names:
            chans.append((name, flav, "UC" + rid(rng, 22)))
    rng.shuffle(chans)
    weights = [1 / (i + 1) ** 0.85 for i in range(len(chans))]  # rozkład Zipfa
    # „Maraton miesiąca”: w 9 z 12 miesięcy jeden z kanałów 2–12 dostaje chwilowy boost,
    # więc „kanał miesiąca” zmienia się w ciągu roku (a nr 1 roku wygrywa tylko kilka miesięcy).
    binge_pool = list(range(1, 12))
    rng.shuffle(binge_pool)
    quiet = set(rng.sample(range(1, 13), 3))
    binge = {}
    for m in range(1, 13):
        if m not in quiet:
            binge[m] = binge_pool.pop()
    month_weights = {}
    for m in range(1, 13):
        wm = list(weights)
        if m in binge:
            wm[binge[m]] = weights[0] * 1.8
        month_weights[m] = wm

    # pula filmów per kanał (żeby były powtórki)
    pool = {}
    for name, flav, _ in chans:
        vids = []
        for _ in range(rng.randint(6, 30)):
            t = rng.choice(TITLE_TEMPLATES[flav]).format(x=rng.choice(SUBJECTS[flav]), n=rng.randint(1, 40))
            vids.append((t, rid(rng)))
        pool[name] = vids
    favourites = [(c, pool[c[0]][0]) for c in chans[:8]]  # „ulubione” filmy oglądane wiele razy

    def channel_sub(c):
        return [{"name": c[0], "url": f"{YT}/channel/{c[2]}"}]

    recs = []
    n_music = max(4, n // 50)
    n_ads = max(2, n // 25)
    n_removed = max(2, n // 50)
    n_short = n // 6
    n_fav = n // 60
    n_video = n - n_music - n_ads - n_removed - n_short - n_fav

    def base(header, title, url, subs, when):
        r = {"header": header, "title": title}
        if url:
            r["titleUrl"] = url
        if subs:
            r["subtitles"] = subs
        r["time"] = iso(when, rng)
        r["products"] = ["YouTube"]
        r["activityControls"] = ["YouTube watch history"]
        return r

    for _ in range(n_video):
        when = pick_time(rng, start, end, tz, blocked)
        c = rng.choices(chans, weights=month_weights[when.astimezone(tz).month])[0]
        t, vid = rng.choice(pool[c[0]])
        recs.append(base("YouTube", L["watched"] + t, f"{YT}/watch?v={vid}", channel_sub(c), when))
    for i in range(n_fav):
        c, (t, vid) = favourites[min(int(rng.expovariate(0.9)), len(favourites) - 1)]
        recs.append(base("YouTube", L["watched"] + t, f"{YT}/watch?v={vid}", channel_sub(c),
                         pick_time(rng, start, end, tz, blocked)))
    for _ in range(n_short):
        c = rng.choices(chans, weights=weights)[0]
        t = rng.choice(SHORT_TEMPLATES).format(x=rng.choice(SUBJECTS[c[1]]))
        recs.append(base("YouTube", L["watched"] + t, f"{YT}/shorts/{rid(rng)}", channel_sub(c),
                         pick_time(rng, start, end, tz, blocked)))
    for _ in range(n_ads):
        r = base("YouTube", L["watched"] + rng.choice(AD_TITLES), f"{YT}/watch?v={rid(rng)}", None,
                 pick_time(rng, start, end, tz, blocked))
        r["details"] = [{"name": L["ads"]}]
        recs.append(r)
    for i in range(n_removed):
        when = pick_time(rng, start, end, tz, blocked)
        if i % 2:
            vid = rid(rng)
            recs.append(base("YouTube", L["watched"] + f"{YT}/watch?v={vid}", f"{YT}/watch?v={vid}", None, when))
        else:
            recs.append(base("YouTube", L["removed"], None, None, when))
    for _ in range(n_music):
        a = rng.choice(ARTISTS[:5] if rng.random() < 0.7 else ARTISTS)
        song = rng.choice(SUBJECTS["music"])
        r = base("YouTube Music", L["watched"] + song, f"{MUSIC}/watch?v={rid(rng)}",
                 [{"name": a + L["topic"], "url": f"{YT}/channel/UC{rid(rng, 22)}"}], pick_time(rng, start, end, tz, blocked))
        r["products"] = ["YouTube"]
        recs.append(r)

    recs.sort(key=lambda r: r["time"], reverse=True)
    return recs


LEGACY_CHANNELS = ["Stara Kaseta VHS", "Kronika Filmowa 2016", "Detektyw z Forum", "Zapomniany Vloger"]


# Filmy YouTube rok po roku w archiwum (bez rytuału). 2016 zaczyna się w maju; 2020 to „rok w domu”.
# Ostatni rok jest dobrany tak, by rok edycji (≈2,9 tys. filmów) wyszedł ~+10% r/r w tym samym okresie.
HISTORY_PER_YEAR = {2016: 310, 2017: 640, 2018: 910, 2019: 1180, 2020: 1720, 2021: 1610,
                    2022: 1890, 2023: 2140, 2024: 2380, 2025: 2640}


def build_history(locale="pl", per_year=None, seed=1606, first_year=2016, last_year=2025):
    """Wcześniejsze lata archiwum (część I strony). Osobny generator — rok edycji z `build_records` się nie zmienia.
    Do historii trafiają 2/3 kanałów z roku edycji (reszta to „nowe tropy”) i kilka kanałów, które zniknęły."""
    L = LOCALES[locale]
    rng = random.Random(seed)
    tz = ZoneInfo("Europe/Warsaw")
    flav_of = {n: f for f, names in CHANNELS.items() for n in names}
    old = [n for flav in CHANNELS.values() for n in flav[:10]] + LEGACY_CHANNELS
    rng.shuffle(old)
    ch_ids = {n: "UC" + rid(rng, 22) for n in old}
    weights = [1 / (i + 1) ** 0.72 for i in range(len(old))]
    per_year = per_year or {y: k for y, k in HISTORY_PER_YEAR.items() if first_year <= y <= last_year}
    recs = []
    for y, k in per_year.items():
        start = datetime(y, 5, 1) if y == first_year else datetime(y, 1, 1)
        # przerwy jak w roku edycji: ~15% losowych dni + 10 dni urlopu latem → realistyczne serie
        days = (datetime(y, 12, 31) - start).days + 1
        blocked = {(start + timedelta(days=i)).date() for i in range(days) if rng.random() < 0.15}
        blocked |= {datetime(y, 7, 10 + (y % 7)).date() + timedelta(days=i) for i in range(10)}
        # stare kanały gasną, nowe rosną: wagi lekko przesuwają się z każdym rokiem
        drift = [w * (1.0 + 0.08 * ((i * 7 + y) % 5 - 2)) for i, w in enumerate(weights)]
        for _ in range(k):
            c = rng.choices(old, weights=drift)[0]
            flav = flav_of.get(c, "noir")
            title = rng.choice(TITLE_TEMPLATES[flav]).format(x=rng.choice(SUBJECTS[flav]), n=rng.randint(1, 40))
            recs.append({"header": "YouTube", "title": L["watched"] + title,
                         "titleUrl": f"{YT}/watch?v={rid(rng)}",
                         "subtitles": [{"name": c, "url": f"{YT}/channel/{ch_ids[c]}"}],
                         "time": iso(pick_time(rng, start, datetime(y, 12, 31), tz, blocked), rng),
                         "products": ["YouTube"], "activityControls": ["YouTube watch history"]})
    recs.sort(key=lambda r: r["time"], reverse=True)
    return recs


def build_ritual(locale="pl", seed=505, years=range(2019, 2027), per_year=95, end=(12, 4)):
    """„Rytuał”: jeden film treningowy odtwarzany rano (05–07 czasu lokalnego) przez lata — kanał z 1 filmem."""
    L = LOCALES[locale]
    rng = random.Random(seed)
    tz = ZoneInfo("Europe/Warsaw")
    vid, ch = rid(rng), "UC" + rid(rng, 22)
    recs = []
    for y in years:
        last = datetime(y, *end) if y == max(years) else datetime(y, 12, 31)
        # ≥ 50 w roku edycji → rytuał także w części II; ~95/rok → w top 10 całego archiwum.
        # Rok do roku nawyk słabnie i wraca (±30%), żeby słupki nie były identyczne.
        n = max(55, round(per_year * rng.uniform(0.7, 1.3)))
        for _ in range(n):
            d = datetime(y, 1, 1) + timedelta(days=rng.randrange((last - datetime(y, 1, 1)).days + 1))
            local = datetime(d.year, d.month, d.day, rng.choice([5, 5, 6, 6, 6, 7]), rng.randrange(60), tzinfo=tz)
            recs.append({"header": "YouTube", "title": L["watched"] + "Poranny trening 7 minut",
                         "titleUrl": f"{YT}/watch?v={vid}",
                         "subtitles": [{"name": "Trener Poranny", "url": f"{YT}/channel/{ch}"}],
                         "time": iso(local.astimezone(timezone.utc), rng),
                         "products": ["YouTube"], "activityControls": ["YouTube watch history"]})
    return recs


def build_searches(locale="pl", n=120, seed=7, year=2026):
    L = LOCALES[locale]
    rng = random.Random(seed)
    tz = ZoneInfo("Europe/Warsaw")
    out = []
    for _ in range(n):
        q = rng.choice(sum(SUBJECTS.values(), []))
        when = pick_time(rng, datetime(year, 1, 1), datetime(year, 12, 1), tz)
        out.append({"header": "YouTube", "title": L["searched"] + q,
                    "titleUrl": f"{YT}/results?search_query={q.replace(' ', '+')}",
                    "time": iso(when, rng), "products": ["YouTube"],
                    "activityControls": ["YouTube search history"]})
    out.sort(key=lambda r: r["time"], reverse=True)
    return out


def write(out, locale="pl", n=3000, seed=2026, fmt="zip", searches=True, marker=True, history=False, ritual=False):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    L = LOCALES[locale]
    recs = build_records(locale, n, seed) + (build_history(locale) if history else [])
    if ritual:
        recs = sorted(recs + build_ritual(locale), key=lambda r: r["time"], reverse=True)
    if fmt == "json":
        out.write_text(json.dumps(recs, ensure_ascii=False, indent=2), encoding="utf-8")
        if marker:
            (out.parent / MARKER_NAME).write_text(MARKER_TEXT, encoding="utf-8")
        return out
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("Takeout/archive_browser.html", "<html><body>Takeout (syntetyczny)</body></html>")
        z.writestr(L["dir"] + L["watch_file"], json.dumps(recs, ensure_ascii=False, indent=2))
        if searches:
            z.writestr(L["dir"] + L["search_file"], json.dumps(build_searches(locale), ensure_ascii=False, indent=2))
        if marker:
            z.writestr("Takeout/" + MARKER_NAME, MARKER_TEXT)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default="state/fixture/takeout-synthetic.zip")
    ap.add_argument("--locale", choices=sorted(LOCALES), default="pl")
    ap.add_argument("--n", type=int, default=3000)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--format", choices=["zip", "json"], default="zip")
    ap.add_argument("--history", action="store_true", help="dodaj lata 2016–2025 (część I strony)")
    ap.add_argument("--ritual", action="store_true", help="dodaj kanał-rytuał (jeden film rano przez lata)")
    a = ap.parse_args()
    p = write(a.out, a.locale, a.n, a.seed, a.format, history=a.history, ritual=a.ritual)
    print(f"zapisano {p} ({a.locale}, {a.n} rekordów, {a.format})")


if __name__ == "__main__":
    main()
