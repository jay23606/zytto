"""zytto mail, against an invented mail server that speaks IMAP. Nobody's mail is in it."""
import imaplib
import io
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from zytto import adapters, cli, mail
from zytto.servers import Server

MAILS = {
    7: "From: Marco Zanotti <marco@postaprova.test>\r\nTo: me@postaprova.test\r\nDate: Mon, 01 Dec 2026 10:00:00 +0100\r\nSubject: Preventivo\r\n\r\nIl codice del portone e' 8721.\r\n",
    9: "From: =?utf-8?q?Nicol=C3=B2_Bianchi?= <nicolo@postaprova.test>\r\nSubject: Ciao\r\nMIME-Version: 1.0\r\nContent-Type: multipart/mixed; boundary=b\r\n\r\n--b\r\nContent-Type: text/html; charset=utf-8\r\n\r\n"
       "<style>x{}</style><p>Caro Marco,</p><p>a&nbsp;presto</p>\r\n--b\r\nContent-Type: application/pdf\r\nContent-Disposition: attachment; filename=fattura.pdf\r\n\r\nx\r\n--b--\r\n",
    15: "From: y@postaprova.test\r\nContent-Type: multipart/alternative; boundary=b\r\n\r\n--b\r\nContent-Type: text/plain\r\n\r\n \r\n--b\r\nContent-Type: text/html\r\n\r\n<p>only here</p>\r\n--b--\r\n",
    12: "From: x@postaprova.test\r\nSubject: strange\r\nContent-Type: text/plain; charset=nonsense\r\n\r\nhello\r\n"}


class MailServer:
    """Enough of IMAP for one connection after the other. It writes down every command."""
    def __init__(self, folders=('(\\HasNoChildren) "/" "INBOX"', '(\\All \\HasNoChildren) "/" "[Prova]/Tutti i messaggi"')):
        self.folders, self.seen, self.found, self.late, self.refuse = folders, [], "7 9 12", False, ""
        self.socket = socket.create_server(("127.0.0.1", 0))
        self.port = self.socket.getsockname()[1]
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        while True:
            try:
                client, _ = self.socket.accept()
            except OSError:
                return
            with client, client.makefile("rwb") as f:
                self.talk(f)

    def talk(self, f):
        def say(text):
            f.write(text.encode() + b"\r\n")
            f.flush()
        say("* OK ready")
        while line := f.readline().decode():
            tag, _, command = line.strip().partition(" ")
            if m := re.search(r"\{(\d+)\}$", command):
                say("+ go on")
                command = command[:m.start()] + "<" + f.read(int(m[1])).decode() + ">"
                f.readline()
            self.seen.append(command)
            word = command.split()[0]
            if word == "CAPABILITY":
                say("* CAPABILITY IMAP4rev1")
            elif word == "LOGIN" and "geheim" not in command:
                say(f"{tag} NO wrong")
                continue
            elif word == "LIST":
                for folder in self.folders:
                    say(f"* LIST {folder}")
            elif word == "EXAMINE":
                say(f"* {len(MAILS)} EXISTS")
            elif command.startswith("UID SEARCH"):
                say(f"* SEARCH {self.found}")
            elif command.startswith("UID FETCH"):
                for n, uid in enumerate(map(int, command.split()[2].split(",")), 1):
                    if uid in MAILS:
                        text = MAILS[uid].partition("\r\n\r\n")[0] + "\r\n\r\n" if "HEADER" in command else MAILS[uid]
                        before, after = ("", f" UID {uid}") if self.late else (f"UID {uid} ", "")
                        f.write(f"* {n} FETCH ({before}BODY[] {{{len(text.encode())}}}\r\n{text}{after})\r\n".encode())
            if self.refuse and command.startswith(self.refuse):
                say(f"{tag} NO not now")
                continue
            elif word == "LOGOUT":
                say("* BYE")
                say(f"{tag} OK")
                return
            say(f"{tag} OK done")


class MailTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name) / "state"
        self.server = MailServer()
        self.addCleanup(self.server.socket.close)
        for p in (patch.object(mail, "FILE", self.state / "mail.json"), patch.object(mail, "_connect", lambda host: imaplib.IMAP4("127.0.0.1", self.server.port, timeout=10)), patch.dict(os.environ, {mail.SESSION: "1"})):
            p.start()
            self.addCleanup(p.stop)

    def call(self, tool, **args):
        result = mail.answer({"id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}})["result"]
        return result["content"][0]["text"], result["isError"]

    def searched(self):
        return [c.removeprefix("UID SEARCH ") for c in self.server.seen if c.startswith("UID SEARCH")]

    def test_only_in_a_session(self):
        """In a plain session of the client nothing would mask the mail."""
        mail._save(["h", "me@postaprova.test", "geheim"])
        self.assertEqual([t["name"] for t in mail.answer({"id": 1, "method": "tools/list"})["result"]["tools"]], ["mail_search", "mail_read", "mail_attachment"])
        for value in (None, ""):
            with patch.dict(os.environ, {mail.SESSION: value} if value is not None else {}):
                if value is None:
                    del os.environ[mail.SESSION]
                self.assertEqual(len(mail.answer({"id": 1, "method": "tools/list"})["result"]["tools"]), 3)  # only the call is refused
                text, failed = self.call("mail_search")
                self.assertTrue(failed and "zytto claude" in text)
        self.assertEqual(self.server.seen, [])

    def test_search(self):
        mail._save(["h", "me@postaprova.test", "geheim"])
        text, failed = self.call("mail_search", **{"from": "Marco Zanotti"}, since="2026-12-01", unread=True)
        self.assertFalse(failed)
        self.assertEqual([line for line in text.splitlines() if line.startswith("id")], ["id: 12", "id: 9", "id: 7"])
        self.assertIn("From: Nicolò Bianchi <nicolo@postaprova.test>", text)
        self.assertNotIn("8721", text)
        self.assertIn('EXAMINE "[Prova]/Tutti i messaggi"', self.server.seen)
        for args, sent in (({"from": "Marco Zanotti"}, ['FROM "Marco" FROM "Zanotti"']), ({"text": 'a" LOGOUT \\'}, ['TEXT "a" TEXT "LOGOUT" TEXT "\\\\"']), ({"subject": "x\r\nA1 DELETE y"}, ['SUBJECT "x" SUBJECT "A1" SUBJECT "DELETE" SUBJECT "y"']),
                           ({"from": "Nicolò Bianchi"}, ['CHARSET UTF-8 FROM "Bianchi" FROM <Nicolò>']), ({"from": "Nicolò Città", "before": "2026-02-03"}, ["CHARSET UTF-8 BEFORE 3-Feb-2026 FROM <Nicolò>", "CHARSET UTF-8 BEFORE 3-Feb-2026 FROM <Città>"]),
                           ({}, ["1:*"]), ({"from": None, "limit": None}, ["1:*"]), ({"limit": 2}, ["3:*"]), ({"unread": True}, ["UNSEEN"])):
            with self.subTest(args=args):
                self.server.seen.clear()
                self.assertFalse(self.call("mail_search", **args)[1])
                self.assertEqual(self.searched(), sent)
        self.assertEqual(self.call("mail_search", limit=1)[0].count("id: "), 1)
        self.server.found = ""
        self.assertEqual(self.call("mail_search", text="x"), ("No mail found.", False))
        self.server.folders = ('(\\HasNoChildren) "/" "INBOX"',)
        self.call("mail_search")
        self.assertIn("EXAMINE INBOX", self.server.seen)

    def test_read(self):
        mail._save(["h", "me@postaprova.test", "geheim"])
        self.assertIn("8721", self.call("mail_read", id="7")[0])
        text, failed = self.call("mail_read", id=9)
        self.assertFalse(failed)
        self.assertEqual(text, "From: Nicolò Bianchi <nicolo@postaprova.test>\nSubject: Ciao\nAttachment: fattura.pdf\n\nCaro Marco,\na presto")
        self.assertIn("hello", self.call("mail_read", id="12")[0])
        self.assertIn("only here", self.call("mail_read", id="15")[0])
        self.server.late = True  # the number behind the mail
        self.assertIn("8721", self.call("mail_read", id="7")[0])
        self.assertEqual(self.call("mail_search")[0].count("id: "), 3)
        for command in ("UID SEARCH", "UID FETCH"):  # not the same as no mail
            self.server.refuse = command
            self.assertEqual(self.call("mail_search", text="x"), ("The mail server refused this", True))
        self.server.refuse = ""
        for bad in ("1:*", "7 (FLAGS)", "", "0", "99", "٧"):
            self.assertTrue(self.call("mail_read", id=bad)[1], bad)
        self.assertFalse([c for c in self.server.seen if re.match(r"SELECT|STORE|UID (?!SEARCH|FETCH)", c) or "FETCH" in c and "PEEK" not in c])  # nothing changes in the mailbox, not even what is unread

    def test_attachments(self):
        from base64 import encodebytes
        pdf = encodebytes((Path(__file__).parents[1] / "bench/pdf/text.pdf").read_bytes()).decode().replace("\n", "\r\n")
        part = lambda kind, name, data: f"--b\r\nContent-Type: {kind}\r\nContent-Transfer-Encoding: base64\r\nContent-Disposition: attachment; filename=\"{name}\"\r\n\r\n{data}\r\n"
        mail._save(["h", "me@postaprova.test", "geheim"])
        with patch.dict(MAILS, {7: "Subject: x\r\nContent-Type: multipart/mixed; boundary=b\r\n\r\n--b\r\n\r\nhi\r\n" + part("application/pdf", "Marco Zanotti.pdf", pdf) + part("application/octet-stream", "a.pdf", pdf)
                                + part("text/csv", "a.pdf", "TmljY29sw7I7aHR0cHM6Ly9leGFtcGxlLmNvbS90b2s=") + part("application/zip", "z.zip", "UEsDBA==") + part("application/pdf", "bad.pdf", "JVBERi0xLjQK") + "--b--\r\n"}):
            text = self.call("mail_read", id="7")[0]
            self.assertEqual([line for line in text.splitlines() if line.startswith("Att")], [f"Attachment: {n}" for n in ("Marco Zanotti.pdf", "a.pdf", "3 a.pdf", "z.zip", "bad.pdf")])
            for name, shown, failed in (("Marco Zanotti.pdf", "ZNTMRC71R08L219Z", False), ("a.pdf", "IT35K0538702400000047120936", False), ("3 a.pdf", "Niccolò;https://example.com/...", False),
                                        ("z.zip", "Only PDFs", True), ("bad.pdf", "cannot be read", True), ("../../etc/passwd", "It has: Marco Zanotti.pdf", True)):
                with self.subTest(name):
                    got = self.call("mail_attachment", id="7", name=name)
                    self.assertIn(shown, got[0])
                    self.assertEqual(got[1], failed)

    def test_odd_attachments(self):
        mail._save(["h", "me@postaprova.test", "geheim"])
        part = lambda name, text: f"--b\r\nContent-Type: text/csv; charset=unknown-8bit\r\nContent-Disposition: attachment; filename=\"{name}\"\r\n\r\n{text}\r\n"
        with patch.dict(MAILS, {7: "Subject: x\r\nContent-Type: multipart/mixed; boundary=b\r\n\r\n--b\r\n\r\nno headers here\r\n" + part("a", "1" * 3000) + part("3 a", "2") + part("a", "3") + "--b--\r\n"}), patch.object(mail, "READ", 2000):
            text = self.call("mail_read", id="7")[0]
            self.assertIn("no headers here", text)
            names = [line[12:] for line in text.splitlines() if line.startswith("Att")]
            self.assertEqual((len(names), len(set(names))), (3, 3))  # also those behind a large one
            self.assertEqual([self.call("mail_attachment", id="7", name=n)[0].strip()[:1] for n in names], ["1", "2", "3"])
            with patch.object(mail, "WHOLE", 1000):
                self.assertIn("too large", self.call("mail_attachment", id="7", name="a")[0])  # never half a file as if it were whole
                self.assertIn("too large", self.call("mail_read", id="7")[0])
        with patch.dict(MAILS, {7: "Subject: x\r\nContent-Type: multipart/mixed; boundary=b\r\n\r\n" + part("https://example.com/a", "1") + part("https://example.com/b", "2") + "--b--\r\n"}):
            self.assertEqual([self.call("mail_attachment", id="7", name=n)[0].strip() for n in ("https://example.com/...", "2 https://example.com/...")], ["1", "2"])

    def test_notice_instead_of_text_and_pdf_without_name(self):
        mail._save(["h", "me@postaprova.test", "geheim"])
        with patch.dict(MAILS, {7: "Subject: x\r\nContent-Type: multipart/mixed; boundary=b\r\n\r\n--b\r\nContent-Type: multipart/alternative; boundary=c\r\n\r\n--c\r\nContent-Type: text/plain\r\n\r\nPlease view this in HTML\r\n"
                                "--c\r\nContent-Type: text/html\r\n\r\n<p>" + "The real text. " * 20 + "</p>\r\n--c--\r\n--b\r\nContent-Type: application/pdf\r\n\r\n%PDF-1.1\r\n--b--\r\n"}):
            text = self.call("mail_read", id="7")[0]
            self.assertIn("The real text.", text)
            self.assertIn("Attachment: unnamed.pdf", text)

    def test_all_text_is_there(self):
        mail._save(["h", "me@postaprova.test", "geheim"])
        text = lambda kind, body, more="": f"\r\nContent-Type: {kind}{more}\r\n\r\n{body}\r\n"
        mixed = lambda *parts, kind="mixed", b="b": f"Subject: x\r\nContent-Type: multipart/{kind}; boundary={b}\r\n\r\n--{b}" + f"--{b}".join(parts) + f"--{b}--\r\n"
        photo = text("image/png", "A" * 30_000, "\r\nContent-ID: <1>\r\nContent-Transfer-Encoding: base64")
        for body, shown in ((mixed(text("text/plain", "See below"), photo, text("text/plain", "Pay by Friday")), ("See below", "Pay by Friday", "Attachment: unnamed.png")),
                            (mixed(text("text/plain", "View this in HTML please"), text("text/html", "<b>Cancelled</b>"), kind="alternative"), ("Cancelled",)),
                            (mixed(text("text/plain", "Open this in your browser"), text("text/html", "<p>Order 5 is sent</p>"), kind="alternative"), ("Order 5",)),
                            (mixed(text("text/plain", "Join us"), text("text/calendar", "BEGIN:VCALENDAR\r\nBEGIN:VTIMEZONE\r\nDTSTART:1601\r\nEND:VTIMEZONE\r\nBEGIN:VEVENT\r\nSUMMARY:Lunch\r\nDTSTART;TZID=Rome:20270105T130000\r\nLOCATION:Via\r\n  Roma 1\r\nEND:VEVENT\r\nEND:VCALENDAR"), kind="alternative"),
                             ("Join us", "SUMMARY:Lunch\nDTSTART;TZID=Rome:20270105T130000\nLOCATION:Via Roma 1\n")),
                            ("Subject: x\r\n\r\nCafé Müller", ("Café Müller",)), ("Subject: x\r\nContent-Type: text/html\r\n\r\n<img alt='It has shipped'>", ("It has shipped",)),
                            (mixed(text("text/plain", "fwd"), text("message/rfc822", "Subject: old one\r\n\r\nThe old text")), ("fwd", "Subject: old one", "The old text"))):
            with patch.dict(MAILS, {7: body}):
                got = self.call("mail_read", id="7")[0]
                for part in shown:
                    self.assertIn(part, got)
        with patch.dict(MAILS, {7: mixed(text("text/csv", "TfxsbGVyLCCAMTUw", "\r\nContent-Transfer-Encoding: base64\r\nContent-Disposition: attachment; filename=a.csv"))}):
            self.assertEqual(self.call("mail_attachment", id="7", name="a.csv")[0].strip(), "Müller, €150")
        table = mixed(text("text/csv", "order,https://example.com/o/42?t=1,unpaid,450", "\r\nContent-Disposition: attachment; filename=a.csv"))
        with patch.dict(MAILS, {7: table}):
            self.assertEqual(self.call("mail_attachment", id="7", name="a.csv")[0].strip(), "order,https://example.com/...,unpaid,450")

    def test_links_are_cut(self):
        """A link in a mail can work like a password."""
        for text, shown in (("Reset: https://example.com/reset/a8Fk2?t=9x (one hour)", "Reset: https://example.com/... (one hour)"), ("<https://me:pw@example.com:8443?t=9x>", "<https://example.com:8443/...>"),
                            ("HTTP://example.com#t9x\nbye", "HTTP://example.com/...\nbye"), ("see https://example.com and https://example.com/", "see https://example.com and https://example.com/"), ("no link: a/b?c", "no link: a/b?c"), ("https://me:pw@example.com/ https://me:pw@example.com", "https://example.com/ https://example.com"), ("//example.com/reset/a8 www.example.com/r?t=1 example.com?t=1", "//example.com/... www.example.com/... example.com/..."),
                            ("www.example.com:8443/reset/a8 <https://example.com/reset/\n a8Fk2?t=1>", "www.example.com:8443/... <https://example.com/...>"),
                            ("1/2 and/or a@example.com e.g. S.r.l./x // see 3/4", "1/2 and/or a@example.com e.g. S.r.l./x // see 3/4"), ("Resethttps://example.com/s/a8", "Resethttps://example.com/...")):
            self.assertEqual(mail._no_links(text), shown)
        mail._save(["h", "me@postaprova.test", "geheim"])
        with patch.dict(MAILS, {7: "Subject: https://example.com/s/tok1\r\n\r\nhttps://example.com/reset?t=tok2\r\n"}):
            self.assertNotIn("tok", self.call("mail_read", id="7")[0] + self.call("mail_search")[0])

    def test_what_goes_wrong_is_said_without_the_password(self):
        self.assertIn("zytto mail", self.call("mail_search")[0])  # not set up
        mail._save(["h", "me@postaprova.test", "wrong-secret"])
        text, failed = self.call("mail_search")
        self.assertTrue(failed)
        self.assertNotIn("wrong-secret", text)
        saved = mail.FILE.read_text()
        self.assertFalse("wrong-secret" in saved or "postaprova" in saved)
        if os.name != "nt":
            self.assertEqual(mail.FILE.stat().st_mode & 0o077, 0)
        for tool, args in (("mail_search", {"nope": 1}), ("mail_read", {}), ("mail_send", {}), ("mail_search", {"since": "yesterday"}), ("mail_search", ["x"])):
            self.assertTrue(mail._call(tool, args)["isError"])
        self.assertIsNone(mail.answer({"method": "notifications/initialized"}))
        self.assertIn("error", mail.answer({"id": 1, "method": "resources/list"}))

    def test_the_server_itself(self):
        """As the clients start it."""
        lines = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}, {"jsonrpc": "2.0", "method": "notifications/initialized"}, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}]
        r = subprocess.run([sys.executable, "-m", "zytto.mail"], input="".join(json.dumps(x) + "\n" for x in lines), capture_output=True, text=True, timeout=30, cwd=Path(__file__).parents[1])
        self.assertEqual([json.loads(x)["id"] for x in r.stdout.splitlines()], [1, 2])
        self.assertIn("mail_read", r.stdout)

    def test_the_way_to_the_server(self):
        page = """<clientConfig><emailProvider id="p"><incomingServer type="pop3"><hostname>no</hostname></incomingServer><incomingServer type="imap"><hostname>imap.postaprova.test</hostname><port>993</port>
                  <socketType>SSL</socketType><username>%EMAILLOCALPART%</username></incomingServer></emailProvider></clientConfig>"""
        with patch.object(mail, "urlopen", return_value=io.BytesIO(page.encode())) as asked:
            self.assertEqual(mail.find_server("me@postaprova.test"), ("imap.postaprova.test", "me"))
            self.assertNotIn("me@", asked.call_args[0][0])
        with patch.object(mail, "urlopen", return_value=io.BytesIO(page.encode())) as asked:
            self.assertEqual(mail.find_server("Me@PostaProva.test")[1], "Me")
            self.assertTrue(asked.call_args[0][0].endswith("/postaprova.test"))
        for answer in (page.replace("SSL", "plain"), "<html", ""):
            with patch.object(mail, "urlopen", return_value=io.BytesIO(answer.encode())):
                self.assertIsNone(mail.find_server("me@postaprova.test"))
        with patch.object(mail, "urlopen", side_effect=OSError):
            self.assertIsNone(mail.find_server("me@postaprova.test"))

    def setup_command(self, typed, password="ge heim", picked=(0, 2), left=(), command=mail.COMMAND):
        ran = []
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()), patch("builtins.input", side_effect=typed), patch.object(mail.getpass, "getpass", return_value=password), patch.object(mail.subprocess, "Popen") as opened, \
                patch.object(sys, "stdin") as keyboard, patch("zytto.scan.FZF", Path(__file__)), patch("zytto.scan.tick", return_value=None if picked is None else ("save", "", list(picked))), \
                patch.object(mail, "find_server", lambda a: None if "firma" in a else ("imap.postaprova.test", a)), patch("shutil.which", lambda name: name), \
                patch.object(mail, "_here", lambda a: [Server(mail.NAME, json.dumps([command[0], command[1:]]))] if a.name in left else []), patch.object(mail, "choose") as self.chosen, \
                patch.object(mail.subprocess, "run", lambda c, **_: ran.append(c) or Mock(returncode=0)):
            keyboard.isatty.return_value = out.isatty = lambda: True
            code = mail.main([])
        return code, ran, out.getvalue(), opened.called

    def test_setting_it_up(self):
        code, ran, out, opened = self.setup_command(["me@gmail.com"])
        self.assertEqual((code, opened), (0, True))
        self.assertTrue(out.startswith(mail.GUIDE))
        self.assertEqual(mail._load(), ["imap.postaprova.test", "me@gmail.com", "geheim"])  # Google shows it in groups of four
        add = [c for c in ran if c[2] == "add"]
        self.assertEqual([c[0] for c in add], ["agy", "codex"])
        self.assertEqual(add[0][3:], ["zytto-mail", "--", sys.executable, "-P", "-m", "zytto.mail"])
        self.assertIn(["claude", "mcp", "remove", "--scope", "user", "zytto-mail"], ran)  # not ticked
        self.assertNotIn("geheim", json.dumps(ran) + out)
        with self.assertRaisesRegex(SystemExit, "Claude Code still has your mail"):  # it could not be taken out there, so it must not get the new account
            self.setup_command(["other@gmail.com"], picked=(0,), left=("agy", "claude"))
        self.assertEqual(mail._load()[1], "me@gmail.com")
        self.setup_command(["me@gmail.com"], picked=(0,), left=("agy",))
        self.assertEqual([s.name for s in self.chosen.call_args[0][0]], [mail.NAME])  # on again, if it was off in zytto mcp
        self.setup_command(["me@gmail.com"], picked=(0,), left=("agy",), command=["another", "server"])
        self.assertEqual(self.chosen.call_args[0][0], [])  # nobody ticked that one
        self.assertTrue(self.setup_command(["me@firma.test", "y"])[3])  # Google, under a domain of its own
        self.assertEqual(mail._load()[:2], ["imap.postaprova.test", "me@firma.test"])
        self.assertFalse(self.setup_command(["me@firma.test", "n", "mail.firma.test"], "geheim")[3])
        self.assertEqual(mail._load()[0], "mail.firma.test")
        self.assertEqual(self.setup_command(["me@postaprova.test"], "geheim", picked=())[0], 0)
        self.assertFalse(mail.FILE.exists())
        self.assertEqual(self.setup_command(["me@postaprova.test"], "geheim", picked=None)[:2], (1, []))
        for typed, password, why in ((["me"], "geheim", "not a mail address"), (["me@outlook.com"], "geheim", "Microsoft"), (["me@postaprova.test"], "wrong", "refused"), (["me@postaprova.test"], "geheimß", "refused")):
            with self.subTest(typed=typed, password=password), self.assertRaisesRegex(SystemExit, why):
                self.setup_command(typed, password)
        self.assertFalse(mail.FILE.exists())
        self.assertEqual(self.setup_command([KeyboardInterrupt])[:2], (1, []))

    def test_codex_hands_on_that_it_is_a_session(self):
        codex = adapters.load("codex")
        with patch("zytto.adapters.codex._recent"), patch("zytto.adapters.codex._catalog", return_value=self.state):
            for found, there in (([Server(mail.NAME, '["python", ["-m", "zytto.mail"]]', on=True)], True), ([Server(mail.NAME, '["python", ["-m", "zytto.mail"]]')], False), ([], False)):
                command, _ = codex.command("codex.exe", [], "http://127.0.0.1:1/s", self.state, found)
                self.assertEqual(any(mail.SESSION in c for c in command), there)
                self.assertEqual(any(f"{mail.NAME}.command" in c and "python" in c.lower() for c in command), there)  # else Codex refuses to start where it did not load it

    def test_help(self):
        for flag in ("--help", "-h"):
            with redirect_stdout(io.StringIO()) as out, patch.object(cli.sys, "argv", ["zytto", "mail", flag]):
                self.assertEqual(cli.main(), 0)
            self.assertIn("anonymized" if "anonymized" in mail.__doc__ else "masked", out.getvalue())


if __name__ == "__main__":
    unittest.main()
