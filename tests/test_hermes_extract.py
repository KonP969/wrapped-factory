"""Tests for adapters/hermes_state/extract.py (copied from hermes-wrapped, paths adapted).
Run: python3 -m unittest discover -s tests -v"""
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wf_paths import HERMES, hermes_extract  # noqa: E402

extract = hermes_extract()

SECRET_CONTENT = "SUPER_SECRET_MESSAGE_BODY_42"
SECRET_REASONING = "PRIVATE_REASONING_TEXT"
SECRET_CHAT = "chat-987654321"
SECRET_USER = "user-123456789"
SECRET_ORIGIN = '{"origin":"PRIVATE_ORIGIN"}'
SECRET_PROMPT = "SYSTEM_PROMPT_DO_NOT_LEAK"


def ts(y, m, d, h=12):
    return datetime(y, m, d, h, tzinfo=timezone.utc).timestamp()


def build_db(path):
    con = sqlite3.connect(path)
    con.executescript("""
    CREATE TABLE sessions (id TEXT PRIMARY KEY, source TEXT, user_id TEXT,
      chat_id TEXT, origin_json TEXT, system_prompt TEXT, model TEXT,
      parent_session_id TEXT, started_at REAL, ended_at REAL,
      message_count INTEGER, tool_call_count INTEGER, input_tokens INTEGER,
      output_tokens INTEGER, cache_read_tokens INTEGER, title TEXT);
    CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT, role TEXT,
      content TEXT, tool_calls TEXT, tool_name TEXT, timestamp REAL,
      reasoning TEXT);
    """)
    sessions = [
        # id, source, model, start, msgs, title
        ("s1", "discord", "claude-opus-5-5[1m]", ts(2026, 8, 5, 14), 50, "Wywiad do projektu Brain"),
        ("s2", "telegram", "gpt-6.1-sol", ts(2026, 9, 1, 15), 10, "Klucz API: sk-abcdef1234567890xyz"),
        ("s3", "cli", "gpt-6.2-sol", ts(2026, 9, 2, 15), 8, "Napisz do jan.kowalski@example.com"),
        ("s4", "tui", "gpt-5.6-terra", ts(2026, 9, 2, 16), 6, "Zadzwoń +48 600 123 456"),
        ("s5", "discord", "z-ai/glm-5.3-flash", ts(2026, 9, 2, 16), 4, "Sprawdź https://evil.example/x"),
        ("s6", "discord", "claude-sonnet-5-5", ts(2026, 9, 3, 16), 3, "Zamówienie 1234567890"),
        ("s7", "discord", "gpt-6.2-astra", ts(2026, 9, 3, 16), 2, "Tajny projekt Orzeł"),
        ("s8", "cron", "gpt-6.1-sol", ts(2026, 9, 3, 3), 2, "Nocny raport cron"),
        ("s9", "cron", "gpt-6.1-sol", ts(2026, 9, 4, 3), 2, None),
        ("s10", "cron", "gpt-6.1-sol", ts(2026, 9, 4, 4), 2, None),
        ("s11", "subagent", "claude-opus-5-5[1m]", ts(2026, 9, 4, 5), 2, "Subagent zadanie"),
    ]
    for sid, src, model, start, mc, title in sessions:
        con.execute("INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (sid, src, SECRET_USER, SECRET_CHAT, SECRET_ORIGIN,
                     SECRET_PROMPT, model, None, start, start + 600, mc, 1,
                     100, 10, 1000, title))
    msgs = [
        ("s1", "user", None, ts(2026, 8, 5, 14)),
        ("s1", "user", None, ts(2026, 8, 5, 15)),
        ("s1", "assistant", None, ts(2026, 8, 5, 15)),
        ("s1", "tool", "read_file", ts(2026, 8, 5, 15)),
        ("s1", "tool", "read_file", ts(2026, 8, 5, 15)),
        ("s1", "tool", "read_file", ts(2026, 8, 5, 15)),
        ("s1", "tool", "terminal", ts(2026, 8, 5, 15)),
        ("s1", "tool", "terminal", ts(2026, 8, 5, 15)),
        ("s1", "tool", "patch", ts(2026, 8, 5, 15)),
        ("s1", "tool", "skill_manage", ts(2026, 8, 5, 15)),
        ("s8", "user", None, ts(2026, 9, 3, 3)),
    ]
    for sid, role, tool, t in msgs:
        con.execute("INSERT INTO messages (session_id, role, content, tool_calls,"
                    " tool_name, timestamp, reasoning) VALUES (?,?,?,?,?,?,?)",
                    (sid, role, SECRET_CONTENT, '{"args":"' + SECRET_CONTENT + '"}',
                     tool, t, SECRET_REASONING))
    con.commit()
    con.close()


class ExtractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        cls.db = d / "state.db"
        build_db(cls.db)
        skills = d / "skills"
        for name in ("a", "b", "c/d"):
            (skills / name).mkdir(parents=True)
            (skills / name / "SKILL.md").write_text("x")
        deny = d / "deny.txt"
        deny.write_text("# komentarz\norzeł\n", encoding="utf-8")
        cls.out = d / "data.json"
        r = subprocess.run(
            [sys.executable, "-I", str(HERMES / "extract.py"),
             "--db", str(cls.db), "--out", str(cls.out),
             "--skills-dir", str(skills), "--denylist", str(deny)],
            capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        cls.raw = cls.out.read_text(encoding="utf-8")
        cls.data = json.loads(cls.raw)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_totals_and_sources(self):
        d = self.data
        self.assertEqual(d["totals"]["sessions"], 11)
        self.assertEqual(d["totals"]["user_messages"], 3)
        self.assertEqual(d["totals"]["tool_calls"], 7)
        src = {x["source"]: x["count"] for x in d["by_source"]}
        self.assertEqual(src, {"discord": 4, "telegram": 1, "cli": 1, "tui": 1,
                               "cron": 3, "subagent": 1})
        self.assertEqual(d["crews"], {"human": 7, "cron": 3, "subagent": 1, "other": 0})

    def test_months_and_busiest_day(self):
        self.assertEqual([(m["key"], m["count"]) for m in self.data["per_month"]],
                         [("2026-08", 1), ("2026-09", 10)])
        self.assertEqual(self.data["busiest_day"]["count"], 3)
        self.assertEqual(self.data["busiest_day"]["date"], "2026-09-02")

    def test_hours_in_warsaw_time(self):
        h = self.data["hours_human"]
        # user msgs at 14:00 and 15:00 UTC in August -> 16:00 and 17:00 CEST
        self.assertEqual(h[16], 1)
        self.assertEqual(h[17], 1)
        self.assertEqual(sum(h), 2)  # cron user message excluded
        self.assertEqual(sum(self.data["hours_all"]), 11)
        self.assertEqual(sum(w["count"] for w in self.data["weekdays"]), 11)

    def test_tools_models_tokens_skills(self):
        d = self.data
        self.assertEqual(d["top_tools"][0], {"name": "read_file", "count": 3})
        self.assertEqual(d["skill_manage_calls"], 1)
        self.assertEqual(d["skills_count"], 3)
        fams = {m["family"]: m["sessions"] for m in d["models"]}
        self.assertEqual(fams["GPT Sol"], 5)
        self.assertEqual(fams["Claude Opus"], 2)
        self.assertEqual(fams["GLM"], 1)
        self.assertEqual(d["tokens"]["input_tokens"], 1100)
        self.assertEqual(d["quiz"]["answer"], "read_file")
        self.assertIn("read_file", d["quiz"]["options"])
        self.assertEqual(len(set(d["quiz"]["options"])), 3)

    def test_longest_human(self):
        lh = self.data["longest_human"]
        self.assertEqual(lh["messages"], 50)
        self.assertEqual(lh["title"], "Wywiad do projektu Brain")

    def test_title_filter(self):
        titles = [t["title"] for t in self.data["case_titles"]]
        self.assertEqual(titles, ["Wywiad do projektu Brain"])
        for bad in ("sk-abc", "example.com", "600 123", "https://", "1234567890",
                    "Orzeł", "Nocny raport cron", "Subagent zadanie"):
            self.assertNotIn(bad, self.raw)

    def test_hide_titles_flag(self):
        with tempfile.TemporaryDirectory() as t:
            out = Path(t) / "hidden.json"
            r = subprocess.run([sys.executable, "-I", str(HERMES / "extract.py"), "--db", str(self.db),
                                "--out", str(out), "--hide-titles"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            raw = out.read_text(encoding="utf-8")
            d = json.loads(raw)
        for real in ("Wywiad do projektu Brain", "Orzeł", "orzeł"):    # bez prywatnej denylisty też nic
            self.assertNotIn(real, raw)
        n = len(d["case_titles"])
        self.assertGreaterEqual(n, 1)
        self.assertEqual([c["title"] for c in d["case_titles"]], [f"Sprawa nr {i}" for i in range(1, n + 1)])
        self.assertEqual(d["longest_human"]["title"], "Sprawa nr 1")      # ta sama sprawa, ten sam numer
        self.assertEqual(d["longest_human"]["messages"], 50)              # liczby zostają
        self.assertTrue(d["titles_hidden"])
        self.assertEqual(d["totals"], self.data["totals"])
        self.assertNotIn("titles_hidden", self.data)                      # domyślnie tytuły bez zmian

    def test_hide_titles_unit_numbers_and_redacted(self):
        d = {"case_titles": [{"title": "A"}, {"title": "B"}],
             "longest_human": {"title": "C", "redacted": False}}
        extract.hide_titles(d)
        self.assertEqual([c["title"] for c in d["case_titles"]], ["Sprawa nr 1", "Sprawa nr 2"])
        self.assertEqual(d["longest_human"]["title"], "Sprawa nr 3")
        d = {"case_titles": [], "longest_human": {"title": "[akta utajnione]", "redacted": True}}
        self.assertEqual(extract.hide_titles(d)["longest_human"]["title"], "[akta utajnione]")

    def test_is_safe_title_unit(self):
        ok = ["Hermes Wrapped — slajdy", "Plan migracji laptopa"]
        bad = ["ghp_abcdefghijklmnop", "hasło do routera", "ID 4815162342",
               "token z GitHuba", "aGVsbG8gd29ybGQgdGhpcyBpcyBzZWNyZXQ=",
               "", None, "napisz na a@b.pl"]
        for t in ok:
            self.assertTrue(extract.is_safe_title(t), t)
        for t in bad:
            self.assertFalse(extract.is_safe_title(t), t)
        self.assertFalse(extract.is_safe_title("Projekt Zeus", ["zeus"]))

    def test_no_forbidden_fields_leak(self):
        for secret in (SECRET_CONTENT, SECRET_REASONING, SECRET_CHAT, SECRET_USER,
                       "PRIVATE_ORIGIN", SECRET_PROMPT):
            self.assertNotIn(secret, self.raw)

        def keys(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    yield k
                    yield from keys(v)
            elif isinstance(o, list):
                for v in o:
                    yield from keys(v)
        forbidden = {"content", "reasoning", "user_id", "chat_id", "origin_json",
                     "system_prompt", "tool_calls_json", "id", "session_id"}
        self.assertFalse(forbidden & set(keys(self.data)))

    def test_db_opened_read_only(self):
        before = self.db.stat().st_mtime_ns
        extract.extract(str(self.db))
        self.assertEqual(before, self.db.stat().st_mtime_ns)

    def test_not_synthetic_without_marker_and_edition_from_range(self):
        self.assertFalse(self.data["synthetic"])
        self.assertEqual(self.data["edition"], "Sezon 1 · sierpień–wrzesień 2026")

    def test_synthetic_flag_and_edition_override(self):
        d = extract.extract(str(self.db), edition="Sezon X", synthetic=True)
        self.assertTrue(d["synthetic"])
        self.assertEqual(d["edition"], "Sezon X")

    def test_db_is_required(self):
        r = subprocess.run([sys.executable, "-I", str(HERMES / "extract.py"), "--out", "/dev/null"],
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--db", r.stderr)

    def test_generic_titles_skipped(self):
        for t in ["Wznów poprzednią rozmowę", "Nowa rozmowa", "Kontynuacja",
                  "kontynuuj", "Nowa sesja"]:
            self.assertTrue(extract.is_generic_title(t), t)
        self.assertFalse(extract.is_generic_title("Radar okazji Black Friday"))

    def test_archetype_rules(self):
        a = extract.derive_archetype({"cron": 60, "subagent": 30, "discord": 10},
                                     "read_file", 215)
        self.assertEqual(a["name"], "Nocny stróż")
        self.assertIn("wydziałem", a["full_name"])
        self.assertEqual(a["badges"], ["Archiwista", "Czytelnik akt"])
        b = extract.derive_archetype({"subagent": 50, "cron": 10, "cli": 5},
                                     "terminal", 0)
        self.assertEqual(b["name"], "Szef wydziału")
        self.assertEqual(b["full_name"], "Szef wydziału")
        c = extract.derive_archetype({"telegram": 9, "cron": 1}, None, 0)
        self.assertEqual(c["name"], "Detektyw terenowy")
        # synthetic DB: human majority
        self.assertEqual(self.data["archetype"]["key"], "human")


class SkillsOriginTest(unittest.TestCase):
    """Pochodzenie skilli: precedencja kubełków, wtyczki, brak plików → brak klucza, brak pełnych list."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.skills = self.d / "skills"
        self.skills.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def skill(self, name, author=None, sub="x"):
        p = self.skills / sub / name
        p.mkdir(parents=True)
        fm = "---\nname: %s\n%s---\nbody author: Hermes\n" % (name, f"author: {author}\n" if author else "")
        (p / "SKILL.md").write_text(fm, encoding="utf-8")

    def write(self, manifest=(), hub=None, usage=None):
        if manifest:
            (self.skills / ".bundled_manifest").write_text("".join(f"{n}:abc123\n" for n in manifest))
        if hub is not None:
            (self.skills / ".hub").mkdir()
            (self.skills / ".hub" / "lock.json").write_text(json.dumps({"version": 1, "installed": hub}))
        if usage is not None:
            (self.skills / ".usage.json").write_text(json.dumps(usage))

    def test_classify_precedence_unit(self):
        c = extract.classify_skill
        kw = dict(hub={"h"}, bundled={"h", "b", "lb"}, library={"lb", "l", "la"})
        self.assertEqual(c("h", created_by=None, author=None, **kw), "installed")        # hub > bundled
        self.assertEqual(c("b", created_by="installed", author=None, **kw), "installed")  # installed > bundled
        self.assertEqual(c("lb", created_by=None, author=None, **kw), "bundled")         # bundled > library
        self.assertEqual(c("la", created_by="agent", author=None, **kw), "library")      # library > agent
        self.assertEqual(c("a", created_by="agent", author="Ktoś Obcy", **kw), "agent")
        self.assertEqual(c("n1", created_by=None, author="Konrad + Hermes Agent", **kw), "agent")
        self.assertEqual(c("n2", created_by=None, author=None, **kw), "installed")
        self.assertEqual(c("n3", created_by=None, author="Obcy Autor", **kw), "installed")

    def test_untracked_skill_in_category_dir_is_agent(self):
        """Bez created_by i bez autora: skill w katalogu kategorii pisze Hermes (agent),
        skill na najwyższym poziomie to coś przyniesionego z zewnątrz (installed)."""
        c = extract.classify_skill
        kw = dict(hub=set(), bundled=set(), library=set(), created_by=None, author=None)
        self.assertEqual(c("w-kategorii", nested=True, **kw), "agent")
        self.assertEqual(c("na-wierzchu", nested=False, **kw), "installed")
        self.assertEqual(c("obcy-w-kategorii", nested=True, hub=set(), bundled=set(), library=set(),
                           created_by=None, author="Jan Obcy"), "installed")

    def test_extra_skill_dirs_count_as_installed(self):
        """Skille z dodatkowych katalogów (np. ~/.agents/skills z `npx … skills install`)
        to świadome instalacje; ta sama nazwa w dwóch katalogach liczy się raz."""
        self.skill("fab1", "Hermes Agent")
        (self.skills / "kat" / "domowy").mkdir(parents=True)
        (self.skills / "kat" / "domowy" / "SKILL.md").write_text("---\nname: domowy\n---\n")
        self.write(manifest=["fab1"], usage={})
        extra1, extra2 = self.d / "agents-skills", self.d / "claude-skills"
        for root in (extra1, extra2):
            for n in ("pakiet-a", "pakiet-b"):
                (root / n).mkdir(parents=True)
                (root / n / "SKILL.md").write_text(f"---\nname: {n}\n---\n")
        o = extract.skills_origin(self.skills, extra_dirs=[extra1, extra2])
        self.assertEqual(o["counts"]["installed"], 2)
        self.assertEqual(o["counts"]["agent"], 1)
        names = [r["name"] for r in o["installed"]]
        self.assertEqual(sorted(names), ["pakiet-a", "pakiet-b"])
        self.assertTrue(all(r["source"] == "external" and r["installed_at"] for r in o["installed"]))

    def test_buckets_plugins_and_dates(self):
        for n in ("fab1", "fab2"):
            self.skill(n, "Hermes Agent")
        self.skill("hubowy", "Ktoś")
        self.skill("lib1", "Konrad + Hermes Agent")
        self.skill("lib2")
        self.skill("samodzielny")
        self.skill("autorski", "Hermes Agent")
        self.skill("obcy", "Jan Obcy")
        self.skill("zarchiwizowany", sub=".archive")
        self.skill("kurator", sub=".curator_tmp")
        self.write(manifest=["fab1", "fab2", "nie-na-dysku"],
                   hub={"hubowy": {"source": "hub", "identifier": "x/hubowy", "installed_at": "2026-09-01T10:00:00Z"}},
                   usage={"samodzielny": {"created_by": "agent", "use_count": 7, "state": "active"},
                          "lib1": {"created_by": None, "use_count": 12},
                          "hubowy": {"created_by": "installed", "use_count": 3},
                          "obcy": {"created_by": None, "created_at": "2026-10-05T08:00:00Z"},
                          "zarchiwizowany": {"created_by": "agent", "state": "archived", "use_count": 99},
                          "stary": {"created_by": "agent", "state": "archived"}})
        lib = self.d / "lib.txt"
        lib.write_text("# moja biblioteka\nlib1\nlib2\nfab2\nnie-zainstalowany\n")
        plugins = self.d / "plugins"
        for n in ("alfa", "beta", "x-subscription-directsdk", "claude-subscription", ".ukryty"):
            (plugins / n).mkdir(parents=True)
        (plugins / "plik.txt").write_text("nie wtyczka")
        o = extract.skills_origin(self.skills, plugins, lib)
        self.assertEqual(o["counts"], {"library": 2, "installed": 2, "installed_plugins": 2,
                                       "agent": 2, "bundled": 2})
        self.assertEqual(o["installed"], [
            {"name": "hubowy", "source": "hub", "installed_at": "2026-09-01"},
            {"name": "obcy", "source": "external", "installed_at": "2026-10-05"},
            {"name": "alfa", "source": "plugin", "installed_at": None},
            {"name": "beta", "source": "plugin", "installed_at": None}])
        self.assertEqual(o["agent_archived"], 2)
        self.assertEqual(o["top_used"]["library"], [{"name": "lib1", "use_count": 12}])
        self.assertEqual(o["top_used"]["agent"], [{"name": "samodzielny", "use_count": 7}])
        self.assertEqual(o["top_used"]["installed"], [{"name": "hubowy", "use_count": 3}])
        raw = json.dumps(o)
        for hidden in ("directsdk", "subscription", "zarchiwizowany", "kurator", "ukryty", "lib2", "autorski",
                       "nie-zainstalowany", "fab1"):
            self.assertNotIn(hidden, raw)
        # bez listy biblioteki lib1 (autor z „Hermes”) i lib2 (bez autora, w katalogu kategorii)
        # trafiają do agenta
        o2 = extract.skills_origin(self.skills)
        self.assertEqual(o2["counts"]["library"], 0)
        self.assertEqual(o2["counts"]["agent"], 4)
        self.assertEqual(o2["counts"]["installed"], 2)
        self.assertEqual(o2["counts"]["installed_plugins"], 0)

    def test_top_used_capped_at_three_and_no_full_lists(self):
        names = [f"auto-{i:02d}" for i in range(12)]
        for n in names:
            self.skill(n)
        self.write(usage={n: {"created_by": "agent", "use_count": i + 1} for i, n in enumerate(names)})
        o = extract.skills_origin(self.skills)
        self.assertEqual(o["counts"]["agent"], 12)
        self.assertEqual([r["name"] for r in o["top_used"]["agent"]], ["auto-11", "auto-10", "auto-09"])
        self.assertEqual(o["installed"], [])
        self.assertEqual(sum(n in json.dumps(o) for n in names), 3)
        self.assertEqual(set(o), {"counts", "installed", "top_used", "agent_archived", "rule"})

    def test_missing_provenance_files_means_no_key(self):
        self.skill("cokolwiek")
        self.assertIsNone(extract.skills_origin(self.skills))
        self.assertIsNone(extract.skills_origin(None))
        self.assertIsNone(extract.skills_origin(self.d / "brak"))
        db = self.d / "state.db"
        build_db(db)
        self.assertNotIn("skills_origin", extract.extract(str(db), self.skills))
        self.write(manifest=["cokolwiek"])
        self.assertIn("skills_origin", extract.extract(str(db), self.skills))

    def test_cli_flags(self):
        db = self.d / "state.db"
        build_db(db)
        self.skill("s1")
        self.write(usage={"s1": {"created_by": "agent"}})
        (self.d / "plugins" / "p1").mkdir(parents=True)
        lib = self.d / "lib.txt"
        lib.write_text("s1\n")
        out = self.d / "o.json"
        base = [sys.executable, "-I", str(HERMES / "extract.py"), "--db", str(db), "--out", str(out),
                "--skills-dir", str(self.skills)]
        r = subprocess.run(base + ["--plugins-dir", str(self.d / "plugins"), "--library-list", str(lib)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        c = json.loads(out.read_text(encoding="utf-8"))["skills_origin"]["counts"]
        self.assertEqual((c["library"], c["agent"], c["installed_plugins"]), (1, 0, 1))
        r = subprocess.run(base + ["--library-list", str(self.d / "brak.txt")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
