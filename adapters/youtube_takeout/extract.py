#!/usr/bin/env python3
"""YouTube Wrapped — ekstraktor statystyk z eksportu Google Takeout (historia YouTube, JSON).

Użycie (wrapped-factory):
  python3 -I adapters/youtube_takeout/extract.py --input <Takeout.zip | historia oglądania.json> --out web/data.json \
      [--tz Europe/Warsaw] [--year 2026] [--synthetic] \\
      [--exclude-channels kanaly.txt] [--exclude-titles tytuly.txt]

Wykluczenia (`drop_excluded`): rekordy wskazanych kanałów (dokładna nazwa po strip) albo z frazą w tytule
(podciąg, bez wielkości liter) są usuwane z surowego eksportu PRZED agregacją — jakby ich nie było.

Wejście:
  * .zip — szukamy pliku po nazwie bazowej: „historia oglądania.json” (PL) lub „watch-history.json” (EN);
    obok opcjonalnie „historia wyszukiwania.json” / „search-history.json” (liczymy tylko liczbę wyszukiwań).
  * .json — ten sam format; plik wyszukiwań i znacznik fixture'a szukane w tym samym katalogu.
  * Eksport w HTML (domyślny w Takeout!) jest odrzucany z instrukcją, by wyeksportować JSON.

Klasyfikacja rekordu (funkcja `classify`):
  * prefiks tytułu „Obejrzano ” / „Watched ” → obejrzenie; „Wyszukano ” / „Searched for ” → wyszukiwanie;
  * reklama: dowolny wpis w `details` z „reklam” / „Google Ads” → pomijany (liczymy tylko ile);
  * YouTube Music: header == „YouTube Music” lub URL music.youtube.com → osobne statystyki;
  * usunięty/prywatny: brak tytułu, tytuł będący gołym URL-em lub fraza „…został usunięty” /
    „…has been removed” → liczy się do sumy, ale nie do kanałów ani powtórek;
  * Shorts: `titleUrl` zawiera „/shorts/” (w realnym eksporcie może nie występować — wtedy
    `shorts.detectable = false` i strona to mówi wprost).

Prywatność: w wyniku nie ma URL-i ani ID filmów — tylko tytuły i nazwy kanałów (po wycięciu URL-i).
Jedyny wyjątek: klucz `url` przy kanale = https://www.youtube.com/channel/UC… (22 znaki, dokładny wzorzec).
`assert_no_urls` zatrzymuje zapis, jeśli cokolwiek innego przecieknie.
DANE TESTOWE (`synthetic`): kanały są wymyślone, więc linki do kanałów są usuwane w całości
(`drop_channel_urls`) — przykładowa strona nie prowadzi do prawdziwego youtube.com.

Dwa okna, te same agregaty (`window_block`): `all_time` (całe archiwum) i klucze najwyższego poziomu
(rok edycji). Rytuał (`detect_ritual`): kanał, w którym jeden film to ≥80% odtworzeń i ≥50 odtworzeń.

Czas oglądania: Takeout NIE zawiera długości filmów ani czasu oglądania — nie szacujemy godzin.

Typ widza — patrz `derive_archetype` (reguły w kolejności priorytetu, pierwsza spełniona wygrywa).
"""
import argparse
import json
import re
import sys
import unicodedata
import zipfile
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

WATCH_FILES = {"historia oglądania.json", "watch-history.json"}
SEARCH_FILES = {"historia wyszukiwania.json", "search-history.json"}
HTML_FILES = {"historia oglądania.html", "watch-history.html"}
MARKER_NAME = "HERMES-SYNTHETIC-FIXTURE.txt"

WATCH_PREFIXES = {"Obejrzano ": "pl", "Watched ": "en"}
SEARCH_PREFIXES = {"Wyszukano ": "pl", "Searched for ": "en"}
REMOVED_TITLES = {
    "Obejrzano film, który został usunięty": "pl",
    "Watched a video that has been removed": "en",
}
AD_RE = re.compile(r"reklam|google ads", re.I)
URL_RE = re.compile(r"(https?://|www\.)\S+|\b(?:youtu\.be|youtube\.com|music\.youtube\.com)/\S*", re.I)
TOPIC_RE = re.compile(r"\s+[-–—]\s+(Topic|temat)$", re.I)
VID_RE = re.compile(r"(?:[?&]v=|/shorts/|youtu\.be/)([A-Za-z0-9_-]{6,})")

MONTHS_SHORT = ["sty", "lut", "mar", "kwi", "maj", "cze", "lip", "sie", "wrz", "paź", "lis", "gru"]
MONTHS_GEN = ["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca", "sierpnia",
              "września", "października", "listopada", "grudnia"]
MONTHS_NOM = ["styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec", "lipiec", "sierpień",
              "wrzesień", "październik", "listopad", "grudzień"]
WEEKDAYS = ["pon", "wt", "śr", "czw", "pt", "sob", "nd"]
WEEKDAYS_FULL = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"]
LOYALTY_YEARS = 5  # „Wierni od lat”: pierwsze 5 lat archiwum (np. 2016–2020)
NIGHT_HOURS = range(0, 5)  # 00:00–04:59 czasu lokalnego
RITUAL_SHARE = 0.80      # rytuał: jeden film to ≥ 80% odtworzeń kanału…
RITUAL_MIN_PLAYS = 50    # …i ma ≥ 50 odtworzeń w oknie


class InputError(Exception):
    pass


# ---------------------------------------------------------------- wejście

def _zip_name(info):
    name = info.filename
    if not info.flag_bits & 0x800:  # bez flagi UTF-8 zipfile dekoduje cp437
        try:
            name = name.encode("cp437").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    return unicodedata.normalize("NFC", name)


def _base(name):
    return unicodedata.normalize("NFC", name.replace("\\", "/").rsplit("/", 1)[-1]).lower()


def _parse_json_bytes(raw, label):
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise InputError(f"{label}: to nie jest poprawny JSON ({e})")
    if not isinstance(data, list):
        raise InputError(f"{label}: oczekiwano tablicy rekordów JSON")
    return data


def load_input(path):
    """Zwraca (watch_records, search_records|None, meta)."""
    p = Path(path)
    if not p.exists():
        raise InputError(f"Nie ma pliku: {p}")
    meta = {"input": "zip" if p.suffix.lower() == ".zip" else "json", "marker": False}
    if meta["input"] == "zip":
        with zipfile.ZipFile(p) as z:
            infos = [(i, _zip_name(i)) for i in z.infolist() if not i.is_dir()]
            watch = [(i, n) for i, n in infos if _base(n) in WATCH_FILES]
            search = [(i, n) for i, n in infos if _base(n) in SEARCH_FILES]
            meta["marker"] = any(_base(n) == MARKER_NAME.lower() for _, n in infos)
            if not watch:
                if any(_base(n) in HTML_FILES for _, n in infos):
                    raise InputError("Archiwum ma historię w HTML. W Takeout wybierz „Format: JSON” "
                                     "dla historii YouTube i wyeksportuj ponownie.")
                raise InputError("W archiwum nie ma „historia oglądania.json” ani „watch-history.json”.")
            recs = []
            for info, name in watch:  # Takeout może podzielić eksport na kilka archiwów/plików
                recs += _parse_json_bytes(z.read(info), name)
            srch = None
            if search:
                srch = []
                for info, name in search:
                    srch += _parse_json_bytes(z.read(info), name)
            meta["files"] = [n for _, n in watch + search]
        return recs, srch, meta
    if p.suffix.lower() == ".html":
        raise InputError("To eksport HTML. Wyeksportuj historię YouTube w formacie JSON.")
    recs = _parse_json_bytes(p.read_bytes(), p.name)
    srch = None
    for cand in p.parent.iterdir():
        if _base(cand.name) in SEARCH_FILES and cand != p:
            srch = _parse_json_bytes(cand.read_bytes(), cand.name)
    meta["marker"] = any((d / MARKER_NAME).exists() for d in [p.parent, *list(p.parents)[:3]])
    meta["files"] = [p.name]
    return recs, srch, meta


# ---------------------------------------------------------------- klasyfikacja

def clean_text(s, limit=90):
    s = URL_RE.sub("", s or "")
    s = re.sub(r"\s+", " ", s).strip(" -–—|·")
    if len(s) > limit:
        s = s[: limit - 1].rstrip() + "…"
    return s


def parse_time(s):
    if not s:
        return None
    s = s.strip().replace("Z", "+00:00")
    m = re.match(r"^(.*T\d{2}:\d{2}:\d{2})(\.\d+)?(.*)$", s)
    if m:  # normalizuj ułamek sekund do 6 cyfr
        frac = (m.group(2) or "")[:7].ljust(7, "0") if m.group(2) else ""
        s = m.group(1) + frac + m.group(3)
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def classify(rec):
    """Rekord Takeout → dict albo None (nieczytelny). Klucz `key` służy tylko do liczenia powtórek."""
    if not isinstance(rec, dict):
        return None
    t = parse_time(rec.get("time"))
    if t is None:
        return None
    raw = (rec.get("title") or "").strip()
    url = rec.get("titleUrl") or ""
    out = {"time": t, "locale": None, "ad": False, "removed": False, "short": False,
           "music": False, "title": "", "channel": None, "channel_url": None, "key": None}
    for pref, loc in SEARCH_PREFIXES.items():
        if raw.startswith(pref):
            out.update(kind="search", locale=loc)
            return out
    if raw in REMOVED_TITLES:
        out.update(kind="watch", locale=REMOVED_TITLES[raw], removed=True)
        body = ""
    else:
        body = None
        for pref, loc in WATCH_PREFIXES.items():
            if raw.startswith(pref):
                body, out["locale"] = raw[len(pref):], loc
                break
        if body is None:
            # Prawdziwy eksport ma też „Viewed” (posty /post/), „Visited” (kliknięcia
            # reklam), „Answered” (ankiety). Filmem jest tylko wpis z prefiksem
            # obejrzenia albo goły link do filmu w tytule.
            if "/post/" in url:
                out["kind"] = "post"
                return out
            if not raw.startswith("http") or not VID_RE.search(url):
                out["kind"] = "other"
                return out
            body = raw
        out["kind"] = "watch"
    out["ad"] = any(AD_RE.search(str(d.get("name", ""))) for d in rec.get("details") or [] if isinstance(d, dict))
    out["music"] = rec.get("header") == "YouTube Music" or "music.youtube.com" in url
    out["short"] = "/shorts/" in url
    subs = rec.get("subtitles") or []
    if subs and isinstance(subs[0], dict) and subs[0].get("name"):
        ch = clean_text(TOPIC_RE.sub("", subs[0]["name"].strip()), 60)
        out["channel"] = ch or None
        cu = subs[0].get("url")
        if out["channel"] and isinstance(cu, str) and CHANNEL_URL_RE.fullmatch(cu.strip()):
            out["channel_url"] = cu.strip()
    title = clean_text(body)
    if not title:
        out["removed"] = True
    out["title"] = title
    m = VID_RE.search(url)
    out["key"] = ("id", m.group(1)) if m else (("t", title, out["channel"]) if title else None)
    return out


# ---------------------------------------------------------------- agregaty

def fmt_day(d):
    return f"{d.day} {MONTHS_GEN[d.month - 1]} {d.year}"


def fmt_range(a, b):
    if a.year == b.year:
        return f"{a.day} {MONTHS_SHORT[a.month - 1]} – {b.day} {MONTHS_SHORT[b.month - 1]} {b.year}"
    return f"{a.day} {MONTHS_SHORT[a.month - 1]} {a.year} – {b.day} {MONTHS_SHORT[b.month - 1]} {b.year}"


def longest_streak(days):
    best, cur, best_end, prev = 0, 0, None, None
    for d in sorted(days):
        cur = cur + 1 if prev and d - prev == timedelta(days=1) else 1
        if cur > best:
            best, best_end = cur, d
        prev = d
    if not best or best_end is None:
        return {"days": 0, "from": None, "to": None}
    return {"days": best, "from": (best_end - timedelta(days=best - 1)).isoformat(), "to": best_end.isoformat()}


def pick_window(watches, tz, year):
    """Zwraca (start_date, end_date_exclusive, mode). Rok, jeśli ma dane; inaczej ostatnie 12 miesięcy."""
    if year and any(w["time"].astimezone(tz).year == year for w in watches):
        return date(year, 1, 1), date(year + 1, 1, 1), "year"
    last = max(w["time"] for w in watches).astimezone(tz).date()
    return last - timedelta(days=364), last + timedelta(days=1), "last12"


PEAK_EPITHETS = [  # (godziny, epitet)
    (range(0, 5), "z nocnej zmiany"), (range(5, 12), "z porannej zmiany"),
    (range(12, 18), "z popołudniowej zmiany"), (range(18, 24), "z wieczornej zmiany")]

ARCHETYPES = {
    "shorts": ("Łowca Shortsów", "Krótkie przesłuchania, dużo świadków. Nikt nie wytrzymał z Tobą dłużej niż minutę."),
    "night": ("Nocny kinoman", "Kiedy miasto śpi, ekran świeci. Najlepsze tropy wychodzą po północy."),
    "marathon": ("Maratończyk", "Dzień w dzień na posterunku. Ta kartoteka nie zna urlopu."),
    "music": ("Meloman z podsłuchu", "Połowa akt to nagrania z podsłuchu — i wszystkie mają dobry rytm."),
    "loyal": ("Wierny informator", "Jeden kanał wie o Tobie więcej niż ktokolwiek. Lojalność do grobowej deski."),
    "archivist": ("Archiwista kanałów", "Szeroka kartoteka, żadnego faworyta. Każdy trop sprawdzony osobno."),
    "default": ("Obserwator z ławki", "Bez rekordów, bez obsesji. Patrzysz, notujesz, wychodzisz bocznymi drzwiami."),
}


def derive_archetype(s):
    """Deterministyczny „Typ widza” — reguły w kolejności priorytetu (pierwsza spełniona = nazwa):

    1. shorts   — udział Shorts ≥ 40% filmów YouTube (tylko gdy Shorts wykrywalne)
    2. night    — udział nocnych (00:00–04:59) ≥ 20%
    3. marathon — najdłuższa seria ≥ 45 dni z rzędu ALBO aktywność w ≥ 90% dni okresu
    4. music    — YouTube Music ≥ 30% wszystkich odtworzeń (YouTube + Music)
    5. loyal    — kanał nr 1 ma ≥ 15% filmów z rozpoznanym kanałem
    6. archivist— ≥ 50 różnych kanałów i top 10 < 35% filmów z kanałem
    7. default  — „Obserwator z ławki”
    Pozostałe spełnione reguły → odznaki. Epitet = pora szczytu (godzina z najwyższym słupkiem).
    """
    rules = [
        ("shorts", s["shorts_detectable"] and s["shorts_share"] >= 0.40,
         f"Shorts to {s['shorts_share']:.0%} filmów (próg 40%)"),
        ("night", s["night_share"] >= 0.20, f"{s['night_share']:.0%} filmów między 00:00 a 04:59 (próg 20%)"),
        ("marathon", s["streak"] >= 45 or s["active_ratio"] >= 0.90,
         f"seria {s['streak']} dni z rzędu, aktywność w {s['active_ratio']:.0%} dni (progi 45 dni / 90%)"),
        ("music", s["music_share"] >= 0.30, f"YouTube Music to {s['music_share']:.0%} odtworzeń (próg 30%)"),
        ("loyal", s["top1_share"] >= 0.15, f"kanał nr 1 ma {s['top1_share']:.0%} filmów (próg 15%)"),
        ("archivist", s["channels"] >= 50 and s["top10_share"] < 0.35,
         f"{s['channels']} kanałów, top 10 to tylko {s['top10_share']:.0%} (progi 50 / 35%)"),
    ]
    hit = [(k, why) for k, ok, why in rules if ok]
    key, why = hit[0] if hit else ("default", "żadna z reguł specjalnych nie zadziałała")
    name, tagline = ARCHETYPES[key]
    epithet = next((e for hrs, e in PEAK_EPITHETS if s["peak_hour"] in hrs), "") if s["peak_hour"] is not None else ""
    return {
        "key": key, "name": name, "full_name": f"{name} {epithet}".strip(), "tagline": tagline,
        "badges": [ARCHETYPES[k][0] for k, _ in hit[1:]],
        "rule": why,
    }


def rank(counter, n, urls=None):
    out = [{"name": k, "count": c} for k, c in sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))[:n]]
    return [with_url(r, urls) for r in out] if urls is not None else out


def with_url(row, urls, key="name"):
    """Dokleja `url` kanału (tylko zweryfikowany wzorzec /channel/UC…) — gdy go znamy."""
    u = (urls or {}).get(row.get(key))
    if u:
        row["url"] = u
    return row


def channel_urls(entries):
    """Nazwa kanału → najczęstszy poprawny URL kanału (deterministycznie: liczba, potem URL)."""
    seen = defaultdict(Counter)
    for e in entries:
        if e["channel"] and e.get("channel_url"):
            seen[e["channel"]][e["channel_url"]] += 1
    return {n: max(c.items(), key=lambda kv: (kv[1], kv[0]))[0] for n, c in seen.items()}


def detect_ritual(mine, tz):
    """Kanał zdominowany przez JEDEN film (np. poranny trening odtwarzany latami).

    `mine` = rozpoznane (nieusunięte) filmy kanału w danym oknie. Zwraca
    (distinct_videos, top_video_share, ritual|None). Rytuał: jeden film ≥ RITUAL_SHARE
    odtworzeń kanału i ≥ RITUAL_MIN_PLAYS odtworzeń.
    """
    plays = Counter(e["key"] for e in mine if e["key"])
    if not plays:
        return 0, 0.0, None
    k, n = max(plays.items(), key=lambda kv: (kv[1], str(kv[0])))
    share = n / len(mine)
    if n < RITUAL_MIN_PLAYS or share < RITUAL_SHARE:
        return len(plays), round(share, 4), None
    its = [e for e in mine if e["key"] == k]
    hrs = Counter(e["time"].astimezone(tz).hour for e in its)
    peak = max(hrs, key=lambda h: (hrs[h], -h))
    return len(plays), round(share, 4), {"title": its[-1]["title"], "plays": n, "share": round(share, 4),
                                         "peak_hour": peak, "peak_hour_share": round(hrs[peak] / n, 4),
                                         "_key": k}


def year_over_year(hist, tz, year, last_d, cur):
    """Porównanie roku edycji z poprzednim: cały poprzedni rok i ten sam okres (1 sty – dzień ostatniego filmu)."""
    prev = year - 1
    try:
        cut = last_d.replace(year=prev)
    except ValueError:  # 29 lutego
        cut = last_d.replace(year=prev, day=28)
    full = same = 0
    for e in hist:
        d = e["time"].astimezone(tz).date()
        if d.year == prev:
            full += 1
            if d <= cut:
                same += 1

    def ch(base):
        return round((cur - base) / base, 4) if base else None
    return {"year": year, "prev_year": prev, "count": cur, "prev_total": full, "prev_same_period": same,
            "until": f"{cut.day} {MONTHS_GEN[cut.month - 1]}",
            "change_full": ch(full), "change_same_period": ch(same)}


def build_quiz(top):
    if len(top) < 3:
        return None
    picks = [top[0]] + [top[i] if i < len(top) else top[-1 - j] for j, i in enumerate((3, 7))]
    names = list(dict.fromkeys(p["name"] for p in picks))
    for extra in top[1:]:
        if len(names) == 3:
            break
        if extra["name"] not in names:
            names.append(extra["name"])
    rot = sum(p["count"] for p in top) % 3
    names = names[rot:] + names[:rot]
    return {"options": names, "answer": top[0]["name"], "answer_count": top[0]["count"]}


def window_block(yt, tz, scope, urls, since):
    """Wspólne agregaty dla jednego okna czasu (scope: "year" = rok edycji, "all" = całe archiwum).

    `yt` — posortowane filmy YouTube (bez reklam i Music) z okna. Zwraca (blok, kontekst).
    Te same funkcje i kształty dla obu części strony.
    """
    local = [e["time"].astimezone(tz) for e in yt]
    hours, wd = [0] * 24, [0] * 7
    per_day = Counter()
    for t in local:
        hours[t.hour] += 1
        wd[t.weekday()] += 1
        per_day[t.date()] += 1
    busiest = max(per_day.items(), key=lambda kv: (kv[1], -kv[0].toordinal()))
    peak_hour = max(range(24), key=lambda h: (hours[h], -h))
    known = [e for e in yt if not e["removed"]]
    with_ch = [e for e in known if e["channel"]]
    ch_count = Counter(e["channel"] for e in with_ch)
    by_ch = defaultdict(list)
    for e in with_ch:
        by_ch[e["channel"]].append(e)

    rituals = []

    def ranked(name, count):
        dv, share1, rit = detect_ritual(by_ch[name], tz)
        row = with_url({"name": name, "count": count, "share": round(count / len(with_ch), 4),
                        "since": since.get(name), "distinct_videos": dv, "top_video_share": share1,
                        "ritual": None}, urls)
        if rit:
            row["ritual"] = {k: v for k, v in rit.items() if not k.startswith("_")}
            if all(n != name for n, _ in rituals):
                rituals.append((name, rit))
        return row

    top = [ranked(n, c) for n, c in sorted(ch_count.items(), key=lambda kv: (-kv[1], kv[0]))[:10]]
    top_channel = None
    if top:
        t0 = top[0]
        mine = by_ch[t0["name"]]
        top_channel = dict(t0, first_seen=fmt_day(mine[0]["time"].astimezone(tz).date()),
                           rank2_gap=t0["count"] - (top[1]["count"] if len(top) > 1 else 0))
        if scope == "year":
            pm = Counter(e["time"].astimezone(tz).month for e in mine)
            best = max(pm.items(), key=lambda kv: (kv[1], -kv[0]))[0]
            top_channel.update(peak_month=MONTHS_NOM[best - 1], peak_month_count=pm[best])
        else:
            py = Counter(e["time"].astimezone(tz).year for e in mine)
            best = max(py.items(), key=lambda kv: (kv[1], -kv[0]))[0]
            top_channel.update(peak_year=best, peak_year_count=py[best],
                               last_seen=fmt_day(mine[-1]["time"].astimezone(tz).date()))

    rew = Counter(e["key"] for e in known if e["key"])
    label = {}
    for e in known:
        if e["key"]:
            label[e["key"]] = (e["title"], e["channel"])
    rewatched = [with_url({"title": label[k][0], "channel": label[k][1], "count": c}, urls, "channel")
                 for k, c in sorted(rew.items(), key=lambda kv: (-kv[1], label[kv[0]][0])) if c >= 2][:5]

    # Rytuały: seria (rok po roku albo miesiąc po miesiącu) odtworzeń jednego filmu.
    ritual_rows = []
    for name, rit in rituals:
        its = [e["time"].astimezone(tz) for e in by_ch[name] if e["key"] == rit["_key"]]
        if scope == "all":
            c = Counter(t.year for t in its)
            series = [{"label": f"'{str(y)[2:]}", "key": str(y), "count": c[y]}
                      for y in range(local[0].year, local[-1].year + 1)]
        else:
            c = Counter((t.year, t.month) for t in its)
            series = []
            y, m = local[0].year, 1 if scope == "year" else local[0].month
            while (y, m) <= (local[-1].year, local[-1].month):
                series.append({"label": MONTHS_SHORT[m - 1], "key": f"{y}-{m:02d}", "count": c[(y, m)]})
                y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        ritual_rows.append(with_url({"channel": name, **{k: v for k, v in rit.items() if not k.startswith("_")},
                                     "channel_count": ch_count[name],
                                     "first": fmt_day(its[0].date()), "last": fmt_day(its[-1].date()),
                                     "series": series}, urls, "channel"))

    def video_card(e):
        if not e:
            return None
        t = e["time"].astimezone(tz)
        return with_url({"title": e["title"], "channel": e["channel"], "date": fmt_day(t.date()),
                         "time": t.strftime("%H:%M")}, urls, "channel")

    wd_i = max(range(7), key=lambda i: (wd[i], -i))
    shorts = sum(1 for e in yt if e["short"])
    night = sum(hours[h] for h in NIGHT_HOURS)
    block = {
        "totals": {"videos": len(yt), "long": len(yt) - shorts, "shorts": shorts,
                   "removed": sum(1 for e in yt if e["removed"]),
                   "no_channel": sum(1 for e in known if not e["channel"]),
                   "active_days": len(per_day), "channels": len(ch_count)},
        "hours": hours,
        "weekdays": [{"label": WEEKDAYS[i], "count": wd[i]} for i in range(7)],
        "weekday_top": {"label": WEEKDAYS[wd_i], "name": WEEKDAYS_FULL[wd_i], "count": wd[wd_i],
                        "share": round(wd[wd_i] / len(yt), 4)},
        "peak_hour": peak_hour,
        "busiest_day": {"date": busiest[0].isoformat(), "label": fmt_day(busiest[0]), "count": busiest[1]},
        "longest_streak": longest_streak(per_day.keys()),
        "night": {"count": night, "share": round(night / len(yt), 4)},
        "top_channels": top,
        "top_channel": top_channel,
        "rewatched": rewatched,
        "rituals": ritual_rows,
        "first_video": video_card(next((e for e in yt if not e["removed"]), None)),
        "last_video": video_card(next((e for e in reversed(yt) if not e["removed"]), None)),
    }
    ctx = {"per_day": per_day, "with_ch": with_ch, "ch_count": ch_count, "hours": hours,
           "first_d": local[0].date(), "last_d": local[-1].date(), "shorts": shorts, "night": night}
    return block, ctx


def aggregate(records, searches=None, tz_name="Europe/Warsaw", year=None, synthetic=False, meta=None):
    tz = ZoneInfo(tz_name)
    entries = [e for e in (classify(r) for r in records) if e]
    locales = Counter(e["locale"] for e in entries if e["locale"])
    watches_all = [e for e in entries if e["kind"] == "watch"]
    ads = [e for e in watches_all if e["ad"]]
    watches = [e for e in watches_all if not e["ad"]]
    if not watches:
        raise InputError("Brak obejrzanych filmów w pliku.")
    start, end, mode = pick_window(watches, tz, year)

    def inwin(e):
        return start <= e["time"].astimezone(tz).date() < end

    win = sorted((e for e in watches if inwin(e)), key=lambda e: e["time"])
    yt = [e for e in win if not e["music"]]
    music = [e for e in win if e["music"]]
    if not yt:
        raise InputError("W wybranym okresie nie ma filmów YouTube.")
    ads_in = sum(1 for e in ads if inwin(e))
    # Całe archiwum (część I): YouTube bez reklam i Music, do końca okna edycji.
    hist = sorted((e for e in watches if not e["music"] and e["time"].astimezone(tz).date() < end),
                  key=lambda e: e["time"])
    urls = channel_urls(hist)
    by_year = Counter(e["time"].astimezone(tz).year for e in hist)
    y0, y1 = min(by_year), max(by_year)
    per_year = [{"year": y, "count": by_year[y]} for y in range(y0, y1 + 1)]
    history = {"first_year": y0, "total": len(hist), "years": y1 - y0 + 1}
    hist_ch = [e for e in hist if not e["removed"] and e["channel"]]
    prior_ch = {e["channel"] for e in hist_ch if e["time"].astimezone(tz).date() < start}
    ch_since = {}
    for e in hist_ch:
        ch_since.setdefault(e["channel"], e["time"].astimezone(tz).year)
    srch = [e for e in (classify(r) for r in (searches or [])) if e and e["kind"] == "search" and inwin(e)]
    srch += [e for e in entries if e["kind"] == "search" and inwin(e)]  # wyszukiwania wmieszane w plik

    blk, ctx = window_block(yt, tz, "year", urls, ch_since)
    all_blk, all_ctx = window_block(hist, tz, "all", urls, ch_since)
    first_d, last_d = ctx["first_d"], ctx["last_d"]
    per_month = Counter((t.year, t.month) for t in (e["time"].astimezone(tz) for e in yt))
    months = []
    y, m = (start.year, start.month) if mode == "year" else (first_d.year, first_d.month)
    while (y, m) <= (last_d.year, last_d.month):
        # niepełny miesiąc: okres zaczyna/kończy się w jego środku (np. eksport z 4 grudnia)
        nxt = date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)
        partial = last_d < nxt - timedelta(days=1) if (y, m) == (last_d.year, last_d.month) else False
        if mode == "last12" and (y, m) == (first_d.year, first_d.month) and first_d.day > 1:
            partial = True
        months.append({"key": f"{y}-{m:02d}", "label": MONTHS_SHORT[m - 1], "count": per_month[(y, m)],
                       "partial": partial})
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)

    with_ch, ch_count = ctx["with_ch"], ctx["ch_count"]
    top = blk["top_channels"]
    # Nowe tropy: kanały z okresu edycji, których nie ma w żadnym wcześniejszym wpisie archiwum.
    new_ch = Counter({n: c for n, c in ch_count.items() if n not in prior_ch})
    new_channels = {"count": len(new_ch), "videos": sum(new_ch.values()),
                    "share": round(len(new_ch) / len(ch_count), 4) if ch_count else 0.0,
                    "top": rank(new_ch, 5, urls)}
    # Kanał miesiąca: najczęstszy kanał w każdym miesiącu okresu.
    by_month_ch = defaultdict(Counter)
    for e in with_ch:
        t = e["time"].astimezone(tz)
        by_month_ch[f"{t.year}-{t.month:02d}"][e["channel"]] += 1
    channel_of_month = []
    for m in months:
        best = rank(by_month_ch.get(m["key"], Counter()), 1)
        channel_of_month.append(with_url({"key": m["key"], "label": MONTHS_NOM[int(m["key"][5:]) - 1],
                                          "name": best[0]["name"] if best else None,
                                          "count": best[0]["count"] if best else 0, "partial": m["partial"]}, urls))
    # Wierni od lat: ilu z top 10 okresu oglądałeś już w pierwszych latach archiwum.
    loyalty = None
    ly1 = min(y0 + LOYALTY_YEARS - 1, start.year - 1)
    if ly1 >= y0 and top:
        early = {e["channel"] for e in hist_ch if y0 <= e["time"].astimezone(tz).year <= ly1}
        rows = [with_url({"name": t["name"], "count": t["count"], "since": ch_since.get(t["name"]),
                          "loyal": t["name"] in early}, urls) for t in top]
        loyalty = {"from_year": y0, "to_year": ly1, "of": len(rows),
                   "count": sum(r["loyal"] for r in rows), "channels": rows}

    shorts, night = ctx["shorts"], ctx["night"]
    window_days = (last_d - (start if mode == "year" else first_d)).days + 1

    music_stats = None
    if music:
        art = Counter(e["channel"] for e in music if e["channel"])
        music_stats = {"plays": len(music), "distinct_artists": len(art),
                       "artists": [{"name": n, "count": c}
                                   for n, c in sorted(art.items(), key=lambda kv: (-kv[1], kv[0]))[:5]]}

    stats = {
        "shorts_detectable": shorts > 0, "shorts_share": shorts / len(yt), "night_share": night / len(yt),
        "streak": blk["longest_streak"]["days"], "active_ratio": len(ctx["per_day"]) / window_days,
        "music_share": len(music) / (len(yt) + len(music)),
        "top1_share": top[0]["share"] if top else 0.0,
        "top10_share": sum(t["count"] for t in top) / len(with_ch) if with_ch else 0.0,
        "channels": len(ch_count), "peak_hour": blk["peak_hour"],
    }
    edition = f"Edycja {year}" if mode == "year" else "Ostatnie 12 miesięcy"
    all_first = all_ctx["first_d"]
    all_time = dict(all_blk, first_year=y0, last_year=y1, years=y1 - y0 + 1, per_year=per_year,
                    peak_year=max(per_year, key=lambda y: (y["count"], -y["year"])),
                    range={"first": all_first.isoformat(), "last": all_ctx["last_d"].isoformat(),
                           "days": (all_ctx["last_d"] - all_first).days + 1,
                           "label": fmt_range(all_first, all_ctx["last_d"])})
    data = {
        "schema": 2,
        "synthetic": bool(synthetic),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tz": tz_name,
        "edition": f"{edition} · {fmt_range(first_d, last_d)}",
        "range": {"mode": mode, "first": first_d.isoformat(), "last": last_d.isoformat(),
                  "days": (last_d - first_d).days + 1, "label": fmt_range(first_d, last_d)},
        "source": {"input": (meta or {}).get("input"), "locale": "/".join(sorted(locales)) or None,
                   "search_history": searches is not None or bool(srch)},
        "per_year": per_year,
        "history": history,
        "all_time": all_time,
        "period_label": str(year) if mode == "year" else "12 miesięcy",
        "yoy": year_over_year(hist, tz, year, last_d, len(yt)) if mode == "year" else None,
        "per_month": months,
        "new_channels": new_channels,
        "channel_of_month": channel_of_month,
        "loyalty": loyalty,
        "active_dates": sorted(d.isoformat() for d in ctx["per_day"]),  # tylko daty, do paska serii
        "music": music_stats,
        "quiz": build_quiz(top),
        "archetype": derive_archetype(stats),
        "notes": {"watch_time": "Takeout nie zawiera długości filmów ani czasu oglądania — nie szacujemy godzin."},
    }
    data.update(blk)  # część II: te same klucze co w all_time, liczone tylko z okna edycji
    data["totals"].update(ads_excluded=ads_in, music_plays=len(music),
                          searches=len(srch) if (searches is not None or srch) else None)
    data["shorts"] = {"detectable": shorts > 0, "count": shorts, "share": round(shorts / len(yt), 4)}
    if data["synthetic"]:
        data = drop_channel_urls(data)
    assert_no_urls(data)
    return data


def load_list(path):
    """Plik listy: jedna pozycja na linię, białe znaki obcięte, puste linie i „#” komentarze pomijane."""
    out = []
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.append(line)
    return out


def _channel_names(rec):
    """Nazwa kanału z rekordu w obu postaciach: surowa (po strip) i taka, jaka trafia do data.json."""
    subs = rec.get("subtitles") if isinstance(rec, dict) else None
    if not subs or not isinstance(subs[0], dict) or not isinstance(subs[0].get("name"), str):
        return set()
    raw = subs[0]["name"].strip()
    return {raw, clean_text(TOPIC_RE.sub("", raw), 60)} - {""}


def drop_excluded(records, channels=(), titles=()):
    """Usuwa rekordy wykluczonych kanałów (dokładna nazwa po strip) i tytułów (podciąg, bez wielkości liter).

    Działa na surowych rekordach Takeout, PRZED klasyfikacją i agregacją — wszystkie liczby, rankingi,
    kanał miesiąca, nowe kanały, wierność, rytuały, pierwszy/ostatni film i quiz liczą się tak, jakby
    tych rekordów nigdy nie było. Zwraca (zachowane, liczba_usuniętych).
    """
    ch = {c.strip() for c in channels if c and c.strip()}
    ts = [t.strip().lower() for t in titles if t and t.strip()]
    if not ch and not ts:
        return list(records), 0
    kept = []
    for r in records:
        if ch and _channel_names(r) & ch:
            continue
        if ts and isinstance(r, dict):
            title = str(r.get("title") or "").lower()
            if any(t in title for t in ts):
                continue
        kept.append(r)
    return kept, len(records) - len(kept)


def drop_channel_urls(obj):
    """Usuwa każdy klucz `url` (linki do kanałów) — dla danych syntetycznych z wymyślonymi kanałami."""
    if isinstance(obj, dict):
        return {k: drop_channel_urls(v) for k, v in obj.items() if k != "url"}
    if isinstance(obj, list):
        return [drop_channel_urls(v) for v in obj]
    return obj


# Jedyny dozwolony adres w wyniku: strona kanału, wyłącznie pod kluczem „url”.
CHANNEL_URL_RE = re.compile(r"^https://www\.youtube\.com/channel/UC[A-Za-z0-9_-]{22}$")
URLISH = re.compile(r"https?:|www\.|youtube\.com|youtu\.be|watch\?v=|/shorts/|/channel/|/post/|google\.com"
                    r"|\bUC[A-Za-z0-9_-]{22}\b", re.I)


def assert_no_urls(obj, path="$"):
    """Fail-closed: żadnych URL-i/ID filmów. Wyjątek: `url` == dokładny wzorzec strony kanału."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "url":
                if not (isinstance(v, str) and CHANNEL_URL_RE.fullmatch(v)):
                    raise ValueError(f"Niedozwolony url w wyniku: {path}.{k}")
                continue
            assert_no_urls(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            assert_no_urls(v, f"{path}[{i}]")
    elif isinstance(obj, str) and URLISH.search(obj):
        raise ValueError(f"URL/ID w wyniku: {path}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="YouTube Wrapped — ekstraktor Takeout")
    ap.add_argument("--input", required=True, help="Takeout .zip albo historia oglądania.json / watch-history.json")
    ap.add_argument("--out", default="web/data.json")
    ap.add_argument("--tz", default="Europe/Warsaw")
    ap.add_argument("--year", type=int, default=None, help="rok edycji; bez danych z tego roku → ostatnie 12 mies.")
    ap.add_argument("--synthetic", action="store_true", help="oznacz wynik jako DANE TESTOWE")
    ap.add_argument("--exclude-channels", metavar="FILE", default=None,
                    help="plik: jedna nazwa kanału na linię (dokładnie, po strip; # = komentarz) — "
                         "rekordy tych kanałów są usuwane przed całą agregacją")
    ap.add_argument("--exclude-titles", metavar="FILE", default=None,
                    help="plik: jedna fraza na linię — rekordy, których tytuł ją zawiera (bez wielkości liter), "
                         "są usuwane przed całą agregacją")
    a = ap.parse_args(argv)
    try:
        recs, srch, meta = load_input(a.input)
        lists = {}
        for key, path in (("channels", a.exclude_channels), ("titles", a.exclude_titles)):
            if path:
                if not Path(path).is_file():
                    raise InputError(f"Nie ma pliku listy wykluczeń: {path}")
                lists[key] = load_list(path)
        dropped = 0
        if lists:
            recs, dropped = drop_excluded(recs, lists.get("channels", ()), lists.get("titles", ()))
            if srch is not None and lists.get("titles"):
                srch, _ = drop_excluded(srch, (), lists["titles"])
            print(f"wykluczenia: usunięto {dropped} rekordów przed agregacją", file=sys.stderr)
        data = aggregate(recs, srch, a.tz, a.year, synthetic=a.synthetic or meta["marker"], meta=meta)
    except InputError as e:
        print(f"BŁĄD: {e}", file=sys.stderr)
        return 2
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    t = data["totals"]
    print(f"{out}: {data['edition']} · filmów {t['videos']} · kanałów {t['channels']} · reklam pominiętych "
          f"{t['ads_excluded']} · Music {t['music_plays']} · typ: {data['archetype']['full_name']}"
          + (" · DANE TESTOWE" if data["synthetic"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
