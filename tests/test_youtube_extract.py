"""Testy ekstraktora YouTube (skopiowane z youtube-wrapped, ścieżki dopasowane do wrapped-factory).
Uruchom: python3 -m unittest discover -s tests -v"""
import json
import re
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wf_paths import yt_extract, yt_fixture  # noqa: E402

extract = yt_extract()
make_fixture = yt_fixture()


def rec(title, url=None, channel=None, time="2026-03-01T18:22:11.123Z", header="YouTube", details=None):
    r = {"header": header, "title": title}
    if url:
        r["titleUrl"] = url
    if channel:
        r["subtitles"] = [{"name": channel, "url": "https://www.youtube.com/channel/UCabcdefghijklmnopqrstuv"}]
    r["time"] = time
    r["products"] = ["YouTube"]
    r["activityControls"] = ["YouTube watch history"]
    if details:
        r["details"] = details
    return r


W = "https://www.youtube.com/watch?v="
CH_URL = "https://www.youtube.com/channel/UCabcdefghijklmnopqrstuv"


class Tmp(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="ytw-test-"))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)


class LoadInput(Tmp):
    def test_pl_zip_found_by_name(self):
        z = make_fixture.write(self.dir / "takeout.zip", "pl", n=300)
        recs, srch, meta = extract.load_input(z)
        self.assertEqual(len(recs), 300)
        self.assertTrue(srch)
        self.assertTrue(meta["marker"])
        self.assertIn("historia oglądania.json", meta["files"][0])

    def test_en_zip_found_by_name(self):
        z = make_fixture.write(self.dir / "takeout-en.zip", "en", n=300, marker=False)
        recs, _, meta = extract.load_input(z)
        self.assertEqual(len(recs), 300)
        self.assertFalse(meta["marker"])
        self.assertTrue(meta["files"][0].endswith("watch-history.json"))

    def test_json_input_and_sibling_marker(self):
        j = make_fixture.write(self.dir / "historia oglądania.json", "pl", n=200, fmt="json")
        recs, srch, meta = extract.load_input(j)
        self.assertEqual(len(recs), 200)
        self.assertIsNone(srch)
        self.assertTrue(meta["marker"])
        self.assertEqual(meta["input"], "json")

    def test_zip_without_utf8_flag_cp437_name(self):
        # niektóre archiwizery nie ustawiają flagi UTF-8 — nazwa przychodzi jako cp437
        p = self.dir / "legacy.zip"
        name = "Takeout/YouTube i YouTube Music/historia/historia oglądania.json"
        class LegacyInfo(zipfile.ZipInfo):  # zapisuje bajty UTF-8 nazwy BEZ flagi 0x800
            def _encodeFilenameFlags(self):
                return self.filename.encode("utf-8"), self.flag_bits & ~0x800

        with zipfile.ZipFile(p, "w") as z:
            z.writestr(LegacyInfo(name), json.dumps([rec("Obejrzano A", W + "aaaaaaaaaaa", "K")]))
        with zipfile.ZipFile(p) as z:
            self.assertFalse(z.infolist()[0].flag_bits & 0x800)
            self.assertNotEqual(z.infolist()[0].filename, name)  # zipfile widzi mojibake
        recs, _, _ = extract.load_input(p)
        self.assertEqual(len(recs), 1)

    def test_html_export_rejected_with_hint(self):
        p = self.dir / "html.zip"
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("Takeout/YouTube i YouTube Music/historia/historia oglądania.html", "<html></html>")
        with self.assertRaisesRegex(extract.InputError, "JSON"):
            extract.load_input(p)

    def test_missing_file_in_zip(self):
        p = self.dir / "empty.zip"
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("Takeout/inne.json", "[]")
        with self.assertRaises(extract.InputError):
            extract.load_input(p)


class Classify(unittest.TestCase):
    def test_pl_and_en_prefixes(self):
        a = extract.classify(rec("Obejrzano Film A", W + "AAAAAAAAAAA", "Kanał"))
        b = extract.classify(rec("Watched Film A", W + "AAAAAAAAAAA", "Channel"))
        self.assertEqual((a["kind"], a["locale"], a["title"]), ("watch", "pl", "Film A"))
        self.assertEqual((b["kind"], b["locale"], b["title"]), ("watch", "en", "Film A"))

    def test_search_records(self):
        for t in ("Wyszukano kot noir", "Searched for noir cat"):
            self.assertEqual(extract.classify(rec(t, "https://www.youtube.com/results?search_query=x"))["kind"], "search")

    def test_ads_flagged_both_locales(self):
        for d in ("Z reklam Google", "From Google Ads"):
            e = extract.classify(rec("Obejrzano Reklama", W + "BBBBBBBBBBB", details=[{"name": d}]))
            self.assertTrue(e["ad"], d)

    def test_removed_variants(self):
        bare = extract.classify(rec("Obejrzano " + W + "CCCCCCCCCCC", W + "CCCCCCCCCCC"))
        phrase_pl = extract.classify(rec("Obejrzano film, który został usunięty"))
        phrase_en = extract.classify(rec("Watched a video that has been removed"))
        for e in (bare, phrase_pl, phrase_en):
            self.assertEqual(e["kind"], "watch")
            self.assertTrue(e["removed"])
            self.assertEqual(e["title"], "")
            self.assertIsNone(e["channel"])

    def test_shorts_and_music(self):
        s = extract.classify(rec("Obejrzano krótki", "https://www.youtube.com/shorts/DDDDDDDDDDD", "K"))
        m = extract.classify(rec("Obejrzano Piosenka", "https://music.youtube.com/watch?v=EEEEEEEEEEE",
                                 "Artysta – temat", header="YouTube Music"))
        self.assertTrue(s["short"])
        self.assertTrue(m["music"])
        self.assertEqual(m["channel"], "Artysta")
        en = extract.classify(rec("Watched Song", "https://music.youtube.com/watch?v=EEEEEEEEEEE", "Band - Topic",
                                  header="YouTube Music"))
        self.assertEqual(en["channel"], "Band")

    def test_real_takeout_non_watch_records(self):
        # Prawdziwy eksport EN 2026: posty społeczności, kliknięcia reklam, ankiety.
        post = extract.classify(rec("Viewed Post of a channel",
                                    "https://www.youtube.com/post/UgkxAAAAAAAAAAAAAAAAAAAAAAAAA", "Kanał"))
        visit = extract.classify(rec("Visited Sklep", "https://www.google.com/url?q=x",
                                     details=[{"name": "From Google Ads"}]))
        survey = extract.classify(rec("Answered survey question", None, "K"))
        self.assertEqual(post["kind"], "post")
        self.assertEqual(visit["kind"], "other")
        self.assertEqual(survey["kind"], "other")

    def test_time_formats(self):
        for t in ("2026-03-01T18:22:11.123Z", "2026-03-01T18:22:11Z", "2026-03-01T18:22:11.123456789Z"):
            self.assertIsNotNone(extract.classify(rec("Obejrzano X", W + "AAAAAAAAAAA", "K", time=t)), t)
        self.assertIsNone(extract.classify(rec("Obejrzano X", time="wczoraj")))


class Aggregate(unittest.TestCase):
    def test_timezone_conversion_warsaw(self):
        # 23:30 UTC 31 grudnia 2025 = 00:30 1 stycznia 2026 w Warszawie (CET, +1)
        # 22:30 UTC 30 czerwca 2026 = 00:30 1 lipca w Warszawie (CEST, +2)
        rs = [rec("Obejrzano A", W + "AAAAAAAAAAA", "K1", time="2025-12-31T23:30:00Z"),
              rec("Obejrzano B", W + "BBBBBBBBBBB", "K1", time="2026-06-30T22:30:00.5Z"),
              rec("Obejrzano C", W + "CCCCCCCCCCC", "K2", time="2026-07-01T12:00:00Z")]
        d = extract.aggregate(rs, year=2026)
        self.assertEqual(d["totals"]["videos"], 3)
        self.assertEqual(d["hours"][0], 2)
        self.assertEqual(d["hours"][14], 1)
        self.assertEqual(d["range"]["first"], "2026-01-01")
        jul = next(m for m in d["per_month"] if m["key"] == "2026-07")
        self.assertEqual(jul["count"], 2)
        self.assertEqual(d["night"]["count"], 2)
        # ta sama dana w UTC dałaby rok 2025 → wykluczone
        d_utc = extract.aggregate(rs, tz_name="UTC", year=2026)
        self.assertEqual(d_utc["totals"]["videos"], 2)

    def test_ads_excluded_and_counted(self):
        rs = [rec("Obejrzano A", W + "AAAAAAAAAAA", "K"),
              rec("Obejrzano Reklama", W + "BBBBBBBBBBB", details=[{"name": "Z reklam Google"}])]
        d = extract.aggregate(rs, year=2026)
        self.assertEqual(d["totals"]["videos"], 1)
        self.assertEqual(d["totals"]["ads_excluded"], 1)
        self.assertNotIn("Reklama", json.dumps(d, ensure_ascii=False))

    def test_removed_counted_but_not_ranked(self):
        rs = [rec("Obejrzano A", W + "AAAAAAAAAAA", "K", time="2026-03-01T10:00:00Z"),
              rec("Obejrzano " + W + "ZZZZZZZZZZZ", W + "ZZZZZZZZZZZ", time="2026-03-02T10:00:00Z"),
              rec("Obejrzano " + W + "ZZZZZZZZZZZ", W + "ZZZZZZZZZZZ", time="2026-03-03T10:00:00Z"),
              rec("Obejrzano film, który został usunięty", time="2026-03-04T10:00:00Z")]
        d = extract.aggregate(rs, year=2026)
        self.assertEqual(d["totals"]["videos"], 4)
        self.assertEqual(d["totals"]["removed"], 3)
        self.assertEqual(d["rewatched"], [])
        self.assertEqual([c["name"] for c in d["top_channels"]], ["K"])
        self.assertEqual(d["last_video"]["title"], "A")

    def test_music_separate(self):
        rs = [rec("Obejrzano A", W + "AAAAAAAAAAA", "K"),
              rec("Obejrzano Song", "https://music.youtube.com/watch?v=MMMMMMMMMMM", "Pani Noc - Topic",
                  header="YouTube Music")]
        d = extract.aggregate(rs, year=2026)
        self.assertEqual(d["totals"]["videos"], 1)
        self.assertEqual(d["totals"]["music_plays"], 1)
        self.assertEqual(d["music"]["artists"][0]["name"], "Pani Noc")
        self.assertNotIn("Pani Noc", [c["name"] for c in d["top_channels"]])

    def test_rewatch_streak_busiest(self):
        rs = [rec("Obejrzano A", W + "AAAAAAAAAAA", "K", time=f"2026-05-0{d}T10:00:00Z") for d in (1, 2, 3)]
        rs += [rec("Obejrzano B", W + "BBBBBBBBBBB", "K", time="2026-05-03T11:00:00Z"),
               rec("Obejrzano C", W + "CCCCCCCCCCC", "K", time="2026-05-07T11:00:00Z")]
        d = extract.aggregate(rs, year=2026)
        self.assertEqual(d["rewatched"][0], {"title": "A", "channel": "K", "count": 3, "url": CH_URL})
        self.assertEqual(d["longest_streak"], {"days": 3, "from": "2026-05-01", "to": "2026-05-03"})
        self.assertEqual(d["busiest_day"]["count"], 2)
        self.assertEqual(d["busiest_day"]["label"], "3 maja 2026")

    def test_window_falls_back_to_last_12_months(self):
        rs = [rec("Obejrzano A", W + "AAAAAAAAAAA", "K", time="2025-02-01T10:00:00Z"),
              rec("Obejrzano B", W + "BBBBBBBBBBB", "K", time="2025-11-20T10:00:00Z"),
              rec("Obejrzano C", W + "CCCCCCCCCCC", "K", time="2024-10-01T10:00:00Z")]
        d = extract.aggregate(rs, year=2026)
        self.assertEqual(d["range"]["mode"], "last12")
        self.assertTrue(d["edition"].startswith("Ostatnie 12 miesięcy"))
        self.assertEqual(d["totals"]["videos"], 2)
        self.assertEqual(d["range"]["first"], "2025-02-01")

    def test_per_year_history_beyond_window(self):
        rs = [rec("Watched A", W + "AAAAAAAAAAA", "K", time="2016-05-01T10:00:00Z"),
              rec("Watched B", W + "BBBBBBBBBBB", "K", time="2018-05-01T10:00:00Z"),
              rec("Watched C", W + "CCCCCCCCCCC", "K", time="2026-03-01T10:00:00Z"),
              rec("Watched D", W + "DDDDDDDDDDD", "K", time="2026-03-02T10:00:00Z"),
              rec("Watched Ad", W + "EEEEEEEEEEE", time="2026-03-02T11:00:00Z",
                  details=[{"name": "From Google Ads"}])]
        d = extract.aggregate(rs, year=2026)
        self.assertEqual([(y["year"], y["count"]) for y in d["per_year"]],
                         [(2016, 1), (2017, 0), (2018, 1), (2019, 0), (2020, 0), (2021, 0),
                          (2022, 0), (2023, 0), (2024, 0), (2025, 0), (2026, 2)])
        self.assertEqual(d["history"], {"first_year": 2016, "total": 4, "years": 11})

    def test_partial_last_month_flagged(self):
        rs = [rec("Obejrzano A", W + "AAAAAAAAAAA", "K", time="2026-01-15T10:00:00Z"),
              rec("Obejrzano B", W + "BBBBBBBBBBB", "K", time="2026-03-04T10:00:00Z")]
        d = extract.aggregate(rs, year=2026)
        self.assertEqual([m["key"] for m in d["per_month"]], ["2026-01", "2026-02", "2026-03"])
        self.assertEqual([m["partial"] for m in d["per_month"]], [False, False, True])


def w(title, vid, ch, time):
    return rec("Watched " + title, W + vid.ljust(11, "x"), ch, time=time)


class TwoParts(unittest.TestCase):
    """Część I (całe archiwum) vs część II (rok edycji)."""

    def setUp(self):
        T = "T12:00:00Z"
        self.rs = [
            w("Pierwszy", "first", "Stary", "2016-05-02" + T),     # pierwszy film archiwum
            w("Stary2", "old2", "Stary", "2017-01-05" + T),
            w("Wierny", "loy1", "Wierny", "2019-03-01" + T),
            w("Pozno", "late1", "Pozny", "2022-03-01" + T),         # po oknie lojalności (2016–2020)
            w("Rok25a", "p25a", "Stary", "2025-02-01" + T),
            w("Rok25b", "p25b", "Stary", "2025-03-01" + T),
            w("Rok25c", "p25c", "Stary", "2025-11-01" + T),         # po 7 marca → poza „tym samym okresem”
            w("Nowy1", "new1", "Nowy", "2026-01-10" + T),
            w("Nowy2", "new2", "Nowy", "2026-01-11" + T),
            w("Nowy3", "new3", "Nowy", "2026-02-11" + T),
            w("Wierny26", "loy2", "Wierny", "2026-02-12" + T),
            w("Wierny26b", "loy3", "Wierny", "2026-02-13" + T),
            w("Stary26", "old3", "Stary", "2026-03-01" + T),
            w("Pozny26", "late2", "Pozny", "2026-03-02" + T),
            w("Swiezy", "fresh", "Świeży", "2026-03-07" + T),
            rec("Watched Ad", W + "adadadadada", time="2026-03-03" + T, details=[{"name": "From Google Ads"}]),
        ]
        self.d = extract.aggregate(self.rs, year=2026)

    def test_alltime_block(self):
        a = self.d["all_time"]
        self.assertEqual((a["first_year"], a["last_year"], a["years"], a["totals"]["videos"]), (2016, 2026, 11, 15))
        self.assertEqual(a["totals"]["channels"], 5)
        t0 = a["top_channels"][0]
        self.assertEqual((t0["name"], t0["count"], t0["since"], t0["url"]), ("Stary", 6, 2016, CH_URL))
        self.assertEqual([c["name"] for c in a["top_channels"]], ["Stary", "Nowy", "Wierny", "Pozny", "Świeży"])
        self.assertEqual(a["first_video"]["title"], "Pierwszy")
        self.assertEqual(a["first_video"]["date"], "2 maja 2016")
        self.assertEqual(a["peak_year"], {"year": 2026, "count": 8})

    def test_new_channels_not_seen_in_earlier_years(self):
        n = self.d["new_channels"]
        self.assertEqual(n["count"], 2)              # Nowy, Świeży — Stary/Wierny/Pozny znane wcześniej
        self.assertEqual(n["videos"], 4)
        self.assertEqual(n["top"], [{"name": "Nowy", "count": 3, "url": CH_URL}, {"name": "Świeży", "count": 1, "url": CH_URL}])
        self.assertEqual(n["share"], round(2 / 5, 4))

    def test_channel_of_month(self):
        com = {m["key"]: (m["name"], m["count"]) for m in self.d["channel_of_month"]}
        self.assertEqual(com["2026-01"], ("Nowy", 2))
        self.assertEqual(com["2026-02"], ("Wierny", 2))
        # marzec: Stary, Pozny, Świeży po 1 → remis rozstrzygany alfabetycznie
        self.assertEqual(com["2026-03"], ("Pozny", 1))
        self.assertEqual([m["label"] for m in self.d["channel_of_month"]], ["styczeń", "luty", "marzec"])

    def test_year_over_year(self):
        y = self.d["yoy"]
        self.assertEqual((y["year"], y["prev_year"], y["count"]), (2026, 2025, 8))
        self.assertEqual((y["prev_total"], y["prev_same_period"]), (3, 2))
        self.assertEqual(y["change_full"], round(5 / 3, 4))
        self.assertEqual(y["change_same_period"], 3.0)
        self.assertEqual(y["until"], "7 marca")

    def test_yoy_without_previous_year(self):
        d = extract.aggregate([w("A", "aaa", "K", "2026-01-01T12:00:00Z")], year=2026)
        self.assertEqual(d["yoy"]["prev_total"], 0)
        self.assertIsNone(d["yoy"]["change_full"])

    def test_loyalty_early_years(self):
        lo = self.d["loyalty"]
        self.assertEqual((lo["from_year"], lo["to_year"], lo["of"]), (2016, 2020, 5))
        self.assertEqual(lo["count"], 2)             # Stary (2016), Wierny (2019); Pozny dopiero 2022
        rows = {r["name"]: (r["loyal"], r["since"]) for r in lo["channels"]}
        self.assertEqual(rows["Pozny"], (False, 2022))
        self.assertEqual(rows["Stary"], (True, 2016))
        self.assertEqual(rows["Nowy"], (False, 2026))

    def test_loyalty_none_without_history(self):
        d = extract.aggregate([w("A", "aaa", "K", "2026-01-01T12:00:00Z")], year=2026)
        self.assertIsNone(d["loyalty"])

    def test_weekday_top(self):
        wt = self.d["weekday_top"]
        counts = [x["count"] for x in self.d["weekdays"]]
        self.assertEqual(wt["count"], max(counts))
        self.assertEqual(wt["label"], self.d["weekdays"][counts.index(max(counts))]["label"])
        self.assertEqual(self.d["period_label"], "2026")

    def test_yearly_part_still_scoped_to_year(self):
        self.assertEqual(self.d["totals"]["videos"], 8)
        self.assertEqual(self.d["totals"]["channels"], 5)
        self.assertEqual(self.d["first_video"]["title"], "Nowy1")
        self.assertEqual(self.d["top_channel"]["peak_month"], "styczeń")


CHANNEL_URL = re.compile(r"^https://www\.youtube\.com/channel/UC[A-Za-z0-9_-]{22}$")


def strip_channel_urls(obj, bad):
    """Usuwa `url` kanałów (sprawdzając wzorzec); każdy inny `url` → `bad`."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k == "url":
                if not (isinstance(v, str) and CHANNEL_URL.match(v)):
                    bad.append(v)
                continue
            out[k] = strip_channel_urls(v, bad)
        return out
    if isinstance(obj, list):
        return [strip_channel_urls(v, bad) for v in obj]
    return obj


class Privacy(Tmp):
    URLISH = re.compile(r"https?:|www\.|youtube\.com|youtu\.be|watch\?v=|/shorts/|/channel/|/post/|google\.com"
                        r"|search_query")

    def scrub(self, text):
        bad = []
        rest = json.dumps(strip_channel_urls(json.loads(text), bad), ensure_ascii=False)
        self.assertEqual(bad, [])
        return rest

    def test_full_fixture_has_no_urls_or_ids(self):
        z = make_fixture.write(self.dir / "t.zip", "pl", n=1500, history=True)
        out = self.dir / "data.json"
        self.assertEqual(extract.main(["--input", str(z), "--out", str(out), "--year", "2026"]), 0)
        text = out.read_text(encoding="utf-8")
        rest = self.scrub(text)
        self.assertIsNone(self.URLISH.search(rest))
        # DANE TESTOWE: kanały są wymyślone → żadnych linków do youtube.com (wrapped-factory)
        self.assertNotIn('"url"', text)
        self.assertNotIn("youtube.com", text)
        with zipfile.ZipFile(z) as zz:
            raw = zz.read("Takeout/YouTube i YouTube Music/historia/historia oglądania.json").decode()
        ids = set(re.findall(r"(?:v=|/shorts/)([A-Za-z0-9_-]{11})", raw))
        self.assertGreater(len(ids), 100)
        leaked = [i for i in ids if i in text]   # ID filmów nigdzie, także w `url`
        self.assertEqual(leaked, [])
        ch_ids = set(re.findall(r"/channel/(UC[A-Za-z0-9_-]{22})", raw))
        self.assertEqual([i for i in ch_ids if i in rest], [])  # ID kanałów tylko pod kluczem `url`
        # wyszukiwane frazy nie trafiają do wyniku — tylko ich liczba
        d = json.loads(text)
        self.assertEqual(d["totals"]["searches"], 120)
        self.assertTrue(d["synthetic"])

    def test_url_inside_title_is_stripped(self):
        rs = [rec("Obejrzano Zobacz https://evil.example/x teraz", W + "AAAAAAAAAAA", "K www.kanal.pl")]
        d = extract.aggregate(rs, year=2026)
        self.assertEqual(d["first_video"]["title"], "Zobacz teraz")
        self.assertEqual(d["first_video"]["channel"], "K")

    def test_assert_no_urls_fails_closed(self):
        with self.assertRaises(ValueError):
            extract.assert_no_urls({"a": ["ok", {"b": "https://x"}]})

    def test_assert_allows_only_exact_channel_url_under_url_key(self):
        ok = {"top": [{"name": "K", "url": CH_URL}]}
        extract.assert_no_urls(ok)
        bad = [
            {"name": "K", "link": CH_URL},                                       # inny klucz
            {"name": CH_URL},                                                    # w wartości tekstowej
            {"url": "https://www.youtube.com/watch?v=AAAAAAAAAAA"},              # film
            {"url": "https://youtu.be/AAAAAAAAAAA"},
            {"url": "https://www.youtube.com/post/UgkxAAAAAAAAAAAAAAAAAAAAAAAAA"},
            {"url": "https://www.google.com/url?q=x"},
            {"url": CH_URL + "?v=AAAAAAAAAAA"},                                  # doklejony film
            {"url": CH_URL[:-1]},                                                # 21 znaków po UC
            {"url": "http://www.youtube.com/channel/UCabcdefghijklmnopqrstuv"},  # bez https
            {"url": "https://www.youtube.com/@kanal"},
            {"url": None},
            {"title": "zobacz youtu.be/x"}, {"title": "a google.com b"}, {"title": "x /post/ y"},
        ]
        for b in bad:
            with self.assertRaises(ValueError, msg=b):
                extract.assert_no_urls({"x": [b]})

    def test_channel_url_only_from_valid_subtitle(self):
        good = extract.classify(rec("Watched A", W + "AAAAAAAAAAA", "K"))
        self.assertEqual(good["channel_url"], CH_URL)
        r = rec("Watched A", W + "AAAAAAAAAAA", "K")
        for u in ("https://www.youtube.com/watch?v=AAAAAAAAAAA", "https://www.youtube.com/channel/UCshort",
                  "https://evil.example/channel/UCabcdefghijklmnopqrstuv", "https://www.youtube.com/@K"):
            r["subtitles"][0]["url"] = u
            self.assertIsNone(extract.classify(r)["channel_url"], u)
        r["subtitles"][0]["url"] = "https://www.youtube.com/channel/UCzzzzzzzzzzzzzzzzzzzzzz"
        d = extract.aggregate([r], year=2026)
        self.assertEqual(d["top_channels"][0]["url"], "https://www.youtube.com/channel/UCzzzzzzzzzzzzzzzzzzzzzz")
        r["subtitles"][0]["url"] = "https://www.youtube.com/watch?v=AAAAAAAAAAA"
        d = extract.aggregate([r], year=2026)
        self.assertNotIn("url", d["top_channels"][0])

    def test_urls_attached_everywhere_a_channel_is_named(self):
        T = "T12:00:00Z"
        rs = [w("Old", "old", "Stary", "2017-03-01" + T)]
        rs += [w(f"V{i}", f"v{i}", "Stary", f"2026-01-{i + 1:02d}" + T) for i in range(5)]
        rs += [w("N", "nnn", "Nowy", "2026-02-01" + T), w("N", "nnn", "Nowy", "2026-02-02" + T)]
        d = extract.aggregate(rs, year=2026)
        a = d["all_time"]
        rows = (d["top_channels"] + a["top_channels"] + [d["top_channel"], a["top_channel"]] +
                d["new_channels"]["top"] + [m for m in d["channel_of_month"] if m["name"]] +
                d["loyalty"]["channels"] + d["rewatched"] + a["rewatched"] +
                [d["first_video"], d["last_video"], a["first_video"], a["last_video"]])
        self.assertTrue(rows)
        for r in rows:
            self.assertEqual(r.get("url"), CH_URL, r)

    def test_en_fixture_end_to_end_not_synthetic_without_marker(self):
        z = make_fixture.write(self.dir / "en.zip", "en", n=600, marker=False)
        out = self.dir / "d.json"
        self.assertEqual(extract.main(["--input", str(z), "--out", str(out), "--year", "2026"]), 0)
        d = json.loads(out.read_text())
        self.assertFalse(d["synthetic"])
        self.assertEqual(d["source"]["locale"], "en")
        self.assertGreater(d["totals"]["ads_excluded"], 0)
        self.assertIsNone(self.URLISH.search(self.scrub(out.read_text())))
        self.assertIn('"url": "https://www.youtube.com/channel/UC', out.read_text())  # prawdziwe dane: linki są
        self.assertEqual(extract.main(["--input", str(z), "--out", str(out), "--synthetic"]), 0)
        self.assertTrue(json.loads(out.read_text())["synthetic"])
        self.assertNotIn('"url"', out.read_text())  # --synthetic też usuwa linki


class AllTimeWindow(unittest.TestCase):
    """Te same agregaty na dwóch oknach: całe archiwum i rok edycji."""

    def setUp(self):
        T = "T{h:02d}:00:00Z"
        rs = []
        # 2018: seria 4 dni z rzędu (1–4 marca), kanał A, film „a1” 3 razy; o 20:00 UTC = 21:00 Warszawa (CET)
        for d in range(1, 5):
            rs.append(w("a1" if d < 4 else "a2", "a1" if d < 4 else "a2", "A", f"2018-03-0{d}" + T.format(h=20)))
        # 2019: rekordowa doba 3 filmy, kanał B; jeden o 01:00 UTC = 02:00 Warszawa (noc)
        rs += [w(f"b{h}", f"b{h}", "B", "2019-06-10" + T.format(h=h)) for h in (1, 8, 9)]
        # 2026: 3 filmy kanału C, 2 dni z rzędu, 12:00 UTC = 13:00 Warszawa (CET)
        rs += [w("c1", "c1", "C", "2026-01-05" + T.format(h=12)), w("c2", "c2", "C", "2026-01-06" + T.format(h=12)),
               w("a1", "a1", "A", "2026-01-06" + T.format(h=12))]
        self.d = extract.aggregate(rs, year=2026)
        self.a = self.d["all_time"]

    def test_counts(self):
        t = self.a["totals"]
        self.assertEqual((t["videos"], t["channels"], t["active_days"]), (10, 3, 7))
        self.assertEqual((self.a["first_year"], self.a["years"]), (2018, 9))
        self.assertEqual(self.d["totals"]["videos"], 3)
        self.assertEqual(self.d["totals"]["active_days"], 2)

    def test_top_channels_and_suspect(self):
        self.assertEqual([(c["name"], c["count"], c["since"]) for c in self.a["top_channels"]],
                         [("A", 5, 2018), ("B", 3, 2019), ("C", 2, 2026)])
        tc = self.a["top_channel"]
        self.assertEqual((tc["name"], tc["peak_year"], tc["peak_year_count"], tc["rank2_gap"]), ("A", 2018, 4, 2))
        self.assertEqual(tc["first_seen"], "1 marca 2018")
        self.assertNotIn("peak_year", self.d["top_channel"])
        self.assertEqual([(c["name"], c["count"]) for c in self.d["top_channels"]], [("C", 2), ("A", 1)])

    def test_streak_busiest_night(self):
        self.assertEqual(self.a["longest_streak"], {"days": 4, "from": "2018-03-01", "to": "2018-03-04"})
        self.assertEqual((self.a["busiest_day"]["date"], self.a["busiest_day"]["count"]), ("2019-06-10", 3))
        self.assertEqual(self.a["night"]["count"], 1)
        self.assertEqual(self.d["longest_streak"]["days"], 2)
        self.assertEqual(self.d["night"]["count"], 0)

    def test_rewatched_alltime_vs_year(self):
        self.assertEqual([(r["title"], r["count"]) for r in self.a["rewatched"]], [("a1", 4)])
        self.assertEqual(self.d["rewatched"], [])           # w 2026 „a1” tylko raz

    def test_hours_and_weekdays_in_warsaw_time(self):
        h = self.a["hours"]
        self.assertEqual((h[21], h[3], h[13], h[10], h[11]), (4, 1, 3, 1, 1))  # czerwiec = CEST (+2)
        self.assertEqual(sum(h), 10)
        self.assertEqual(self.a["peak_hour"], 21)
        self.assertEqual(sum(x["count"] for x in self.a["weekdays"]), 10)
        self.assertEqual(sum(self.d["hours"]), 3)

    def test_first_and_last_video(self):
        self.assertEqual(self.a["first_video"]["date"], "1 marca 2018")
        self.assertEqual(self.d["first_video"]["date"], "5 stycznia 2026")
        self.assertEqual(self.a["last_video"]["title"], self.d["last_video"]["title"])

    def test_same_shapes_in_both_windows(self):
        keys = {"totals", "hours", "weekdays", "weekday_top", "peak_hour", "busiest_day", "longest_streak",
                "night", "top_channels", "top_channel", "rewatched", "rituals", "first_video", "last_video"}
        self.assertLessEqual(keys, set(self.a))
        self.assertLessEqual(keys, set(self.d))
        self.assertEqual(set(self.a["top_channels"][0]), set(self.d["top_channels"][0]))


def ritual_recs(n_ritual, years, extra_other=0, hour_utc=4):
    """Kanał „Trener”: jeden film n_ritual razy (rozłożone na lata), plus extra_other innych filmów."""
    rs = []
    for i in range(n_ritual):
        y = years[i % len(years)]
        rs.append(w("7 Minute Workout", "workout", "Trener", f"{y}-{1 + i % 2:02d}-{1 + i % 28:02d}T{hour_utc:02d}:10:00Z"))
    for i in range(extra_other):
        rs.append(w(f"Inny {i}", f"other{i}", "Trener", f"{years[-1]}-03-{1 + i % 28:02d}T18:00:00Z"))
    return rs


class Ritual(unittest.TestCase):
    def test_detected_with_title_plays_peak_hour(self):
        rs = ritual_recs(60, [2018, 2019, 2026], extra_other=5)
        rs += [w(f"x{i}", f"x{i}", "Zwykły", f"2026-02-{1 + i:02d}T20:00:00Z") for i in range(20)]
        d = extract.aggregate(rs, year=2026)
        a = d["all_time"]
        tr = next(c for c in a["top_channels"] if c["name"] == "Trener")
        self.assertEqual(tr["count"], 65)                       # nie wykluczony z rankingu
        self.assertEqual(tr["distinct_videos"], 6)
        self.assertEqual(tr["ritual"]["title"], "7 Minute Workout")
        self.assertEqual(tr["ritual"]["plays"], 60)
        self.assertEqual(tr["ritual"]["peak_hour"], 5)          # 04:10 UTC zimą = 05:10 Warszawa
        self.assertIsNone(next(c for c in a["top_channels"] if c["name"] == "Zwykły")["ritual"])
        r = a["rituals"][0]
        self.assertEqual((r["channel"], r["plays"], r["channel_count"]), ("Trener", 60, 65))
        self.assertEqual({s["key"]: s["count"] for s in r["series"] if s["count"]}, {"2018": 20, "2019": 20, "2026": 20})
        self.assertEqual(len(r["series"]), 9)                   # 2018…2026
        self.assertEqual(r["url"], CH_URL)
        # 2026: tylko 20 odtworzeń → poniżej progu 50, brak rytuału w części II
        self.assertEqual(d["rituals"], [])
        self.assertIsNone(next(c for c in d["top_channels"] if c["name"] == "Trener")["ritual"])

    def test_year_window_ritual_with_month_series(self):
        d = extract.aggregate(ritual_recs(55, [2026]), year=2026)
        self.assertEqual(d["top_channels"][0]["ritual"]["plays"], 55)
        r = d["rituals"][0]
        self.assertEqual([s["label"] for s in r["series"]], ["sty", "lut"])
        self.assertEqual(sum(s["count"] for s in r["series"]), 55)

    def test_thresholds(self):
        # 49 odtworzeń — za mało
        d = extract.aggregate(ritual_recs(49, [2026]), year=2026)
        self.assertIsNone(d["top_channels"][0]["ritual"])
        # 50 odtworzeń przy 80% — dokładnie na progu
        d = extract.aggregate(ritual_recs(52, [2026], extra_other=13), year=2026)  # 52/65 = 0.8
        self.assertEqual(d["top_channels"][0]["ritual"]["plays"], 52)
        # 52 odtworzenia, ale tylko 79% kanału
        d = extract.aggregate(ritual_recs(52, [2026], extra_other=14), year=2026)  # 52/66
        self.assertIsNone(d["top_channels"][0]["ritual"])
        self.assertEqual(d["top_channels"][0]["distinct_videos"], 15)


def stats(**kw):
    base = dict(shorts_detectable=True, shorts_share=0.1, night_share=0.1, streak=10, active_ratio=0.5,
                music_share=0.05, top1_share=0.05, top10_share=0.5, channels=30, peak_hour=21)
    base.update(kw)
    return base


class Archetype(unittest.TestCase):
    def test_priority_order(self):
        A = extract.derive_archetype
        self.assertEqual(A(stats(shorts_share=0.5, night_share=0.3))["key"], "shorts")
        self.assertEqual(A(stats(shorts_share=0.5, shorts_detectable=False, night_share=0.3))["key"], "night")
        self.assertEqual(A(stats(streak=45))["key"], "marathon")
        self.assertEqual(A(stats(active_ratio=0.9))["key"], "marathon")
        self.assertEqual(A(stats(music_share=0.3))["key"], "music")
        self.assertEqual(A(stats(top1_share=0.15))["key"], "loyal")
        self.assertEqual(A(stats(channels=50, top10_share=0.34))["key"], "archivist")
        self.assertEqual(A(stats())["key"], "default")

    def test_thresholds_are_strict_boundaries(self):
        A = extract.derive_archetype
        self.assertEqual(A(stats(night_share=0.199))["key"], "default")
        self.assertEqual(A(stats(streak=44, active_ratio=0.899))["key"], "default")
        self.assertEqual(A(stats(channels=49, top10_share=0.1))["key"], "default")

    def test_badges_and_epithet(self):
        a = extract.derive_archetype(stats(night_share=0.25, top1_share=0.2, peak_hour=1))
        self.assertEqual(a["name"], "Nocny kinoman")
        self.assertEqual(a["full_name"], "Nocny kinoman z nocnej zmiany")
        self.assertEqual(a["badges"], ["Wierny informator"])
        self.assertIn("20%", a["rule"])

    def test_deterministic_on_fixture(self):
        recs = make_fixture.build_records("pl", n=800)
        a1 = extract.aggregate(recs, year=2026)["archetype"]
        a2 = extract.aggregate(list(reversed(recs)), year=2026)["archetype"]
        self.assertEqual(a1, a2)


class Quiz(unittest.TestCase):
    def test_three_unique_options_with_answer(self):
        top = [{"name": f"K{i}", "count": 100 - i} for i in range(10)]
        q = extract.build_quiz(top)
        self.assertEqual(len(q["options"]), 3)
        self.assertEqual(len(set(q["options"])), 3)
        self.assertIn("K0", q["options"])
        self.assertEqual(q["answer"], "K0")

    def test_small_lists(self):
        self.assertIsNone(extract.build_quiz([{"name": "A", "count": 2}, {"name": "B", "count": 1}]))
        q = extract.build_quiz([{"name": n, "count": c} for n, c in (("A", 5), ("B", 3), ("C", 1))])
        self.assertEqual(sorted(q["options"]), ["A", "B", "C"])


if __name__ == "__main__":
    unittest.main()
