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


if __name__ == "__main__":
    unittest.main()
