"""adapters/any_file: „Dowolne akta” — dowolny CSV/TSV/JSON/JSONL + mapowanie → data.json.

Formaty, BOM, daty z godziną i bez, strefy czasowe, filtry, brakujące pola opcjonalne (sekcje znikają),
prywatność (tekst pozycji nigdy w wyniku przy publish_items=false, grupy ukryte przy publish_groups=false),
lista wykluczeń, błędy mapowania, limity rozmiaru i wierszy, fixture'y przykładowe, strażnik publikacji
i tryb --any-file w build_showcase.
"""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wf_paths import ROOT, SCRIPTS, any_extract, any_fixture, load  # noqa: E402

ax = any_extract()
guard = load("wf_publish_guard", SCRIPTS / "publish_guard.py")

SECRET = "Tajny projekt Wydra"


def rows_daily(n=60, start=datetime(2026, 1, 1, 7, 15)):
    """n dni po kolei; grupy A/B/C, pozycja 'Pętla' prawie zawsze w grupie Bieg (rytuał)."""
    out = []
    for i in range(n):
        t = start + timedelta(days=i)
        g = "Bieg" if i % 3 else ("Rower" if i % 2 else "Joga")
        item = "Pętla poranna" if g == "Bieg" and i % 7 else f"Trasa {i}"
        out.append({"kiedy": t.strftime("%Y-%m-%d %H:%M"), "co": item, "typ": g, "min": str(30 + i % 20)})
    return out


BASE_MAP = {"title": "Akta: treningi", "subject": {"one": "trening", "few": "treningi", "many": "treningów"},
            "fields": {"when": "kiedy", "item": "co", "group": "typ", "amount": "min"}, "amount_unit": "min",
            "privacy": {"publish_items": True, "publish_groups": True}}


class Tmp(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.tmp = Path(self._t.name)

    def tearDown(self):
        self._t.cleanup()

    def write(self, name, text, encoding="utf-8"):
        p = self.tmp / name
        p.write_text(text, encoding=encoding)
        return p

    def csv(self, rows, name="a.csv", delim=",", bom=False):
        keys = list(rows[0])
        lines = [delim.join(keys)] + [delim.join(str(r[k]) for k in keys) for r in rows]
        return self.write(name, ("\ufeff" if bom else "") + "\n".join(lines) + "\n")

    def mapping(self, m=None, **over):
        m = json.loads(json.dumps(m or BASE_MAP))
        m.update(over)
        return self.write("mapping.json", json.dumps(m, ensure_ascii=False))

    def run_main(self, inp, mapping, *extra):
        out = self.tmp / "out.json"
        code = ax.main(["--input", str(inp), "--mapping", str(mapping), "--out", str(out), *map(str, extra)])
        return code, (json.loads(out.read_text(encoding="utf-8")) if code == 0 and out.exists() else None)

    def ok(self, inp, mapping, *extra):
        code, d = self.run_main(inp, mapping, *extra)
        self.assertEqual(code, 0)
        self.assertEqual(guard.check_json(d), [])
        return d


class Formats(Tmp):
    def test_csv_comma(self):
        d = self.ok(self.csv(rows_daily()), self.mapping())
        self.assertEqual(d["kind"], "any_file")
        self.assertEqual(d["totals"]["records"], 60)
        self.assertEqual(d["source"]["format"], "csv")

    def test_csv_semicolon_and_bom(self):
        d = self.ok(self.csv(rows_daily(), delim=";", bom=True), self.mapping())
        self.assertEqual(d["totals"]["records"], 60)
        self.assertEqual(d["source"]["delimiter"], ";")

    def test_tsv(self):
        d = self.ok(self.csv(rows_daily(), name="a.tsv", delim="\t"), self.mapping())
        self.assertEqual((d["source"]["format"], d["totals"]["records"]), ("tsv", 60))

    def test_json_array(self):
        p = self.write("a.json", json.dumps(rows_daily()))
        d = self.ok(p, self.mapping())
        self.assertEqual((d["source"]["format"], d["totals"]["records"]), ("json", 60))

    def test_json_nested_records_path_and_dotted_fields(self):
        recs = [{"props": {"t": r["kiedy"], "name": r["co"], "proj": [r["typ"]]}} for r in rows_daily()]
        p = self.write("a.json", json.dumps({"data": {"results": recs}}))
        m = self.mapping(records_path="data.results",
                         fields={"when": "props.t", "item": "props.name", "group": "props.proj"})
        d = self.ok(p, m)
        self.assertEqual(d["totals"]["records"], 60)
        self.assertEqual(d["top_groups"][0]["name"], "Bieg")       # relacja-lista → pierwsza nazwa

    def test_json_object_without_records_path_lists_candidates(self):
        p = self.write("a.json", json.dumps({"results": rows_daily(5), "meta": {}}))
        code, _ = self.run_main(p, self.mapping())
        self.assertEqual(code, 2)
        with self.assertRaisesRegex(ax.InputError, "records_path.*results"):
            ax.load_rows(p, ax.load_mapping(self.mapping()))

    def test_jsonl(self):
        p = self.write("a.jsonl", "\n".join(json.dumps(r) for r in rows_daily()) + "\n\n")
        d = self.ok(p, self.mapping())
        self.assertEqual((d["source"]["format"], d["totals"]["records"]), ("jsonl", 60))

    def test_content_sniffing_without_extension(self):
        p = self.write("eksport.txt", json.dumps(rows_daily(10)))
        self.assertEqual(self.ok(p, self.mapping())["source"]["format"], "json")

    def test_cp1250_fallback(self):
        rows = rows_daily(10)
        p = self.tmp / "a.csv"
        keys = list(rows[0])
        p.write_bytes(("\n".join([",".join(keys)] + [",".join(r[k] for k in keys) for r in rows])).encode("cp1250"))
        d = self.ok(p, self.mapping())
        self.assertEqual(d["source"]["encoding"], "cp1250")
        self.assertIn("Pętla poranna", json.dumps(d, ensure_ascii=False))

    def test_unix_seconds_and_ms(self):
        rows = [{"kiedy": str(1767250800 + i * 86400 * (1000 if False else 1)), "co": "x", "typ": "A", "min": "1"}
                for i in range(5)]
        rows += [{"kiedy": str((1767250800 + (i + 5) * 86400) * 1000), "co": "x", "typ": "A", "min": "1"}
                 for i in range(5)]
        d = self.ok(self.csv(rows), self.mapping())
        self.assertEqual(d["totals"]["records"], 10)
        self.assertEqual(d["totals"]["active_days"], 10)
        self.assertIn("clock", d["available"])


class Time(Tmp):
    def test_date_only_has_no_clock(self):
        rows = [dict(r, kiedy=r["kiedy"][:10]) for r in rows_daily()]
        d = self.ok(self.csv(rows), self.mapping())
        self.assertNotIn("clock", d["available"])
        for k in ("hours", "peak_hour", "night"):
            self.assertNotIn(k, d)
            self.assertNotIn(k, d["all_time"])
        self.assertIn("weekdays", d["available"])
        self.assertNotIn("time", d["first_record"])

    def test_all_midnight_counts_as_date_only(self):
        rows = [dict(r, kiedy=r["kiedy"][:10] + "T00:00:00") for r in rows_daily()]
        d = self.ok(self.csv(rows), self.mapping())
        self.assertNotIn("clock", d["available"])

    def test_datetime_has_clock(self):
        d = self.ok(self.csv(rows_daily()), self.mapping(tz_of_input="Europe/Warsaw"))
        self.assertIn("clock", d["available"])
        self.assertEqual(d["peak_hour"], 7)
        self.assertEqual(len(d["hours"]), 24)

    def test_tz_conversion(self):
        rows = [{"kiedy": "2026-03-01T23:30:00Z", "co": "x", "typ": "A", "min": "5"}]
        d = self.ok(self.csv(rows), self.mapping(), "--tz", "Europe/Warsaw")
        self.assertEqual(d["peak_hour"], 0)
        self.assertEqual(d["first_record"]["date"], "2026-03-02")
        # naiwne czasy: tz_of_input
        rows = [{"kiedy": "2026-03-01 23:30", "co": "x", "typ": "A", "min": "5"}]
        d = self.ok(self.csv(rows), self.mapping(tz_of_input="UTC"), "--tz", "Europe/Warsaw")
        self.assertEqual((d["peak_hour"], d["first_record"]["date"]), (0, "2026-03-02"))
        # naiwne bez tz_of_input: czas lokalny (--tz), bez przesunięcia
        d = self.ok(self.csv(rows), self.mapping(), "--tz", "Europe/Warsaw")
        self.assertEqual((d["peak_hour"], d["first_record"]["date"]), (23, "2026-03-01"))

    def test_when_format_and_two_columns(self):
        rows = [{"d": f"{i + 1:02d}.03.2026", "h": "06:40", "co": "x", "typ": "A", "min": "5"} for i in range(9)]
        m = self.mapping(fields={"when": ["d", "h"], "group": "typ"}, when_format="%d.%m.%Y %H:%M")
        d = self.ok(self.csv(rows), m)
        self.assertEqual((d["totals"]["records"], d["peak_hour"]), (9, 6))

    def test_bad_dates_are_counted_not_fatal(self):
        rows = rows_daily(10) + [{"kiedy": "wczoraj", "co": "x", "typ": "A", "min": "1"}]
        d = self.ok(self.csv(rows), self.mapping())
        self.assertEqual((d["totals"]["records"], d["source"]["skipped_bad_when"]), (10, 1))

    def test_year_window_and_all_time(self):
        rows = rows_daily(400, start=datetime(2025, 3, 1, 8, 0))
        d = self.ok(self.csv(rows), self.mapping(), "--year", "2025")
        self.assertEqual(d["range"]["mode"], "year")
        self.assertTrue(d["edition"].startswith("Edycja 2025"))
        self.assertEqual(sum(m["count"] for m in d["per_month"]), d["totals"]["records"])
        # całe akta = archiwum do końca okna edycji (jak w YouTube)
        self.assertEqual(d["all_time"]["totals"]["records"], 306)
        self.assertEqual([y["year"] for y in d["all_time"]["per_year"]], [2025])
        d2 = self.ok(self.csv(rows), self.mapping())           # domyślnie: rok ostatniego rekordu
        self.assertTrue(d2["edition"].startswith("Edycja 2026"))
        self.assertEqual(d2["all_time"]["totals"]["records"], 400)
        self.assertEqual([y["year"] for y in d2["all_time"]["per_year"]], [2025, 2026])
        self.assertIn("yoy", d2["available"])


class MappingRules(Tmp):
    def test_filters(self):
        rows = [dict(r, status="Done" if i % 4 else "Todo") for i, r in enumerate(rows_daily())]
        d = self.ok(self.csv(rows), self.mapping(filters=[{"field": "status", "in": ["Done"]}]))
        self.assertEqual((d["totals"]["records"], d["source"]["filtered_out"]), (45, 15))
        d = self.ok(self.csv(rows), self.mapping(filters=[{"field": "status", "not_in": ["Done"]}]))
        self.assertEqual(d["totals"]["records"], 15)

    def test_only_when_field(self):
        d = self.ok(self.csv(rows_daily()), self.mapping(fields={"when": "kiedy"}))
        av = set(d["available"])
        self.assertTrue({"per_month", "weekdays", "streak", "archetype"} <= av)
        self.assertNotIn("busiest_day", av)                     # raz dziennie: „najwyżej 1 dziennie” nic nie mówi
        for k in ("top_groups", "top_group", "group_of_month", "new_groups", "quiz", "repeats", "rituals", "amount"):
            self.assertNotIn(k, av)
            self.assertNotIn(k, d)
            self.assertNotIn(k, d["all_time"])
        self.assertNotIn("groups", d["totals"])
        self.assertNotIn("amount", d["totals"])

    def test_amount_sums(self):
        rows = rows_daily(10)
        d = self.ok(self.csv(rows), self.mapping())
        self.assertEqual(d["totals"]["amount"]["sum"], sum(int(r["min"]) for r in rows))
        self.assertEqual(d["totals"]["amount"]["unit"], "min")
        self.assertIn("amount", d["available"])

    def test_amount_decimal_comma(self):
        rows = [{"kiedy": f"2026-01-0{i + 1}", "co": "x", "typ": "A", "min": "1,5"} for i in range(4)]
        d = self.ok(self.csv(rows, delim=";"), self.mapping())
        self.assertEqual(d["totals"]["amount"]["sum"], 6)

    def test_unknown_keys_rejected(self):
        for bad in ({"kolor": "x"}, {"fields": {"when": "kiedy", "kategoria": "typ"}},
                    {"privacy": {"publish_everything": True}}, {"filters": [{"field": "x", "like": "y"}]}):
            m = dict(BASE_MAP, **bad) if "fields" not in bad else dict(BASE_MAP, fields=bad["fields"])
            with self.assertRaises(ax.InputError, msg=bad):
                ax.load_mapping(m)
        code, _ = self.run_main(self.csv(rows_daily(5)), self.mapping(kolor="x"))
        self.assertEqual(code, 2)

    def test_when_required_and_columns_must_exist(self):
        with self.assertRaisesRegex(ax.InputError, "when"):
            ax.load_mapping(dict(BASE_MAP, fields={"item": "co"}))
        code, _ = self.run_main(self.csv(rows_daily(5)), self.mapping(fields={"when": "brak_kolumny"}))
        self.assertEqual(code, 2)
        with self.assertRaisesRegex(ax.InputError, "brak_kolumny"):
            ax.load_rows(self.csv(rows_daily(5)), ax.load_mapping(dict(BASE_MAP, fields={"when": "brak_kolumny"})))

    def test_subject_forms(self):
        self.assertEqual([ax.plural(n, BASE_MAP["subject"]) for n in (1, 3, 5, 12, 22, 25)],
                         ["trening", "treningi", "treningów", "treningów", "treningi", "treningów"])


class Privacy(Tmp):
    def rows(self):
        return [dict(r, co=SECRET if i % 2 else r["co"]) for i, r in enumerate(rows_daily(80))]

    def test_items_hidden_by_default(self):
        m = self.mapping(privacy={})
        d = self.ok(self.csv(self.rows()), m)
        blob = json.dumps(d, ensure_ascii=False)
        self.assertNotIn(SECRET, blob)
        self.assertNotIn("Pętla", blob)
        self.assertNotIn("Trasa", blob)
        self.assertEqual(d["privacy"]["items"], "hidden")
        self.assertIn("repeats", d["available"])                     # struktura zostaje
        self.assertTrue(d["repeats"]["top"][0]["item"].startswith("Pozycja nr"))

    def test_items_published_when_allowed(self):
        d = self.ok(self.csv(self.rows()), self.mapping())
        self.assertIn(SECRET, json.dumps(d, ensure_ascii=False))

    def test_groups_hidden_by_default(self):
        """Bez sekcji privacy: ani pozycje, ani grupy — tylko „Pozycja nr N” / „Sprawa nr N”, bez quizu."""
        m = {k: v for k, v in BASE_MAP.items() if k != "privacy"}
        d = self.ok(self.csv(rows_daily(80)), self.mapping(m))
        blob = json.dumps(d, ensure_ascii=False)
        for g in ("Bieg", "Rower", "Joga", "Pętla", "Trasa"):
            self.assertNotIn(g, blob)
        self.assertEqual(d["privacy"], {"items": "hidden", "groups": "hidden"})
        self.assertEqual([t["name"] for t in d["top_groups"]], ["Sprawa nr 1", "Sprawa nr 2", "Sprawa nr 3"])
        self.assertIn("top_groups", d["available"])                  # ranking zostaje jako struktura
        self.assertNotIn("quiz", d["available"])
        self.assertNotIn("quiz", d)

    def test_shipped_mappings_opt_in_explicitly(self):
        ex = ROOT / "examples" / "any_file"
        t = ax.load_mapping(ex / "treningi.mapping.json")
        z = ax.load_mapping(ex / "zadania.mapping.json")
        s = ax.load_mapping(ROOT / "connectors" / "STANDARD.mapping.json")
        self.assertEqual((t["publish_groups"], t["publish_items"]), (True, True))
        self.assertEqual((z["publish_groups"], z["publish_items"]), (True, False))
        self.assertEqual((s["publish_groups"], s["publish_items"]), (False, False))
        for f in (ex / "treningi.mapping.json", ex / "zadania.mapping.json"):
            raw = json.loads(f.read_text(encoding="utf-8"))
            self.assertIn("publish_groups", raw["privacy"], f.name)   # jawny opt-in, nie domyślna wartość

    def test_groups_hidden(self):
        d = self.ok(self.csv(rows_daily(80)), self.mapping(privacy={"publish_groups": False}))
        blob = json.dumps(d, ensure_ascii=False)
        for g in ("Bieg", "Rower", "Joga"):
            self.assertNotIn(g, blob)
        self.assertEqual(d["privacy"]["groups"], "hidden")
        self.assertTrue(d["top_groups"][0]["name"].startswith("Sprawa nr"))
        self.assertNotIn("quiz", d["available"])

    def test_exclude_values(self):
        ex = self.write("ex.txt", "# komentarz\nrower\nwydra\n")
        d = self.ok(self.csv(self.rows()), self.mapping(), "--exclude-values", ex)
        blob = json.dumps(d, ensure_ascii=False)
        self.assertNotIn("Rower", blob)
        self.assertNotIn(SECRET, blob)
        self.assertGreater(d["source"]["excluded"], 0)
        self.assertEqual(d["totals"]["records"] + d["source"]["excluded"], 80)

    def test_urls_emails_and_long_numbers_scrubbed(self):
        rows = rows_daily(6)
        rows[0]["typ"] = "Klient https://example.com/x jan@example.com 600123456789"
        rows[1]["co"] = "zobacz www.example.org"
        d = self.ok(self.csv(rows), self.mapping())
        blob = json.dumps(d, ensure_ascii=False)
        for bad in ("example", "@", "600123456789"):
            self.assertNotIn(bad, blob)

    def test_no_raw_rows(self):
        d = self.ok(self.csv(rows_daily(30)), self.mapping())
        self.assertNotIn("Trasa 4", json.dumps(d["totals"]))
        self.assertFalse(any(isinstance(v, list) and v and isinstance(v[0], dict) and "kiedy" in v[0]
                             for v in d.values()))
        self.assertNotIn("kiedy", json.dumps(d))                     # nazwy kolumn też nie wychodzą


class Informative(Tmp):
    """`available` zawiera tylko sekcje, których liczba coś mówi (zero / 1 / pusta lista → sekcja znika)."""

    def test_degenerate_values_are_not_available(self):
        # raz dziennie, zawsze rano, bez filtrów; seria trwa, ale doba nigdy nie ma > 1 wpisu i nocy brak
        d = self.ok(self.csv(rows_daily(60)), self.mapping())
        av = set(d["available"])
        self.assertEqual(d["busiest_day"]["count"], 1)
        self.assertEqual(d["night"]["count"], 0)
        self.assertEqual(d["source"]["filtered_out"], 0)
        for k in ("busiest_day", "all_busiest_day", "night", "all_night", "filtered"):
            self.assertNotIn(k, av, k)
        for k in ("streak", "all_streak", "clock", "top_groups", "repeats", "items", "amount"):
            self.assertIn(k, av, k)

    def test_streak_of_one_is_not_available(self):
        rows = [r for i, r in enumerate(rows_daily(60)) if i % 2 == 0]       # co drugi dzień → seria 1
        d = self.ok(self.csv(rows), self.mapping())
        self.assertEqual(d["longest_streak"]["days"], 1)
        self.assertNotIn("streak", d["available"])
        self.assertNotIn("all_streak", d["available"])

    def test_informative_values_stay(self):
        rows = rows_daily(30)
        rows += [{"kiedy": "2026-01-05 02:10", "co": "Nocny bieg", "typ": "Bieg", "min": "20", "status": "ok"},
                 {"kiedy": "2026-01-05 03:30", "co": "Nocny bieg", "typ": "Bieg", "min": "20", "status": "ok"}]
        rows = [dict(r, status=r.get("status", "ok" if i % 5 else "skip")) for i, r in enumerate(rows)]
        d = self.ok(self.csv(rows), self.mapping(filters=[{"field": "status", "in": ["ok"]}]))
        av = set(d["available"])
        self.assertGreaterEqual(d["busiest_day"]["count"], 2)
        self.assertGreater(d["night"]["count"], 0)
        for k in ("busiest_day", "all_busiest_day", "night", "all_night", "filtered", "streak", "all_streak"):
            self.assertIn(k, av, k)

    def test_no_new_groups_is_not_available(self):
        rows = rows_daily(500, start=datetime(2025, 1, 1, 8, 0))             # 2026: te same grupy co w 2025
        d = self.ok(self.csv(rows), self.mapping())
        self.assertEqual(d["new_groups"]["count"], 0)
        self.assertNotIn("new_groups", d["available"])
        rows += [{"kiedy": "2026-05-01 09:00", "co": "Pierwsze wiosło", "typ": "Kajak", "min": "40"}]
        d = self.ok(self.csv(rows), self.mapping())
        self.assertEqual(d["new_groups"]["count"], 1)
        self.assertIn("new_groups", d["available"])

    def test_yoy_without_previous_same_period_is_not_available(self):
        # 2025 tylko w grudniu, okno 2026 kończy się w lutym → w tym samym okresie 2025 nic nie było
        rows = rows_daily(60, start=datetime(2025, 12, 20, 8, 0))
        d = self.ok(self.csv(rows), self.mapping())
        self.assertEqual(d["yoy"]["prev_same_period"], 0)
        self.assertNotIn("yoy", d["available"])
        rows = rows_daily(400, start=datetime(2025, 1, 1, 8, 0))
        self.assertIn("yoy", self.ok(self.csv(rows), self.mapping())["available"])

    def test_no_repeats_is_not_available(self):
        rows = [dict(r, co=f"Trasa {i}") for i, r in enumerate(rows_daily(30))]
        d = self.ok(self.csv(rows), self.mapping())
        self.assertNotIn("repeats", d["available"])
        self.assertIn("items", d["available"])

    def test_informative_helper(self):
        self.assertFalse(ax.informative("busiest_day", {"count": 1}))
        self.assertTrue(ax.informative("busiest_day", {"count": 2}))
        self.assertFalse(ax.informative("night", {"count": 0, "share": 0.0}))
        self.assertFalse(ax.informative("streak", {"days": 1}))
        self.assertFalse(ax.informative("new_groups", {"count": 0}))
        self.assertFalse(ax.informative("yoy", {"prev_total": 3, "prev_same_period": 0}))
        self.assertFalse(ax.informative("repeats", {"repeated_items": 0}))
        self.assertFalse(ax.informative("filtered", 0))
        self.assertTrue(ax.informative("filtered", 89))
        self.assertFalse(ax.informative("amount", {"sum": 0}))
        self.assertFalse(ax.informative("busiest_day", None))


class Caps(Tmp):
    def test_size_cap(self):
        p = self.csv(rows_daily(50))
        with self.assertRaisesRegex(ax.InputError, "MB"):
            ax.load_rows(p, ax.load_mapping(BASE_MAP), max_bytes=100)

    def test_row_cap(self):
        p = self.csv(rows_daily(50))
        with self.assertRaisesRegex(ax.InputError, "wierszy"):
            ax.load_rows(p, ax.load_mapping(BASE_MAP), max_rows=10)
        p = self.write("a.jsonl", "\n".join(json.dumps(r) for r in rows_daily(50)))
        with self.assertRaisesRegex(ax.InputError, "wierszy"):
            ax.load_rows(p, ax.load_mapping(BASE_MAP), max_rows=10)

    def test_missing_input_and_empty(self):
        code, _ = self.run_main(self.tmp / "brak.csv", self.mapping())
        self.assertEqual(code, 2)
        code, _ = self.run_main(self.write("e.csv", "kiedy,co\n"), self.mapping())
        self.assertEqual(code, 2)


class GuardRules(unittest.TestCase):
    def test_guard_rejects_any_url_in_any_file(self):
        d = {"kind": "any_file", "top_groups": [{"name": "x", "url": "https://github.com/a/b"}]}
        self.assertTrue(guard.check_json(d))
        d = {"kind": "any_file", "top_groups": [{"name": "x", "url": "https://www.youtube.com/channel/UC" + "a" * 22}]}
        self.assertTrue(guard.check_json(d))


class Fixtures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._t = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls._t.name)
        cls.ex = any_fixture().write(cls.tmp / "ex")
        cls.d = {}
        for name, inp, mp in (("treningi", "treningi.csv", "treningi.mapping.json"),
                              ("zadania", "zadania.json", "zadania.mapping.json")):
            out = cls.tmp / f"{name}.json"
            assert ax.main(["--input", str(cls.ex / inp), "--mapping", str(cls.ex / mp), "--out", str(out)]) == 0
            cls.d[name] = json.loads(out.read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls._t.cleanup()

    def test_marked_synthetic_and_guarded(self):
        for d in self.d.values():
            self.assertTrue(d["synthetic"])
            self.assertEqual(guard.check_json(d), [])

    def test_treningi_headlines(self):
        d = self.d["treningi"]
        a = d["all_time"]
        self.assertEqual(d["source"]["delimiter"], ";")
        self.assertEqual([y["year"] for y in a["per_year"]], [2024, 2025, 2026])
        self.assertTrue(300 <= a["totals"]["records"] <= 900, a["totals"]["records"])
        self.assertTrue(100 <= d["totals"]["records"] <= 320)
        self.assertIn("clock", d["available"])
        self.assertIn("amount", d["available"])
        self.assertEqual(d["top_group"]["name"], "Bieg")
        self.assertTrue(d["rituals"])
        self.assertEqual(d["rituals"][0]["item"], "Poranna pętla")
        self.assertTrue(5 <= d["peak_hour"] <= 8)
        self.assertTrue(20 <= d["totals"]["amount"]["avg"] <= 90)
        self.assertIsNotNone(d["quiz"])

    def test_zadania_headlines(self):
        d = self.d["zadania"]
        self.assertEqual(d["source"]["format"], "json")
        self.assertGreater(d["source"]["filtered_out"], 0)
        self.assertNotIn("amount", d["available"])
        self.assertEqual(d["privacy"]["items"], "hidden")
        self.assertTrue(d["rituals"])
        self.assertTrue(d["rituals"][0]["item"].startswith("Pozycja nr"))
        self.assertNotIn("przegląd", json.dumps(d, ensure_ascii=False).lower())
        self.assertTrue(300 <= d["all_time"]["totals"]["records"] <= 1500)
        self.assertGreaterEqual(len(d["group_of_month"]), 6)
        self.assertGreaterEqual(len({g["name"] for g in d["group_of_month"] if g["name"]}), 3)

    def test_committed_examples_match_generator(self):
        repo_ex = ROOT / "examples" / "any_file"
        for f in sorted(p.name for p in self.ex.iterdir()):
            self.assertEqual((repo_ex / f).read_bytes(), (self.ex / f).read_bytes(), f)


class BuildAnyFile(unittest.TestCase):
    def run_build(self, *args):
        return subprocess.run([sys.executable, "-I", str(SCRIPTS / "build_showcase.py"), *map(str, args)],
                              capture_output=True, text=True)

    def test_any_file_writes_single_dossier_page(self):
        with tempfile.TemporaryDirectory() as t:
            ex = ROOT / "examples" / "any_file"
            out = Path(t) / "out"
            r = self.run_build("--any-file", ex / "treningi.csv", "--any-mapping", ex / "treningi.mapping.json",
                               "--any-slug", "treningi", "--out", out)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(sorted(str(p.relative_to(out)) for p in out.rglob("*")),
                             ["any", "any/app.js", "any/index.html", "any/style.css", "any/treningi",
                              "any/treningi/data.json", "any/treningi/mapping.json", "index.html"])
            self.assertIn(f"python3 -m http.server 8000 --directory {out.resolve()}", r.stdout)
            self.assertIn("http://127.0.0.1:8000/any/", r.stdout)
            self.assertEqual(guard.check_path(out), [])
            page = (out / "any" / "index.html").read_text(encoding="utf-8")
            self.assertEqual(re.findall(r'data-src="([^"]+)"', page), ["treningi"])
            self.assertNotIn("zadania", page)
            self.assertNotIn("../index.html", page)
            s = json.loads(r.stdout.strip().splitlines()[-1])
            self.assertEqual(s["any_file"]["slug"], "treningi")
            self.assertEqual(s["any_file"]["page"], "any/index.html")
            r = self.run_build("--any-file", ex / "treningi.csv", "--any-mapping", ex / "treningi.mapping.json",
                               "--out", ROOT / "private-any-test")
            self.assertEqual(r.returncode, 2)
            self.assertFalse((ROOT / "private-any-test").exists())
            r = self.run_build("--any-file", ex / "treningi.csv", "--any-mapping", ex / "treningi.mapping.json",
                               "--any-slug", "../x", "--out", Path(t) / "o2")
            self.assertEqual(r.returncode, 2)
            r = self.run_build("--any-file", ex / "treningi.csv", "--out", Path(t) / "o3")
            self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
