"""Connector Kit: connectors/_kit.py (normalize, zapis), scripts/check_connector.py (walidator),
scripts/new_connector.py (szkielet) i pełna ścieżka: szkielet → eksport → events.jsonl → Dowolne akta.

Wszystkie dane są fikcyjne; każdy test pracuje w katalogu tymczasowym.
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wf_paths import ROOT, SCRIPTS, load  # noqa: E402

CONNECTORS = ROOT / "connectors"
kit = load("wf_connector_kit", CONNECTORS / "_kit.py")
check = load("wf_check_connector", SCRIPTS / "check_connector.py")
NEW = SCRIPTS / "new_connector.py"
CHECK = SCRIPTS / "check_connector.py"


def run(args, cwd=None):
    return subprocess.run([sys.executable, "-I", *map(str, args)], capture_output=True, text=True, cwd=cwd,
                          timeout=120)


def write_lines(path, objs):
    path.write_text("".join((o if isinstance(o, str) else json.dumps(o, ensure_ascii=False)) + "\n"
                            for o in objs), encoding="utf-8")


def good_events(n=40, source="demo"):
    start = datetime(2026, 2, 1, 9, 30, tzinfo=timezone(timedelta(hours=1)))
    return [{"when": (start + timedelta(days=i, hours=i % 5)).isoformat(), "item": f"poz-{i % 4:08x}",
             "group": ["Alfa", "Beta", "Gamma"][i % 3], "amount": i % 7, "source": source} for i in range(n)]


def connector_dir(tmp, name="demo", fields=("when", "item", "group", "amount")):
    d = Path(tmp) / name
    d.mkdir()
    (d / "connector.json").write_text(json.dumps({
        "name": name, "version": "0.1.0", "tool": "Fikcyjne narzędzie", "access": "export",
        "fields": list(fields), "privacy": {"reads": ["daty"], "does_not_read": ["treści"]}}), encoding="utf-8")
    return d


class NormalizeTest(unittest.TestCase):
    def test_full_event(self):
        m = kit.Masker(salt=b"s")
        e = kit.normalize({"when": "2026-03-01T07:15:00+01:00", "item": "Tajny tytuł", "group": "Projekt A",
                           "amount": 3}, "demo", mask=m)
        self.assertEqual(e["when"], "2026-03-01T07:15:00+01:00")
        self.assertEqual(e["source"], "demo")
        self.assertEqual(e["group"], "Projekt A")
        self.assertEqual(e["amount"], 3)
        self.assertNotIn("Tajny", e["item"])
        self.assertRegex(e["item"], r"^poz-[0-9a-f]{8}$")
        self.assertEqual(e["item"], kit.normalize({"when": "2026-03-02T00:00:00Z", "item": "Tajny tytuł"},
                                                  "demo", mask=m)["item"], "ta sama pozycja → ta sama maska")
        self.assertEqual(set(e), {"when", "item", "group", "amount", "source"})

    def test_optional_fields_become_null(self):
        e = kit.normalize({"when": datetime(2026, 1, 5, 12, 0, tzinfo=timezone.utc)}, "demo")
        self.assertEqual(e, {"when": "2026-01-05T12:00:00+00:00", "item": None, "group": None, "amount": None,
                             "source": "demo"})

    def test_z_suffix_and_unix(self):
        self.assertEqual(kit.normalize({"when": "2026-01-05T12:00:00Z"}, "demo")["when"], "2026-01-05T12:00:00+00:00")
        self.assertEqual(kit.normalize({"when": kit.from_unix(0)}, "demo")["when"], "1970-01-01T00:00:00+00:00")

    def test_rejects(self):
        bad = [({}, "when"), ({"when": "2026-03-01T07:15:00"}, "strefy"), ({"when": "2026-03-01"}, "strefy"),
               ({"when": "wczoraj"}, "when"), ({"when": datetime(2026, 1, 1)}, "strefy"),
               ({"when": "2026-03-01T07:15:00Z", "title": "x"}, "nieznane"),
               ({"when": "2026-03-01T07:15:00Z", "amount": "3"}, "amount"),
               ({"when": "2026-03-01T07:15:00Z", "amount": True}, "amount"),
               ({"when": "2026-03-01T07:15:00Z", "amount": float("nan")}, "amount"),
               ({"when": "2026-03-01T07:15:00Z", "group": "jan@example.com"}, "e-mail"),
               ({"when": "2026-03-01T07:15:00Z", "group": "https://x.example/a"}, "URL"),
               ({"when": "2026-03-01T07:15:00Z", "group": 5}, "group")]
        for raw, word in bad:
            with self.subTest(raw=raw), self.assertRaises(kit.ConnectorError) as cm:
                kit.normalize(raw, "demo")
            self.assertIn(word, str(cm.exception))
        with self.assertRaises(kit.ConnectorError):
            kit.normalize({"when": "2026-03-01T07:15:00Z"}, "Zła Nazwa")

    def test_keep_text_opt_in_still_checked(self):
        e = kit.normalize({"when": "2026-03-01T07:15:00Z", "item": "Bieg 5 km"}, "demo", keep_text=True)
        self.assertEqual(e["item"], "Bieg 5 km")
        for item in ("x" * 121, "napisz do jan@example.com", "zob. www.example.com", "tel 600123456789"):
            with self.subTest(item=item[:20]), self.assertRaises(kit.ConnectorError):
                kit.normalize({"when": "2026-03-01T07:15:00Z", "item": item}, "demo", keep_text=True)

    def test_write_events_sorted(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "e.jsonl"
            evs = [kit.normalize({"when": w}, "demo") for w in ("2026-03-02T00:00:00Z", "2026-03-01T00:00:00Z")]
            self.assertEqual(kit.write_events(p, evs), 2)
            lines = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]
            self.assertEqual([x["when"][:10] for x in lines], ["2026-03-01", "2026-03-02"])

    def test_window(self):
        e = kit.normalize({"when": "2026-03-01T23:30:00+01:00"}, "demo")
        self.assertTrue(kit.in_window(e, kit.parse_day("2026-03-01"), kit.parse_day("2026-03-01")))
        self.assertFalse(kit.in_window(e, kit.parse_day("2026-03-02"), None))
        self.assertFalse(kit.in_window(e, None, kit.parse_day("2026-02-28")))


class CheckConnectorTest(unittest.TestCase):
    def check(self, events, allow_text=False, fields=("when", "item", "group", "amount")):
        with tempfile.TemporaryDirectory() as tmp:
            d = connector_dir(tmp, fields=fields)
            write_lines(d / "events.jsonl", events)
            r = run([CHECK, d] + (["--allow-text"] if allow_text else []))
            return r.returncode, r.stdout + r.stderr

    def test_ok(self):
        code, out = self.check(good_events())
        self.assertEqual(code, 0, out)
        self.assertIn("OK", out)
        self.assertIn("40 zdarzeń", out)
        self.assertIn("sekcji Dowolnych akt", out)

    def assert_fails(self, mutate, word, **kw):
        evs = good_events()
        mutate(evs)
        code, out = self.check(evs, **kw)
        self.assertNotEqual(code, 0, out)
        self.assertIn(word, out)
        self.assertIn("NIE PRZESZŁO", out)
        return out

    def test_missing_when(self):
        self.assert_fails(lambda e: e[3].pop("when"), "brak pola when")

    def test_naive_time(self):
        self.assert_fails(lambda e: e[3].update(when="2026-02-04T10:00:00"), "bez strefy")

    def test_email_in_item(self):
        out = self.assert_fails(lambda e: e[5].update(item="Spotkanie z jan.kowalski@example.com"), "adres e-mail")
        self.assertNotIn("kowalski", out, "walidator nie wypisuje wartości")

    def test_url(self):
        self.assert_fails(lambda e: e[1].update(group="https://tracker.example/p/12"), "URL")

    def test_long_text(self):
        self.assert_fails(lambda e: e[2].update(item="To jest długa notatka. " * 8), "120")

    def test_long_text_allowed_with_flag(self):
        evs = good_events()
        evs[2]["item"] = "To jest długa notatka. " * 8
        code, out = self.check(evs, allow_text=True)
        self.assertEqual(code, 0, out)

    def test_unknown_key(self):
        self.assert_fails(lambda e: e[0].update(body="treść"), "nieznany klucz")

    def test_phone_token_and_ids(self):
        self.assert_fails(lambda e: e[0].update(group="tel 600123456789"), "długi ciąg cyfr")
        self.assert_fails(lambda e: e[0].update(item="ghp_" + "a1" * 10), "token")
        self.assert_fails(lambda e: e[0].update(item="3f786850e387550fdab836ed7e6dc881de23001b"), "identyfikator")

    def test_types_and_source(self):
        self.assert_fails(lambda e: e[0].update(amount="7"), "amount")
        self.assert_fails(lambda e: e[0].update(source="inny"), "source")
        self.assert_fails(lambda e: e.append("{to nie json"), "JSON")

    def test_undeclared_field(self):
        evs = good_events()
        code, out = self.check(evs, fields=("when", "group"))
        self.assertNotEqual(code, 0)
        self.assertIn("connector.json", out)

    def test_bad_connector_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = connector_dir(tmp)
            meta = json.loads((d / "connector.json").read_text())
            meta["access"] = "scraping"
            (d / "connector.json").write_text(json.dumps(meta))
            write_lines(d / "events.jsonl", good_events())
            r = run([CHECK, d])
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("access", r.stdout + r.stderr)

    def test_empty_and_missing_file(self):
        code, out = self.check([])
        self.assertNotEqual(code, 0)
        with tempfile.TemporaryDirectory() as tmp:
            d = connector_dir(tmp)
            r = run([CHECK, d])
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("--events", r.stdout + r.stderr)

    def test_only_when_still_feeds_engine(self):
        evs = [{"when": e["when"], "item": None, "group": None, "amount": None, "source": "demo"}
               for e in good_events()]
        code, out = self.check(evs, fields=("when",))
        self.assertEqual(code, 0, out)

    def test_every_key_present(self):
        self.assert_fails(lambda e: e[4].pop("group"), "brak klucza group")

    def test_sample_is_masked(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = connector_dir(tmp)
            evs = good_events()
            evs[0]["group"] = "Projekt Wydra"
            write_lines(d / "events.jsonl", evs)
            r = run([CHECK, d, "--sample", "5"])
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertNotIn("Wydra", r.stdout)
            self.assertIn("P***", r.stdout)

    def test_standard_mapping_feeds_extractor_unchanged(self):
        ax = load("any_extract", ROOT / "adapters" / "any_file" / "extract.py")
        mapping = ax.load_mapping(CONNECTORS / "STANDARD.mapping.json")
        self.assertFalse(mapping["publish_items"])
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "events.jsonl"
            evs = good_events()
            for e in evs[:10]:
                e["amount"] = None
            write_lines(p, evs)
            out = Path(tmp) / "data.json"
            r = run([ROOT / "adapters" / "any_file" / "extract.py", "--input", p, "--mapping",
                     CONNECTORS / "STANDARD.mapping.json", "--out", out])
            self.assertEqual(r.returncode, 0, r.stderr)
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(data["source"]["skipped_bad_amount"], 0, "null amount to brak, nie błąd")
            self.assertIn("top_groups", data["available"])


class ScaffoldTest(unittest.TestCase):
    def make_root(self, tmp):
        """Minimalna kopia repo: kit, walidator, szkielet, ekstraktor i strażnik."""
        root = Path(tmp) / "repo"
        (root / "connectors").mkdir(parents=True)
        for f in ("_kit.py", "STANDARD.mapping.json", "CONTRACT.md"):
            shutil.copy(CONNECTORS / f, root / "connectors" / f)
        (root / "scripts").mkdir()
        for f in ("check_connector.py", "new_connector.py", "publish_guard.py"):
            shutil.copy(SCRIPTS / f, root / "scripts" / f)
        shutil.copytree(ROOT / "adapters" / "any_file", root / "adapters" / "any_file",
                        ignore=shutil.ignore_patterns("__pycache__"))
        (root / "tests").mkdir()
        return root

    def test_rejects_bad_names_and_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_root(tmp)
            for name in ("Zla", "ma-myslnik", "1start", "_kit", "x" * 41, ""):
                r = run([NEW, name, "--root", root])
                self.assertNotEqual(r.returncode, 0, name)
            r = run([NEW, "dobry_1", "--root", root, "--access", "export"])
            self.assertEqual(r.returncode, 0, r.stderr)
            r = run([NEW, "dobry_1", "--root", root])
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("istnieje", r.stderr)
            r = run([NEW, "inny", "--root", root, "--access", "scraping"])
            self.assertNotEqual(r.returncode, 0)

    def test_every_access_generates_passing_test(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_root(tmp)
            for access in ("api", "mcp", "export", "local"):
                with self.subTest(access=access):
                    name = f"demo_{access}"
                    r = run([NEW, name, "--access", access, "--root", root])
                    self.assertEqual(r.returncode, 0, r.stderr)
                    d = root / "connectors" / name
                    for f in ("connector.py", "connector.json", "README.md", "fixture.json"):
                        self.assertTrue((d / f).is_file(), f)
                    self.assertTrue((root / "tests" / f"test_connector_{name}.py").is_file())
                    meta = json.loads((d / "connector.json").read_text(encoding="utf-8"))
                    self.assertEqual((meta["name"], meta["access"]), (name, access))
                    src = (d / "connector.py").read_text(encoding="utf-8")
                    self.assertIn("TODO", src)
                    self.assertIn("--dry-run", (d / "README.md").read_text(encoding="utf-8"))
                    t = run(["-m", "unittest", "discover", "-s", "tests", "-p", f"test_connector_{name}.py"],
                            cwd=root)
                    self.assertEqual(t.returncode, 0, t.stdout + t.stderr)
                    self.assertIn("OK", t.stderr)
            api = (root / "connectors" / "demo_api" / "connector.py").read_text(encoding="utf-8")
            self.assertIn("urllib.request", api)
            self.assertIn("DEMO_API_TOKEN", api)
            self.assertIn("next", api)
            mcp = (root / "connectors" / "demo_mcp" / "connector.py").read_text(encoding="utf-8")
            self.assertIn("MCP", mcp)
            local = (root / "connectors" / "demo_local" / "connector.py").read_text(encoding="utf-8")
            self.assertIn("mode=ro", local)

    def test_fictional_export_connector_end_to_end(self):
        """Szkielet „export” bez zmian: plik eksportu → events.jsonl → walidator → Dowolne akta."""
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_root(tmp)
            r = run([NEW, "dziennik_kawy", "--access", "export", "--root", root])
            self.assertEqual(r.returncode, 0, r.stderr)
            d = root / "connectors" / "dziennik_kawy"
            export = Path(tmp) / "inbox" / "kawy.json"
            export.parent.mkdir()
            start = datetime(2026, 1, 1, 8, 0, tzinfo=timezone.utc)
            export.write_text(json.dumps([
                {"created_at": (start + timedelta(days=i, hours=i % 9)).isoformat(),
                 "title": "Sekretne espresso" if i % 2 else "Flat white u Basi",
                 "project": ["Dom", "Biuro", "Kawiarnia"][i % 3], "minutes": 5 + i % 10, "body": "notatka"}
                for i in range(50)]), encoding="utf-8")
            out = Path(tmp) / "out" / "events.jsonl"
            dry = run([d / "connector.py", "--input", export, "--out", out, "--dry-run"])
            self.assertEqual(dry.returncode, 0, dry.stderr)
            self.assertFalse(out.exists(), "--dry-run nic nie zapisuje")
            self.assertIn("50", dry.stdout)
            self.assertNotIn("espresso", dry.stdout)
            r = run([d / "connector.py", "--input", export, "--out", out, "--since", "2026-01-11"])
            self.assertEqual(r.returncode, 0, r.stderr)
            text = out.read_text(encoding="utf-8")
            self.assertEqual(len(text.splitlines()), 40)
            for secret in ("espresso", "Basi", "notatka", "body", "title"):
                self.assertNotIn(secret, text)
            c = run([root / "scripts" / "check_connector.py", d, "--events", out])
            self.assertEqual(c.returncode, 0, c.stdout + c.stderr)
            self.assertIn("OK", c.stdout)
            self.assertIn("40 zdarzeń", c.stdout)


class ShippedConnectorsTest(unittest.TestCase):
    def test_contract_docs(self):
        text = (CONNECTORS / "CONTRACT.md").read_text(encoding="utf-8")
        for word in ("events.jsonl", "connector.json", "when", "STANDARD.mapping.json", "does_not_read"):
            self.assertIn(word, text)

    def test_every_connector_has_valid_metadata(self):
        dirs = [d for d in CONNECTORS.iterdir() if d.is_dir() and not d.name.startswith(("_", "."))]
        self.assertTrue(dirs)
        for d in dirs:
            with self.subTest(d=d.name):
                self.assertEqual(check.check_meta(d), [])


if __name__ == "__main__":
    unittest.main()
