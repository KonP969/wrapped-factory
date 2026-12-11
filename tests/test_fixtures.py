"""Realizm i prywatność fixture'ów (nowe w wrapped-factory)."""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wf_paths import hermes_extract, hermes_fixture, yt_extract, yt_fixture  # noqa: E402

extract = yt_extract()
make_fixture = yt_fixture()
h_extract = hermes_extract()
h_fixture = hermes_fixture()


class YouTubeFixtureRealism(unittest.TestCase):
    """Ten sam fixture co w showcase: --history --ritual --locale pl --seed 7, rok 2026."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        z = make_fixture.write(Path(cls.tmp.name) / "t.zip", "pl", n=3000, seed=7, history=True, ritual=True)
        out = Path(cls.tmp.name) / "data.json"
        assert extract.main(["--input", str(z), "--out", str(out), "--year", "2026"]) == 0
        cls.d = json.loads(out.read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_year_over_year_is_modest(self):
        y = self.d["yoy"]
        self.assertGreaterEqual(y["change_same_period"], 0.05)
        self.assertLessEqual(y["change_same_period"], 0.20)
        self.assertLess(abs(y["change_full"]), 0.20)

    def test_decade_grows_without_jumps(self):
        ys = [(r["year"], r["count"]) for r in self.d["per_year"]]
        self.assertEqual(ys[0][0], 2016)
        self.assertEqual(ys[-1][0], 2026)
        for (y0, c0), (y1, c1) in zip(ys[1:], ys[2:]):   # 2016 to niepełny rok (od maja)
            self.assertLess(c1 / c0, 1.6, (y0, y1))
            self.assertGreater(c1 / c0, 0.8, (y0, y1))

    def test_channel_of_month_varies(self):
        com = [m["name"] for m in self.d["channel_of_month"] if not m["partial"]]
        self.assertGreaterEqual(len(set(com)), 5)
        top = self.d["top_channel"]["name"]
        self.assertLessEqual(com.count(top), 5)

    def test_ritual_in_both_windows(self):
        self.assertTrue(self.d["rituals"])
        self.assertTrue(self.d["all_time"]["rituals"])
        self.assertEqual(self.d["rituals"][0]["channel"], self.d["all_time"]["rituals"][0]["channel"])
        series = [s["count"] for s in self.d["all_time"]["rituals"][0]["series"] if s["count"]]
        self.assertGreater(len(set(series)), 3)   # nie identyczne słupki rok po roku

    def test_streaks_are_not_whole_years(self):
        self.assertLess(self.d["all_time"]["longest_streak"]["days"], 120)

    def test_synthetic_without_links(self):
        self.assertTrue(self.d["synthetic"])
        self.assertNotIn("youtube.com", json.dumps(self.d))


class HermesFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        cls.db = h_fixture.build(d / "state.db", skills_out=d / "skills", plugins_out=d / "plugins",
                                 library_out=d / "library.txt")
        cls.data = h_extract.extract(str(cls.db), d / "skills", plugins_dir=d / "plugins",
                                     library_list=d / "library.txt")
        cls.raw = json.dumps(cls.data, ensure_ascii=False)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_only_fields_the_extractor_reads(self):
        con = sqlite3.connect(self.db)
        cols = {t: [r[1] for r in con.execute(f"PRAGMA table_info({t})")] for t in ("sessions", "messages")}
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        con.close()
        self.assertEqual(tables, {"sessions", "messages", h_fixture.MARKER_TABLE})
        self.assertEqual(set(cols["sessions"]) - {"id"}, set(h_extract.SESSION_COLUMNS))
        self.assertEqual(set(cols["messages"]), {"id", "session_id", "role", "tool_name", "timestamp"})

    def test_season_of_four_months_and_synthetic(self):
        d = self.data
        self.assertTrue(d["synthetic"])
        self.assertEqual(d["edition"], "Sezon 1 · sierpień–listopad 2026")
        self.assertEqual([m["key"] for m in d["per_month"]], ["2026-08", "2026-09", "2026-10", "2026-11"])
        counts = [m["count"] for m in d["per_month"]]
        self.assertEqual(counts, sorted(counts))
        self.assertEqual(d["skills_count"], 108)     # 93 aktywne + 15 w .archive/

    def test_skill_provenance_buckets(self):
        o = self.data["skills_origin"]
        self.assertEqual(o["counts"], {"library": 32, "installed": 6, "installed_plugins": 3,
                                       "agent": 30, "bundled": 25})
        self.assertEqual(o["agent_archived"], 15)
        src = [i["source"] for i in o["installed"]]
        self.assertEqual((src.count("hub"), src.count("external"), src.count("plugin")), (3, 3, 3))
        dates = [i["installed_at"] for i in o["installed"] if i["installed_at"]]
        self.assertEqual(dates, sorted(dates))
        self.assertNotIn("directsdk", self.raw)
        for b in ("library", "installed", "agent"):
            self.assertLessEqual(len(o["top_used"][b]), 3)
        leaked = [n for n in h_fixture.LIBRARY + h_fixture.AGENT + h_fixture.BUNDLED if f'"{n}"' in self.raw]
        self.assertLessEqual(len(leaked), 6)          # tylko top-3 biblioteki i top-3 agenta

    def test_titles_are_fictional_and_filtered(self):
        titles = [t["title"] for t in self.data["case_titles"]]
        self.assertGreaterEqual(len(titles), 6)
        for t in titles:
            self.assertIn(t, h_fixture.TITLES + [h_fixture.LONGEST_TITLE])
        for bad in h_fixture.UNSAFE_TITLES + h_fixture.GENERIC_TITLES:
            self.assertNotIn(bad, self.raw)
        self.assertEqual(self.data["longest_human"]["title"], h_fixture.LONGEST_TITLE)

    def test_refuses_to_overwrite(self):
        with self.assertRaises(SystemExit):
            h_fixture.build(self.db)


if __name__ == "__main__":
    unittest.main()
