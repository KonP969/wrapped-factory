"""Wykluczenia przed agregacją: YouTube --exclude-channels / --exclude-titles, Hermes --exclude-titles.

Wszystko na danych syntetycznych (fixture'y). Sprawdzamy, że wykluczony kanał/tytuł nie pojawia się
NIGDZIE w wyniku (rankingi, kanał miesiąca, nowe kanały, wierność, rytuały, pierwszy/ostatni film,
quiz…) i że sumy spadają dokładnie o liczbę usuniętych rekordów.
"""
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wf_paths import HERMES, YT, yt_extract, yt_fixture  # noqa: E402

extract = yt_extract()
make_fixture = yt_fixture()

W = "https://www.youtube.com/watch?v="


def rec(title, vid, ch, time):
    return {"header": "YouTube", "title": "Watched " + title, "titleUrl": W + vid.ljust(11, "x"),
            "subtitles": [{"name": ch, "url": "https://www.youtube.com/channel/UC" + ch[:1].upper() * 22}],
            "time": time}


def strings(obj):
    """Wszystkie napisy (klucze i wartości) z drzewa JSON."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from strings(v)
    elif isinstance(obj, str):
        yield obj


class LoadList(unittest.TestCase):
    def test_comments_blank_and_strip(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.txt"
            p.write_text("# komentarz\n\n  Kanał A  \n#Kanał B\nKanał C\n", encoding="utf-8")
            self.assertEqual(extract.load_list(p), ["Kanał A", "Kanał C"])


class DropExcludedUnit(unittest.TestCase):
    def setUp(self):
        T = "T12:00:00Z"
        self.rs = [rec("A1", "a1", "Alfa", "2026-01-01" + T), rec("A2", "a2", "Alfa", "2026-01-02" + T),
                   rec("B1 Sekret", "b1", "Beta", "2026-01-03" + T),
                   rec("G1", "g1", "Gamma - Topic", "2026-01-04" + T),
                   {"header": "YouTube", "title": "Wyszukano coś", "time": "2026-01-05" + T}]

    def test_exact_channel_match_after_strip(self):
        kept, n = extract.drop_excluded(self.rs, ["  Alfa "])
        self.assertEqual(n, 2)
        self.assertEqual(len(kept), 3)
        kept, n = extract.drop_excluded(self.rs, ["alfa", "Alf"])   # tylko dokładne dopasowanie
        self.assertEqual(n, 0)

    def test_topic_suffix_matches_published_name(self):
        _, n = extract.drop_excluded(self.rs, ["Gamma"])
        self.assertEqual(n, 1)

    def test_title_substring_case_insensitive(self):
        kept, n = extract.drop_excluded(self.rs, (), ["sEKRET"])
        self.assertEqual(n, 1)
        self.assertNotIn("B1 Sekret", json.dumps(kept))

    def test_noop_without_lists(self):
        kept, n = extract.drop_excluded(self.rs)
        self.assertEqual((len(kept), n), (5, 0))


class ExcludeChannelEndToEnd(unittest.TestCase):
    """Pełny syntetyczny eksport (historia + rytuał): wykluczamy kanał nr 1 roku i kanał-rytuał."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="wf-excl-"))
        z = make_fixture.write(cls.tmp / "t.zip", "pl", n=3000, seed=7, history=True, ritual=True)
        cls.recs, cls.srch, _ = extract.load_input(z)
        cls.base = extract.aggregate(cls.recs, cls.srch, year=2026, synthetic=True)
        cls.top = cls.base["top_channel"]["name"]
        cls.ritual = cls.base["all_time"]["rituals"][0]["channel"]
        assert cls.top != cls.ritual
        cls.excluded = [cls.top, cls.ritual]
        cls.kept, cls.n_dropped = extract.drop_excluded(cls.recs, cls.excluded)
        cls.d = extract.aggregate(cls.kept, cls.srch, year=2026, synthetic=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_channel_appears_nowhere(self):
        blob = "\n".join(strings(self.d))
        for name in self.excluded:
            self.assertNotIn(name, blob)
        for key in ("top_channels", "new_channels", "channel_of_month", "loyalty", "quiz", "rituals",
                    "rewatched", "first_video", "last_video", "top_channel"):
            for name in self.excluded:
                self.assertNotIn(name, json.dumps(self.d[key], ensure_ascii=False), key)
                self.assertNotIn(name, json.dumps(self.d["all_time"].get(key), ensure_ascii=False), key)

    def test_totals_drop_by_removed_records(self):
        def counted(recs):
            out = {"all": 0, "year": 0}
            for r in recs:
                e = extract.classify(r)
                if e and e["kind"] == "watch" and not e["ad"] and not e["music"]:
                    out["all"] += e["time"].year <= 2026
                    out["year"] += e["time"].astimezone(extract.ZoneInfo("Europe/Warsaw")).year == 2026
            return out
        gone = [r for r in self.recs if r not in self.kept]
        self.assertEqual(len(gone), self.n_dropped)
        self.assertGreater(self.n_dropped, 100)
        g = counted(gone)
        self.assertEqual(self.d["all_time"]["totals"]["videos"], self.base["all_time"]["totals"]["videos"] - g["all"])
        self.assertEqual(self.d["totals"]["videos"], self.base["totals"]["videos"] - g["year"])
        self.assertEqual(self.d["totals"]["channels"], self.base["totals"]["channels"] - 2)
        self.assertEqual(sum(y["count"] for y in self.d["per_year"]), self.d["all_time"]["totals"]["videos"])
        self.assertEqual(sum(m["count"] for m in self.d["per_month"]), self.d["totals"]["videos"])
        self.assertEqual(sum(self.d["hours"]), self.d["totals"]["videos"])

    def test_rankings_recomputed(self):
        self.assertNotEqual(self.d["top_channel"]["name"], self.top)
        self.assertEqual(self.d["quiz"]["answer"], self.d["top_channel"]["name"])
        self.assertEqual(self.d["all_time"]["rituals"], [])

    def test_cli_flags(self):
        chans = self.tmp / "kanaly.txt"
        chans.write_text("# prywatne\n" + "\n".join(f"  {n}  " for n in self.excluded) + "\n", encoding="utf-8")
        out = self.tmp / "data.json"
        r = subprocess.run([sys.executable, "-I", str(YT / "extract.py"), "--input", str(self.tmp / "t.zip"),
                            "--out", str(out), "--year", "2026", "--exclude-channels", str(chans)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"usunięto {self.n_dropped} rekordów", r.stderr)
        text = out.read_text(encoding="utf-8")
        for name in self.excluded:
            self.assertNotIn(name, text)
        self.assertEqual(json.loads(text)["totals"]["videos"], self.d["totals"]["videos"])

    def test_cli_missing_list_fails(self):
        r = subprocess.run([sys.executable, "-I", str(YT / "extract.py"), "--input", str(self.tmp / "t.zip"),
                            "--out", str(self.tmp / "x.json"), "--exclude-channels", str(self.tmp / "brak.txt")],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertFalse((self.tmp / "x.json").exists())


class ExcludeTitlesEndToEnd(unittest.TestCase):
    def test_title_records_vanish_and_totals_drop(self):
        T = "T12:00:00Z"
        rs = [rec(f"Zwykły {i}", f"z{i}", "Alfa", f"2026-02-{i + 1:02d}" + T) for i in range(6)]
        rs += [rec("Mój TAJNY film", "t1", "Beta", "2026-02-10" + T),
               rec("mój tajny film", "t1", "Beta", "2026-02-11" + T),
               rec("Pierwszy tajny", "t0", "Beta", "2025-01-01" + T)]
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "t.txt"
            f.write_text("# frazy\ntajny\n", encoding="utf-8")
            kept, n = extract.drop_excluded(rs, (), extract.load_list(f))
        self.assertEqual(n, 3)
        out = extract.aggregate(kept, year=2026)
        blob = "\n".join(strings(out)).lower()
        self.assertNotIn("tajny", blob)
        self.assertNotIn("Beta", "\n".join(strings(out)))     # kanał miał tylko te filmy
        self.assertEqual(out["totals"]["videos"], 6)
        self.assertEqual(out["all_time"]["totals"]["videos"], 6)
        self.assertEqual(out["rewatched"], [])


class HermesExcludeTitles(unittest.TestCase):
    def test_extra_title_list_hides_titles(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            db = d / "state.db"
            con = sqlite3.connect(db)
            con.executescript("""
            CREATE TABLE sessions (id TEXT PRIMARY KEY, source TEXT, user_id TEXT, chat_id TEXT, origin_json TEXT,
              system_prompt TEXT, model TEXT, parent_session_id TEXT, started_at REAL, ended_at REAL,
              message_count INTEGER, tool_call_count INTEGER, input_tokens INTEGER, output_tokens INTEGER,
              cache_read_tokens INTEGER, title TEXT);
            CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT, role TEXT, content TEXT,
              tool_calls TEXT, tool_name TEXT, timestamp REAL, reasoning TEXT);""")
            rows = [("s1", 90, "Projekt Zielona Brama"), ("s2", 40, "Porządki w zdjęciach"),
                    ("s3", 20, "Notatki z zielonej bramy")]
            for i, (sid, mc, title) in enumerate(rows):
                t = 1788000000 + i * 3600
                con.execute("INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (sid, "discord", None, None, None, None, "claude-opus-5-5", None, t, t + 600,
                             mc, 1, 10, 1, 0, title))
            con.commit()
            con.close()
            ex = d / "tytuly.txt"
            ex.write_text("# prywatne\nzielona brama\nZIELONEJ\n", encoding="utf-8")
            out = d / "h.json"
            r = subprocess.run([sys.executable, "-I", str(HERMES / "extract.py"), "--db", str(db), "--out", str(out),
                                "--exclude-titles", str(ex)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            data = json.loads(out.read_text(encoding="utf-8"))
            raw = out.read_text(encoding="utf-8").lower()
            self.assertNotIn("brama", raw)
            self.assertNotIn("bramy", raw)
            self.assertEqual([t["title"] for t in data["case_titles"]], ["Porządki w zdjęciach"])
            self.assertTrue(data["longest_human"]["redacted"])
            self.assertEqual(data["totals"]["sessions"], 3)     # tytuł znika, statystyki zostają
            r = subprocess.run([sys.executable, "-I", str(HERMES / "extract.py"), "--db", str(db), "--out",
                                str(d / "x.json"), "--exclude-titles", str(d / "brak.txt")],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
