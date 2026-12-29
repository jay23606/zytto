import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from zytto import cli, leaks, scan

CLAUDE = {"model": "m", "system": [{"type": "text", "text": "Instructions of the client"}], "tools": [{"description": "a tool"}],
          "messages": [{"role": "user", "content": [{"type": "text", "text": "Write to PERSON_1a2b3c4d and to Gina Ferri, door 4821-K"}]},
                       {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "secret-id", "content": "Gina Ferri again, input x"}]}]}
CODEX = {"model": "m", "instructions": "Instructions of the client", "input": [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Write to Gina Ferri"}]}]}
AGY = {"project": "p", "request": {"systemInstruction": {"parts": [{"text": "Instructions of the client"}]}, "contents": [{"role": "user", "parts": [{"text": "Write to Gina Ferri"}]}]}}


class LeakTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def log(self, *bodies, name="20270101-100000-a", client="claude", status="HTTP 200"):
        folder = self.root / "bodies" / name
        folder.mkdir(parents=True, exist_ok=True)
        for i, body in enumerate(bodies, len(list(folder.glob("*.json")))):
            (folder / f"{i:04}.json").write_text(json.dumps(body), encoding="utf-8")
            (folder / f"{i:04}.meta").write_text(json.dumps({"client": client} if client else {}), encoding="utf-8")
            (folder / f"{i:04}.status").write_text(f"POST /v1/messages  {status}\n", encoding="utf-8")

    def test_only_the_conversation_is_read_once(self):
        for body in (CLAUDE, CODEX, AGY):
            found = {}
            leaks.texts(body, found)
            self.assertIn("Gina Ferri", " ".join(found))
            self.assertIn("Instructions of the client", found)  # they can hold a CLAUDE.md
            self.assertNotIn("a tool", found)
            self.assertNotIn("secret-id", found)
        found = {}
        leaks.texts([{"type": "document", "source": {"type": "text", "data": "Gina Ferri"}}, {"source": {"type": "base64", "data": "QUJD" * 100}}], found)
        self.assertEqual(list(found), ["Gina Ferri"])
        self.log(CODEX, name="20270101-100000-a", client="codex")
        self.log(CLAUDE, CLAUDE, name="20270101-110000-b")
        self.log(name="20270101-120000-c")  # a session without a request
        client, sent = leaks.last_session(self.root / "bodies")
        self.assertEqual((client, len(sent)), ("claude", 3))
        with self.assertRaisesRegex(SystemExit, "--zytto-log"):
            leaks.last_session(self.root / "none")

    def test_only_what_reached_the_provider_goes_out_again(self):
        self.log(CODEX, status="ClientConnectorError", client="codex")
        self.log(CODEX, status="HTTP 401", client="codex")
        with self.assertRaisesRegex(SystemExit, "no log yet"):
            leaks.last_session(self.root / "bodies")
        self.log(CLAUDE, client=None)  # by an older version, which did not write the client
        with self.assertRaisesRegex(SystemExit, "older version"):
            leaks.last_session(self.root / "bodies")

    def test_an_answer_without_a_list(self):
        for reply in ("", "[", "I found nothing.", "[1, 2]", '[{"name": "x"}]'):
            self.assertIsNone(leaks.answers(reply), reply)
        self.assertEqual(leaks.answers("[1] Here it is: []"), [])
        self.assertEqual(leaks.answers('[] No, wait: [{"value": "Nira"}]'), [("Nira", "MANUAL")])
        self.assertEqual(leaks.answers('[{"value": "a{b}", "kind": "secret"}]'), [("a{b}", "SECRET")])

    def test_values_without_spaces_around_them(self):
        rows = leaks.seen([("李明", "PERSON"), ("Nira", "PERSON"), ("Gina Ferri", "PERSON"), ("Ann", "PERSON"), ("Zorana", "PERSON")], ["我是李明。 Nira_notes, Gina\nFerri, Announcement 请联系Zorana。"])
        self.assertEqual([r["value"] for r in rows], ["李明", "Nira", "Gina Ferri", "Zorana"])

    def test_only_what_was_really_sent_is_shown(self):
        reply = 'Here:\n[{"value": "Gina Ferri", "kind": "PERSON"}, {"value": "Ferri", "kind": "PERSON"}, {"value": "Marco Zanotti", "kind": "PERSON"}, {"value": "4821-K", "kind": "door"}, {"value": "Announcement"}]'
        rows = leaks.seen(leaks.answers(reply), ["Write to PERSON_1a2b3c4d and to Gina Ferri, door 4821-K", "Gina Ferri"])
        # Marco Zanotti was hidden: the answer had his placeholder turned back, the log has not.
        self.assertEqual([(r["value"], r["label"], r["count"], r["sure"]) for r in rows], [("Gina Ferri", "PERSON", "2", False), ("4821-K", "MANUAL", "1", False)])
        self.assertNotIn("PERSON_1a2b3c4d", str(rows))
        self.assertEqual(leaks.seen([("1a2b3c4d", "SECRET")], ["PERSON_1a2b3c4d"]), [])
        self.assertEqual(leaks.seen([("Gina Ferri", "PERSON")], ["Gina Ferri"], {"gina ferri"}), [])

    def test_the_report_holds_no_real_value(self):
        rows = leaks.seen([("Hermanos Rosselló S.L.N.E", "ORG"), ("gina.ferri82", "USERNAME"), ("Νίκος", "PERSON")], ["Hermanos Rosselló S.L.N.E, gina.ferri82, Νίκος"])
        self.assertEqual(len(rows), 3)
        for _ in range(50):
            text = leaks.report(rows, "Claude Code", "1.0")
            for word in ("Hermanos", "Rosselló", "gina", "ferri", "Νίκος"):
                self.assertNotIn(word, text)
            self.assertRegex(text, r"`[A-Z][a-z]{7} [A-Z][a-z]{7} S\.L\.N\.E`")
            self.assertRegex(text, r"`[a-z]{4}\.[a-z]{5}\d\d`")
            for value, label in (("AB", "ORG"), ("A.B. LLC", "ORG"), ("!!", "SECRET"), ("@@@---", "SECRET"), ("@@@--- Ltd", "ORG"), ("--", "MANUAL"), ("ⅠⅡ", "PERSON"), ("7 De Van", "ADDRESS"), ("李明", "PERSON"), ("ß", "PERSON"), ("Sp", "MANUAL")):
                self.assertFalse({w for w in leaks.invented(value, label).casefold().split() if w not in ("llc", "ltd")} & set(value.casefold().split()), value)

    def test_long_sessions(self):
        parts, left = leaks.batches(["x" * 1000 + str(i) for i in range(1000)])
        self.assertEqual((len(parts), max(map(len, parts))), (leaks.BATCHES, leaks.BATCH))
        self.assertEqual(sum(map(len, parts)) - (leaks.BATCHES - 1) * leaks.OVERLAP + left, sum(len("x" * 1000 + str(i)) for i in range(1000)) + 2 * 999)
        self.assertIn("999", parts[0])  # the newest first
        self.assertEqual(leaks.batches(["short"]), (["short"], 0))

    def test_from_the_log_to_the_choices(self):
        self.log(CLAUDE)
        asked = []

        def start(adapter, args, options, to_scan, env, run):
            class Engine:
                by_value = {"4821-K": "SECRET_00000000", "Marco Zanotti": "PERSON_00000000"}
            answer = lambda command, **k: asked.append(k["input"]) or type("R", (), {"returncode": 0, "stdout": '[{"value": "Gina Ferri", "kind": "PERSON"}]', "stderr": ""})
            with patch.object(leaks.subprocess, "run", answer):
                return run(Engine(), ["claude", *args], env)
        saved, says = [], iter(["n", "y"])
        with patch.object(leaks, "STATE", self.root), patch.object(cli, "start", start), patch("builtins.input", lambda _: next(says)), patch.object(scan, "load", lambda: {"hide": {}, "skip": [], "files": []}), \
                patch.object(scan, "pick", lambda rows, note: rows[:1]), patch.object(scan, "decide", lambda items, chosen: saved.append((items, chosen))), \
                redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()):
            self.assertEqual((leaks.main([]), asked), (1, []))  # nothing is sent without a yes
            self.assertEqual(leaks.main([]), 0)
        self.assertIn("Gina Ferri, door 4821-K", asked[0])
        self.assertEqual([[r["value"] for r in x] for x in saved[0]], [["Gina Ferri"], ["Gina Ferri"]])  # what was not ticked is not remembered as harmless
        self.assertNotIn("Gina", out.getvalue())

    def test_tools_and_servers_are_off_only_for_the_question(self):
        from zytto.adapters import codex
        from zytto.servers import Server
        adapter = codex.Codex()
        with patch.object(codex, "_recent"), patch.object(codex, "_catalog", return_value="c"), patch.object(codex, "WINDOWS", False):
            normal = adapter.command("codex", [*adapter.question], "http://127.0.0.1:1/k", self.root)[0]
            adapter.asking = True
            asking = adapter.command("codex", [*adapter.question], "http://127.0.0.1:1/k", self.root, [Server("crm", '["crm", []]')])[0]
            with self.assertRaisesRegex(SystemExit, "my.crm"):
                adapter.command("codex", [*adapter.question], "http://127.0.0.1:1/k", self.root, [Server("my.crm", '["crm", []]')])
        self.assertNotIn("features.shell_tool=false", normal)
        self.assertIn("features.shell_tool=false", asking)
        self.assertIn("mcp_servers.crm.enabled=false", asking)

    def test_a_client_that_cannot_be_asked(self):
        self.log(AGY, client="agy")
        with patch.object(leaks, "STATE", self.root), self.assertRaisesRegex(SystemExit, "Antigravity CLI yet"):
            leaks.main([])


if __name__ == "__main__":
    unittest.main()
