"""--zytto-code: the general rules, the files with specific ones, the languages, and that the normal mode does not change."""
import json
import re
import sys
import tempfile
import time
import unicodedata
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from bench.compare import HARD
from bench.code import built_in
from bench.through import agy_request, anonymize_request
from zytto.code import config, dictionary, files, menu, mode, rules, typos
from zytto.engine import Engine
from zytto.policy import PLACEHOLDER
from zytto.restore import restore_input
from zytto.spans import Span

FOLDER = Path(mode.__file__).parent


def engine(which=None, hide=frozenset()):
    e = Engine([], b"k" * 32)
    e.code = which or built_in(hide)
    return e


def sent(text, e=None, hide=frozenset()):
    """What the provider gets, with every placeholder cut to its name, and proof that all of it comes back."""
    e = e or engine(hide=hide)
    body = anonymize_request({"messages": [{"role": "user", "content": text}]}, e)
    out = body["messages"][0]["content"]
    assert e.restore(out) == text, (text, out)
    return PLACEHOLDER.sub(lambda m: m[0][:-9], out)


def own(folder, name, text):
    path = Path(folder, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class GeneralRules(unittest.TestCase):
    def check(self, cases, **kw):
        for text, wanted in cases.items():
            with self.subTest(text):
                self.assertEqual(sent(text, **kw), wanted)

    def test_words(self):
        self.check({"the invoice for ferretto is late": "the invoice for WORD is late", "Ferretto called": "NAME called", "Don't move it, we won’t": "Don't move it, we won’t", "name='Ferretto'then": "name='NAME'then",
                    "please ask Grant about the grant": "please ask NAME about the grant", "a word like Zürich or Łódź": "a word like NAME or NAME"})

    def test_letter_by_letter(self):
        self.check({"ask F e r r e t t o today": "ask NAME today", "m a r i o  f e r r e t t o": "NAME", "F\u00a0E\u00a0R\u00a0R\u00a0E": "NAME", "x y z": "x y z", "W A S D keys": "W A S D keys", "for i in a b c": "for i in a b c"})

    def test_a_known_word_inside_a_longer_one_stays(self):
        self.check({"open HouseOfFerretto": "open HouseOfNAME", "getFerrettoInvoice()": "getNAMEInvoice()", "src/ferretto_backup.py": "src/WORD_backup.py",
                    "class InvoiceParser": "class InvoiceParser", "MarioFerretto": "NAME"})

    def test_numbers(self):
        self.check({"222 files on port 8080": "222 files on port 8080", "row 0425 555 018 x": "row PHONE x", "customer 4821337 pays 1,250.00": "customer ID pays 1,250.00", "version 1.2": "version 1.2",
                    "(656.1KB)": "(656.1KB)", "wait 1250ms": "wait 1250ms", "scan_48213377.png": "scan_ID.png", "invoice4821337 x": "invoiceID x"})
        self.check({"22 files": "22 files", "222 files": "ID files"}, e=engine(mode.Mode(replace(built_in().rules, hide_from_digits=rules.SETTINGS["hide_from_digits"]), built_in().dictionary)))  # its file unticked

    def test_numbers_as_code_writes_them(self):
        for text in ("color: #FF5733;", "border: #a1b2c3 480px", "mask = 0xFF12", "eps = 1e-09, big = 1e400", "sleep(1250ms)"):
            with self.subTest(text):
                self.assertEqual(sent(text), text)
        self.check({"id = 0xA1B2C3D4E5": "id = ID", "ask #Ada": "ask #NAME", "part 12345678Z": "part ID"})

    def test_letters_and_digits_in_one_piece(self):
        self.check({"account FR76-2005-1234-5678": "account ID", "user sc1995 x": "user USERNAME x", "part sc1995 x": "part ID x", "use K7m!R2n@P5t#9 now": "use SECRET now", "use 'Blue%42Sky' now": "use 'SECRET' now", "plate GX471KD": "plate ID",
                    "utf8 and sha256 on x86": "utf8 and sha256 on x86", "step 2b": "step 2b"})

    def test_maths_is_no_password(self):
        for text in ("let t=x0*Width+y0%H2", "s+=0.5*Amp1*dt", "$Price2 = !isV2", "const e=x1!.Name", "Math.abs(x1-X2)*10+y*H2"):
            with self.subTest(text):
                self.assertNotIn("SECRET", sent(text))
        self.check({"password: !Pass12": "password: SECRET", "use Tulip!77river": "use SECRET"})

    def test_a_login_that_is_an_ordinary_word(self):
        self.check({"cd /home/rose/app, a rose": "cd /home/USERNAME/app, a rose", "cd /home/admin/app": "cd /home/admin/app"})

    def test_numbers_that_everybody_uses(self):
        self.check({"LIMIT = 2147483647": "LIMIT = 2147483647", "customer 48213377": "customer ID", "password: 2147483647": "password: SECRET"})

    def test_short_options_of_a_command(self):
        self.check({"tar -xzvf file": "tar -xzvf file", "ls -ltr": "ls -ltr", "run -ferretto": "run -WORD"})

    def test_letters_and_digits_that_belong_together(self):
        self.check({"'3f2b8c1a-799b-55e7-8eff-0c1d2e3f4a5b'": "'ID'", "wait 100ms-200ms or 1e-400": "wait 100ms-200ms or 1e-400"})

    def test_a_reference_is_no_password(self):
        for text in ("DB_PASSWORD=${DB_PASSWORD}", "password: <password>", "password = read(file)"):
            with self.subTest(text):
                self.assertEqual(sent(text), text)

    def test_a_row_with_a_number_after_it(self):
        self.assertNotRegex(sent("'Via dei Mulini 88'"), "Mulini|88")
        self.assertNotRegex(sent("Apri la porta della camera e la finestra: Via dei Mulini 88"), "Mulini|88")  # an Italian word there
        self.check({"Step 1": "Step 1", "Windows Server 2019": "Windows Server 2019"})

    def test_names_in_small_letters_in_data(self):
        for text in ('["fontana", "villa", "ferri"]', '{"players": {"fontana": {"nota": "ha vinto la partita"}}}', "Il cliente apre la finestra: fontana_id"):
            with self.subTest(text):
                self.assertNotIn("fontana", sent(text))

    def test_one_paragraph_does_not_show_what_another_one_hid(self):
        italian, e = "Ho lavato la fontana e poi anche il giardino.", engine()
        self.assertEqual(sent(italian), italian)
        self.assertEqual(sent("model: x-6-fontana", e), "model: x-6-WORD")
        self.assertEqual(sent(italian, e), italian.replace("fontana", "WORD"))
        self.assertIn("finestra", sent("open the finestra now please"))  # it can be no name

    def test_names_in_a_row(self):
        self.check({"Redwood Ferretto Systems": "NAME NAME NAME", "742 Ferretto Terrace, Apt": "ADDRESS, Apt", "Carol Page-Singh": "NAME NAME-NAME",
                    "Ask Giulia about GDPR": "NAME NAME about GDPR", "TODO ask Ferretto": "TODO ask NAME", "Step 1": "Step 1", "HTTP 404": "HTTP 404", "Date of Birth": "Date of Birth", "Error in Step 2": "Error in Step 2"})

    def test_names_in_a_sentence(self):
        self.check({"she works at Blue River Group today\nBlue River Group is big": "she works at NAME today\nNAME is big", "at Key Bank": "at NAME", "Wooden Table S.p.A.": "ORG", "See the U.S. version": "See the U.S. version", "he left the Bank of the West": "he left the NAME", "we run it on Microsoft Azure": "we run it on Microsoft Azure",
                    "Terms of Use": "Terms of Use", "only in TORCH_STABLE_ONLY or TORCH_TARGET_VERSION": "only in TORCH_STABLE_ONLY or TORCH_TARGET_VERSION"})

    def test_every_general_rule_can_be_switched_off(self):
        plain = mode.Mode(rules.Rules((), {}, **rules.SETTINGS), built_in().dictionary)
        self.check({"Redwood Ferretto Systems": "Redwood NAME Systems", "at Blue River Group": "at Blue River Group", "12 Wooden Table": "12 Wooden Table", "use K7m!R2n@P5t#9": "use K7m!R2n@P5t#9"}, e=engine(plain))
        some = mode.Mode(rules.Rules((), {}, **rules.SETTINGS | {"hide_from_digits": 5}), built_in().dictionary)
        self.check({"port 8080 and 48213": "port 8080 and ID"}, e=engine(some))

    def test_everything_comes_back_exactly(self):
        for text in ("", " ", "\0", "a\r\nb\tFerretto\r\n", "e\u0301 Peru\u0300gia", "NAME_1a2b3c4d and WORD_", "\\nFerretto\\tRossi", "🙂Ferretto🙂 12345🙂", "Ferretto" * 50, "ſtraße ŉ ﬁne İstanbul", "x" * 5000 + " 1" * 2000):
            sent(text)  # it checks that itself

    def test_no_text_is_slow(self):
        e = engine()
        for name, text in HARD.items() | {"signs": "a1!" * 15_000, "rows": "Green Hill of the " * 3_000, "links": "x-" * 25_000 + "1", "mails": "a.b@" * 12_000, "paragraphs": "il conto è pronto\n\n" * 3_000}.items():
            with self.subTest(name):
                began = time.process_time()
                e.code.spans(text, [], {})
                self.assertLess(time.process_time() - began, 5)


class Files(unittest.TestCase):
    def test_what_they_describe(self):
        for text, wanted in {"write to info@green-hill.test now": "write to EMAIL now", "from 10.20.30.40": "from IP", "password: sunflower.": "password: SECRET.", "dbPassword: sunflower": "dbPassword: SECRET", "DB_PASSWORD=sunflower": "DB_PASSWORD=SECRET", "the password River#Cabin, ok": "the password SECRET, ok",
                             "User Name: ross_peppers": "User Name: USERNAME", "call +1 (555) 014-2277.": "call PHONE.", "VAT 12345678903": "VAT PIVA", "GB82 WEST 1234 5698 7654 32": "IBAN",
                             "la password è girasole": "la password è SECRET", "password reset link": "password reset link", "the password was changed": "the password was changed"}.items():
            with self.subTest(text):
                self.assertEqual(sent(text), wanted)

    def test_dates_are_the_choice_of_the_user(self):
        year = time.localtime().tm_year
        for text in (f"on {year}-05-12 at 10:30", f"on 12 May {year}", f"May {year}", f"ieri 12 maggio {year} è arrivata la fattura", f"on {year}-05-12T10:30:00Z"):
            with self.subTest(text):
                self.assertEqual(sent(text), text)
                self.assertIn("WHEN", sent(text, hide={"dates"}))
                self.assertNotRegex(sent(text, hide={"dates"}), r"\d")
        self.assertEqual(sent("born 12 May 1984"), "born WHEN")  # so old that it can be a birth date
        for text in (f"12 / 05 / {year}", f"12 - 05 - {year}", f"12 /05/ {year}", f"3. 12. {year}", f"{year} / 05 / 12"):
            with self.subTest(text):
                self.assertEqual(sent(f"on {text} at", hide={"dates"}), "on WHEN at")
        self.assertEqual(sent("born 12 / 05 / 1984"), "born WHEN")
        for text in ("x = 8 - 3 - 2", "a = 100 / 2 / 5", "ports 8080 / 9090 / 2024", "size 512 / 16 / 2048"):
            with self.subTest(text):
                self.assertEqual(sent(text, hide={"dates"}), text)

    def test_found_once_hidden_everywhere(self):
        e = engine(hide={"dates"})
        year = time.localtime().tm_year
        body = {"system": f"Reply to maria@green-hill.test. Today is {year}-05-12.", "messages": [{"role": "user", "content": f"I am maria@green-hill.test, {year}-05-12"}]}
        out = anonymize_request(body, e)["system"][0]["text"]
        self.assertNotIn("green-hill", out)
        self.assertIn(f"{year}-05-12", out)  # the instructions of the client must keep the date of today

    def test_what_only_looks_like_a_date_or_an_address(self):
        for text, wanted in {"account 48-92-7731": "account PHONE", "call 06.12.24.56.78 now": "call PHONE now", "paid 06.12.24": "paid 06.12.24", "part 99/99/2026": "part ID"}.items():
            with self.subTest(text):
                self.assertEqual(sent(text), wanted)

    def test_addresses_of_network_cards(self):
        for value in ("02:1b:f4:7d:2e:a6", "02:1B:F4:7D:2E:A6", "02-1B-F4-7D-2E-A6", "02:1b:f4:7d:2e:a6:06:9e:c1:4b:7f:d2:08:00", "ff:ff:ff:ff:ff:ff:02:1b:f4:7d:2e:a6:08:00",
                      "02:1b:f4:ff:fe:7d:2e:a6", "3d:07:c2:5e:91:ab:14:f8:6c:20:d9:73:be:45:0a:e7"):
            with self.subTest(value):
                self.assertEqual(sent(f"address {value} (local)"), "address ID (local)")
                self.assertEqual(sent(f"MAC={value} port"), "MAC=ID port")

    def test_the_text_beside_a_placeholder_stays(self):
        e = engine()
        name, secret = e._tag("NAME", "Merluzzetti"), e._tag("SECRET", "Kestrel!42zz")
        got = lambda text: anonymize_request({"messages": [{"role": "user", "content": text}]}, e)["messages"][0]["content"]
        for text in (f'{{"note": "to {name}"}}', f'{{"password": "{secret}"}}', f"password={secret};", f"password={secret};echo done", "ls /;echo done"):
            with self.subTest(text):
                self.assertEqual(got(text), text)
        self.assertNotIn("Tulip", got(f"password={name}Tulip!77river"))

    def test_lines_that_end_with_a_nul(self):
        self.assertEqual(sent("USER=root\0DB_PASSWORD=summer2031!\0HOME=/root\0"), "USER=root\0DB_PASSWORD=SECRET\0HOME=/root\0")

    def test_ipv6(self):
        for value in ("fe80:0:0:0:1a2b:3cff:fe4d:5e6f", "fe80::1a2b:3c4d:5e6f:7a8b", "fd12:3456:789a::1c:2d3e", "2001:db8::53", "2001:DB8::", "fd12::53", "::1a2b:3c4d"):
            with self.subTest(value):
                self.assertEqual(sent(f"address {value} on wlan0"), "address IP on wlan0")
                self.assertEqual(sent(f"SRC={value} DST=[{value}]:443"), "SRC=IP DST=[IP]:443")
                self.assertEqual(sent(f"route {value}/64"), "route IP/64")
        for text in ("listen on ::1 and ::", "a::b2", "std::vector", "Face::Bed", "x[1::2]", "from 10:20:30 to 11:20:30"):
            with self.subTest(text):
                self.assertEqual(sent(text), text)

    def test_dates_of_server_logs(self):
        year = time.localtime().tm_year
        for text in (f"[14/Mar/{year}:18:49:09 +0100] up", f"on 14-Mar-{year} up", "12:56:52.042 up", "12:56:52,042 up"):
            with self.subTest(text):
                self.assertEqual(sent(text), text)
                self.assertNotRegex(sent(text, hide={"dates"}).replace("+0100", ""), r"\d|Mar")

    def test_lists_of_folders_and_firewall_logs(self):
        year = time.localtime().tm_year
        for text in ("drwxr-xr-x 2 root adm 4096 28 dic 11.54 log", f"drwx------ 2 root root 4096 12 ott {year} log", "lrwxrwxrwx srwxr-xr-x drwxrwxrwt+ -rwsr-xr-x",
                     "OUT= LEN=32 TOS=0x00 TTL=64 PROTO=UDP", "ROCm and systemd-journald"):
            with self.subTest(text):
                self.assertEqual(sent(text), text)
        self.assertEqual(sent("LEN=32 QUARZOLINA=0x00"), "LEN=32 WORD=0x00")  # a key, and not a name of two words
        self.assertEqual(sent("OWNER=Redwood Quarzolina"), "OWNER=NAME NAME")
        for text in ("4096 28 dic 11.54 log", "4096 dic 28 11:54 log"):
            with self.subTest(text):
                self.assertEqual(sent(text, hide={"dates"}), "4096 WHEN log")

    def test_typos_of_the_user(self):
        def got(text, e=None, *read):
            """What is sent of the message, after the AI read some texts."""
            e = e or engine(mode.load())
            results = [m for n, r in enumerate(read) for m in ({"role": "assistant", "content": [{"type": "tool_use", "id": str(n), "name": "Read", "input": {}}]},
                                                               {"role": "user", "content": [{"type": "tool_result", "tool_use_id": str(n), "content": r}]})]
            out = anonymize_request({"messages": [{"role": "user", "content": text}, *results]}, e)["messages"]
            return [PLACEHOLDER.sub(lambda m: m[0][:-9], t) for t in (out[0]["content"], *(m["content"][0]["content"] for m in out[2::2]))]
        with patch.object(config, "load", lambda: (set(), set())):
            for text, wanted in (("please puhs the brnach and chekc the improt", "please push the branch and check the import"),
                                 ("aggiugni la funzoine nel progeto con questo nome", "aggiungi la funzione nel progetto con questo nome"),
                                 ("do you see the plaeholders now", "do you see the placeholders now"),
                                 ("fix it for merluzzetti, client: puhs, in puhs.py", "fix it for WORD, client: WORD, in WORD.py"),
                                 ("run git switch devel now, then chekc it", "run git switch WORD now, then check it"),
                                 ("ok alwyas check ehre and fix the mesage", "ok always check here and fix the message"),
                                 ("teh lists, wich are teh same", "the lists, which are the same"),
                                 ("read thsi pdf and list all sensitve data", "read this pdf and list all sensitive data"),  # pdf is no command
                                 ("ok run git status and tell me waht is wrnog", "ok run git status and tell me what is wrong"),
                                 ("run docker logs devel, git switch devel", "run docker logs WORD, git switch WORD"), ("kubectl get pods -n devel", "kubectl get pods -n WORD"),
                                 ("Puhs it now. Tehn chekc the reamde", "Push it now. Then check the readme"),
                                 ("a geebnral rule, foiudn by me", "a general rule, found by me"),  # two mistakes
                                 ("write to matteo and caruso", "write to WORD and WORD"),  # no mistakes, although matto and caso are close
                                 ("open ‘annual repotr draft.md’ now", "open ‘annual WORD draft.md’ now"),
                                 ('open "docs/annual repotr draft.md" and `the puhs here`', 'open "docs/annual WORD draft.md" and `the WORD here`')):
                with self.subTest(text):
                    self.assertEqual(got(text), [wanted])
            self.assertNotIn("ab", got("see " + "ab" * 1950 + " now")[0])  # no word, and not slow
            # A file with the same text stays as it is
            self.assertEqual(got("please puhs the main one", None, "please puhs the main one"), ["please push the main one", "please WORD the main one"])
            e = engine(mode.load())
            self.assertEqual(got("please puhs it", e)[0], "please push it")
            self.assertEqual(got("please puhs it", e, "the user puhs is here")[0], "please push it")  # the same in every request
            self.assertEqual(got("now puhs it", e)[0], "now WORD it")  # a word that is hidden now is no typo
            e = engine(mode.load())
            e.hide_always({"Settembre": "PERSON"})
            self.assertNotIn("settembre", got("deploy for settembre now", e)[0])
            e = engine(mode.load())
            e.hide_always({"blue moon alicia!": "SECRET"})
            self.assertEqual(got("please check blue moon alicia! today", e), ["please check SECRET today"])
        with patch.object(config, "load", lambda: (set(), {"languages/en.txt"})):  # a right word of a list that is switched off
            self.assertNotRegex(got("git push origin main")[0], "origine|mani")

    def test_numbers_and_dates_of_a_document(self):
        """The narrow column of a PDF breaks them at the end of a line."""
        def sent(text: str) -> str:
            e = engine(mode.load())
            out = anonymize_request({"messages": [{"role": "user", "content": text}]}, e)["messages"][0]["content"]
            self.assertEqual(e.restore(out), text)
            return re.sub(r"_[0-9a-f]{8}", "", out)
        with patch.object(config, "load", lambda: ({"dates"}, set())):
            for text, wanted in (("in | `02_docs.../2031-04-\n              17_note.txt` |", "in | `02_docs.../WHEN_note.txt` |"), ("on 2031-\n  04-17 or", "on WHEN or"), ("in feb\n     2031, 3 April \n 2031 or", "in WHEN, WHEN or"),
                                 ("from 16/09 to 30/01, 09/2031", "from WHEN to WHEN, WHEN"), ("in feb 2031, giu–ott 2031, 2029–2036", "in WHEN, WHEN, WHEN"), ("set 2031 6707", "set ID")):
                with self.subTest(text):
                    self.assertEqual(sent(text), wanted)
            for text in ("10/12 passed, 12/12 ok", "3/4 of 16/9, 24/7"):
                with self.subTest(text):
                    self.assertEqual(sent(text), text)
        with patch.object(config, "load", lambda: (set(), set())):
            for text, wanted in (("on 2031-04-\n   17 or", "on 2031-04-\n   17 or"), ("in feb\n   2031, born feb\n   1984", "in feb\n   2031, born WHEN"), ("total\n2048 bytes", "total\n2048 bytes"), ("no 37-\n      418206 is", "no ID is"), ("S/N 48-002917-0", "S/N ID"),
                                 ("n. 4127/31, cod. 3308", "n. ID, cod. ID"), ("born Feb 1984, 09/1984", "born WHEN, WHEN"), ("Tel. 02/2031 4567", "Tel. ID"),
                                 ("ref. 4821 5678", "ref. ID"), ("Tel. 02/2031\u00a04567", "Tel. ID"), ("S/N 4821-XK-57", "S/N ID"), ("ref. 4821-\n    5678", "ref. ID"), ("101-\n102-\n103-\n104:", "101-\n102-\n103-\n104:"), ("line n. 12, no. 404", "line n. 12, no. 404")):
                with self.subTest(text):
                    self.assertEqual(sent(text), wanted)

    def test_streets_postcodes_and_the_rest_of_a_log(self):
        for text, wanted in (("line1: 318 Hollow Birch Terrace, Apt 7C, ok", "line1: ADDRESS, ok"), ("at 44 Sample Street.", "at ADDRESS"), ("?zip=60614&x=1", "?zip=ADDRESS&x=1"),
                             ('"postal_code":"40121"', '"postal_code":"ADDRESS"'), ("postcode='EC1A 9ZZ'", "postcode='ADDRESS'"), ("mail=rosa.verdi%40example.test;", "mail=EMAIL;"),
                             ("from client-192-0-2-7.net.example.test", "from client-IP.net.example.test"), ('"security_answer":"Biscuit"', '"security_answer":"SECRET"'),
                             ("card **** **** **** 7319 ok", "card **** **** **** CARD ok"), ('"exp":"09/2031"', '"exp":"CARD"')):
            with self.subTest(text):
                self.assertEqual(sent(text), wanted)
        for text, wanted in (("to rosa [dot] verdi [at] example [dot] test, ok", "to EMAIL, ok"), ("write rosa.verdi (at) example.test", "write EMAIL"),
                             ("me: r o s a . v e r d i (at) e x a m p l e . t e s t or", "me: EMAIL or"), ("phone=%2B39%2002%205550%201234&a=1", "phone=PHONE&a=1"),
                             ("in Via del Mercato 118, ok", "in ADDRESS, ok"), ("Piazza Santa Croce, 3/B", "ADDRESS"), ("at PO Box 731", "at ADDRESS"),
                             ('"V5K 0A1"', '"ADDRESS"'), ("postcode=EC1A%209ZZ", "postcode=ADDRESS"), ('"last4":"7319"', '"last4":"CARD"'), ('"cap": "40121"', '"cap": "ADDRESS"'),
                             ("no. 529.982.247-25,", "no. ID,"), ("curl -u root:Autumn!v1.2 x", "curl -u root:SECRET x"), ("GET /networks/10.0.0.0/8", "GET /networks/IP/8")):
            with self.subTest(text):
                self.assertEqual(sent(text), wanted)
        for text in ("Chrome/131.0.0.0 Safari", "version v2.34.1.0 is out", "code=ERR_40412", "look at (at) the end", "sent via HTTP 2", "array[at] = 3.5", "const cap = 1024; delay(1024);", "post: 8080",
                     "open file.zip: 4096 bytes", "exp = 10/2", "in 3 steps", "range 1-2-3-4", "**** note", "x = a*****b", "2 Big Tests"):
            with self.subTest(text):
                self.assertEqual(sent(text), text)

    def test_uuids_are_hidden_whole(self):
        for value in ("3f9c2a7e-5b1d-4e86-9a0c-7d24b8e1f653", "abcdefab-cdef-4abc-9def-abcdefabcdef"):  # the second has hardly any digits
            with self.subTest(value):
                self.assertEqual(sent(f"session {value} started"), "session ID started")
                self.assertEqual(sent(f"open session-{value}.json"), "open session-ID.json")
        empty = "-".join(("0" * 8, "0" * 4, "0" * 4, "0" * 4, "0" * 12))
        self.assertNotIn("0000-0000", sent(f"id {empty}").replace(empty, ""))

    def test_dates_in_file_names_and_system_logs(self):
        year = time.localtime().tm_year
        for text in (f"session-{year}-03-14T09-21-33.json", "dic 14 09:21:33 host", "dic  4 09:21:33 host", "Dec  4 09:21:33 host", f"il 14 dic {year}"):
            with self.subTest(text):
                self.assertEqual(sent(text), text)
                self.assertNotRegex(sent(text, hide={"dates"}), r"\d|dic|Dec")
        self.assertEqual(sent("set 10 as the limit", hide={"dates"}), "set 10 as the limit")

    def test_an_ordinary_word_as_a_password_is_hidden_only_there(self):
        self.assertEqual(sent("password: window\nid: window"), "password: SECRET\nid: window")
        e = engine()
        sent("the password is Ferretto77", e)
        self.assertNotIn("Ferretto77", sent("log in with Ferretto77", e))

    def test_paths_and_line_breaks_in_code(self):
        self.assertEqual(sent(r"open C:\Users\ferretto\file.txt"), r"open C:\Users\USERNAME\file.txt")
        self.assertEqual(sent(r'{"a": "x\nFerretto\tthe end"}'), r'{"a": "x\nNAME\tthe end"}')

    def test_names_as_keys(self):
        e = engine()
        body = {"messages": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "X", "input": {"Mario Ferretto": 10, "file_path": "a"}}]}]}
        out = json.dumps(anonymize_request(body, e))
        self.assertNotIn("Ferretto", out)
        self.assertIn('"file_path"', out)

    def test_words_of_the_user_are_names_too(self):
        with tempfile.TemporaryDirectory() as d:
            f = rules._read("a", own(d, "a.toml", 'names_in_a_row = true\n[[rule]]\nname = "CLIENT"\nwords = ["Acme"]\n'))
        m = mode.Mode(rules.combine([f]), built_in().dictionary)
        self.assertEqual(sorted(s.label for s in m.spans("Redwood Acme Systems", [], {})), ["CLIENT", "NAME", "NAME"])

    def test_words_of_the_user_inside_names_of_code(self):
        with tempfile.TemporaryDirectory() as d:
            f = rules._read("a", own(d, "a.toml", '[[rule]]\nname = "CLIENT"\nwords = ["bluebird"]\n'))
        m = mode.Mode(rules.combine([f]), built_in().dictionary)
        for text, found in {"class BluebirdClient": "Bluebird", "getBluebird()": "Bluebird", "bluebird_limit": "bluebird", "BLUEBIRD_URL": "BLUEBIRD", "bluebirds": ""}.items():
            with self.subTest(text):
                self.assertEqual("".join(text[s.start:s.end] for s in m.spans(text, [], {}) if s.label == "CLIENT"), found)

    def test_a_known_name_inside_an_email(self):
        e = engine()
        e.hide_always({"Ferretto": "PERSON"})
        self.assertEqual(sent("mail to Anna.Ferretto@green-hill.test (Ferretto)", e), "mail to EMAIL (PERSON)")

    def test_files_of_the_user(self):
        with tempfile.TemporaryDirectory() as d:
            own(d, "patterns/a.toml", '[[rule]]\nname = "CLIENT"\nwords = ["Blue River", "Acme"]\n[[rule]]\nname = "TICKET"\npattern = \'TK-\\d+\'\nchoice = "tickets"\n[[rule]]\nname = "BADGE"\ndigits = [5, 6]\n')
            found = [rules._read(key, path) for key, path in files.find("patterns", ".toml", [Path(d)])]
            self.assertEqual([f.error for f in found], [""])
            self.assertEqual(rules.choices(found), {"tickets": "tickets"})
            with patch("zytto.policy.LABELS", ["CLIENT"]):
                for hide, ticket in ((set(), "TK-77"), ({"tickets"}, "TICKET")):
                    m = mode.Mode(rules.combine(found), built_in().dictionary, hide)
                    text = "blue  river and Acme, TK-77, 48213"
                    spans = sorted(m.spans(text, [], {}), key=lambda s: s.start)
                    self.assertEqual([s.label for s in spans], ["CLIENT", "CLIENT", *(["TICKET"] if hide else []), "BADGE"])

    def test_a_mistake_is_never_left_out_silently(self):
        for text in ("[[rule]]\nname = 'x'\ndigits = 3", "[[rule]]\nname = 'AB'", "[[rule]]\nname = 'AB'\npattern = '('", "[[rule]]\nname = 'AB'\npattern = 'a*'", "[[rule]]\nname = 'AB'\nwords = []",
                     "[[rule]]\nname = 'AB'\ndigits = 3\nwords = ['a']", "hide_from_digits = 0", "hide_from_digits = true", "names_in_a_row = 1", "unknown = 1", "[[rule]]\nname = 'AB'\ndigits = 3\nother = 1", "not toml"):
            with self.subTest(text), tempfile.TemporaryDirectory() as d:
                f = rules._read("patterns/own/a.toml", own(d, "a.toml", text))
                self.assertTrue(f.error)
                with self.assertRaises(SystemExit) as e:
                    files.used([f], set())
                self.assertIn("zytto config", str(e.exception))
                self.assertEqual(files.used([f], {"patterns/own/a.toml"}), [])  # the user can go on without it
        for text in ("green-hill", "12345*", "a_b"):
            with tempfile.TemporaryDirectory() as d:
                self.assertTrue(dictionary._read("x", own(d, "a.txt", text)).error, text)

    def test_the_files_of_zytto_are_right(self):
        for f in (*rules.files(), *dictionary.files(), *typos.files()):
            self.assertEqual(f.error, "", f.key)
        names = rules.names()
        self.assertTrue(all(PLACEHOLDER.fullmatch(f"{name}_1a2b3c4d") for name in names), names)

    def test_nothing_specific_in_the_code(self):
        """Lists of streets, companies, titles and kinds of numbers belong in the text files."""
        for path in FOLDER.glob("*.py"):
            code = re.sub(r'""".*?"""|#.*', "", path.read_text(encoding="utf-8"), flags=re.S)
            self.assertNotRegex(code, r"(?i)\b(?:street|avenue|piazza|gmbh|ltd|piva|iban|january|gennaio|password|email|phone)\b", path.name)


class Languages(unittest.TestCase):
    TEXT = "Il contratto di locazione è stato firmato ieri mattina dal nuovo inquilino."

    def test_a_paragraph_is_read_in_its_language(self):
        self.assertEqual(sent(self.TEXT), self.TEXT)
        self.assertEqual(sent(self.TEXT + "\n\nPlease send the signed contract to the office today."), self.TEXT + "\n\nPlease send the signed contract to the office today.")

    def test_a_name_that_is_a_word_there(self):
        self.assertEqual(sent("Ho parlato con Fontana della fontana in giardino."), "Ho parlato con NAME della fontana in giardino.")
        self.assertIn("NAME", sent("Please ask Fontana to send the contract today."))
        self.assertIn("WORD", sent("Please ask fontana to send the contract to the office today."))  # English: the Italian words do not count

    def test_names_and_technical_words_say_nothing_about_the_language(self):
        self.assertIsNone(built_in().dictionary.language("Conti, Villa, Ferri, Fontana"))
        text = "Il server di staging usa docker e il deploy parte da github"
        self.assertEqual(sent(text), text)

    def test_accents_in_two_characters(self):
        text = unicodedata.normalize("NFD", "il contratto è pronto perché la casa è libera")
        self.assertEqual(sent(text), text)

    def test_too_short_to_say(self):
        self.assertEqual(sent("fontana"), "WORD")  # what can be a name is rather hidden
        self.assertEqual(sent("contratto"), "contratto")
        self.assertEqual(sent(self.TEXT + "\n\nContratto"), self.TEXT + "\n\nContratto")  # the text around it says it

    def test_without_the_language(self):
        only = dictionary.Dictionary([f for f in dictionary.files() if f.language != "it"])
        self.assertEqual(only.languages, {})
        self.assertNotIn("contratto", sent(self.TEXT, engine(mode.Mode(built_in().rules, only))))

    def test_the_files_of_the_user_decide_first(self):
        mine, theirs = dictionary.File("whitelist/own/a.txt", Path("a"), names=frozenset({"spring"})), dictionary.File("whitelist/b.txt", Path("b"), plain=frozenset({"spring"}))
        self.assertFalse(dictionary.Dictionary([mine, theirs]).base.readable("Spring"))
        self.assertTrue(dictionary.Dictionary([theirs]).base.readable("Spring"))

    def test_a_whitelist_wins_over_a_mark(self):
        with tempfile.TemporaryDirectory() as d:
            en = dictionary._read("languages/en.txt", own(d, "en.txt", "grant* rose* house"))
            mine = dictionary._read("whitelist/own/a.txt", own(d, "a.txt", "Grant  # a comment\nacme jenkins*"))
            base = dictionary.Dictionary([mine, en]).base
        self.assertEqual([base.readable(w) for w in ("Grant", "Rose", "rose", "ACME", "Jenkins", "jenkins", "x", "other")], [True, False, True, True, False, True, True, False])


class Menu(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name)

    def choose(self, folder, code=0, picked=None):
        """What is chosen, and what was under the cursor."""
        def fzf(command, **kw):
            self.first = next(int(a[-2]) for a in command if a.startswith("--bind=start"))
            return Mock(returncode=code, stdout=f"{picked}\t...".encode())
        with patch.object(menu.subprocess, "run", fzf), patch("zytto.scan.FZF", Path(sys.executable)):
            return menu.choose(self.state / folder, self.state), self.first

    def test_the_last_choice_counts_only_in_its_folder(self):
        self.assertEqual(self.choose("coding", picked="--zytto-code"), ("--zytto-code", 1))
        self.assertEqual(self.choose("coding", 130), (None, 2))  # Esc starts nothing, and changes nothing
        self.assertEqual(self.choose("contracts", picked="--zytto-ai"), ("--zytto-ai", 1))
        self.assertEqual(self.choose("coding", picked="--zytto-ai"), ("--zytto-ai", 2))
        self.assertEqual(self.choose("coding", 130)[1], 1)
        self.assertNotIn("coding", (self.state / "modes.json").read_text())  # it may be called like a client

    def test_a_damaged_file_and_a_menu_that_fails(self):
        for text in ("{", "[]", '{"a": 3}'):
            (self.state / "modes.json").write_text(text)
            self.assertEqual(self.choose("coding", picked="--zytto-code"), ("--zytto-code", 1))
        with patch.object(Path, "write_text", side_effect=PermissionError):  # a full disk is no reason not to start
            self.assertEqual(self.choose("coding", picked="--zytto-code")[0], "--zytto-code")
        for code, picked in ((2, ""), (0, ""), (0, "--other")):
            with self.assertRaisesRegex(SystemExit, "--zytto-ai, --zytto-code"):
                self.choose("coding", code, picked)

    def test_an_option_or_nobody_at_the_keyboard_needs_no_menu(self):
        from zytto import adapters, cli
        def started(*argv, tty=True):
            with patch("zytto.mcp.ask") as servers, patch.object(cli, "STATE", self.state), patch.object(cli, "session", lambda a, b, rest, options, *_: self.options.append(options) or 0), patch.object(cli, "program"), \
                    patch.object(cli.system, "window_problem", return_value=None), patch.object(menu, "choose", return_value=self.answer) as asked, patch.object(cli.sys, "argv", ["zytto", *argv]), \
                    patch("sys.stdin.isatty", return_value=tty), patch("sys.stdout.isatty", return_value=True), patch("sys.stderr.isatty", return_value=True), patch.object(adapters.Adapter, "check"), \
                    patch.object(adapters.load(argv[0]).__class__, "check"), patch.object(cli, "say"):
                code = cli.main()
                self.assertEqual(servers.called, tty and code == 0 and adapters.load(argv[0]).opens([a for a in argv[1:] if not a.startswith("--zytto")]))
                return code, asked.called
        self.options, self.answer = [], "--zytto-code"
        for name in adapters.names():
            self.assertEqual(started(name), (0, True))
            self.assertEqual(self.options.pop(), {"--zytto-code"})
            self.assertEqual(started(name, tty=False), (0, False))
            self.assertEqual(self.options.pop(), set())
        for argv in (["claude", "-p", "hi"], ["claude", "mcp", "list"], ["codex", "exec", "hi"], ["agy", "--print=hi"], ["claude", "--zytto-code"], ["claude", "--zytto-ai"], ["claude", "--zytto-max"], ["claude", "--zytto-strict"], ["claude", "--zytto-images"], ["claude", "--zytto-scan"], ["codex", "-m", "o9", "exec", "hi"]):
            with self.subTest(argv):
                self.assertEqual(started(*argv), (0, False))
        for argv in (["claude", "--model", "doctor"], ["claude", "fix the update"], ["codex", "-m", "review"], ["agy", "--agent", "models"], ["claude", "--continue"]):  # a value is no command
            with self.subTest(argv):
                self.assertEqual(started(*argv), (0, True))
        self.assertEqual([adapters.load("codex").folder(a) for a in ([], ["-C", "/x"], ["--cd=/x"])], [Path.cwd(), *[Path.cwd() / "/x"] * 2])
        self.options, self.answer = [], None
        self.assertEqual((started("claude"), self.options), ((1, True), []))  # Esc

    def test_the_numbers_are_those_of_the_readme(self):
        """bench.code --write puts both there."""
        table = (FOLDER.parent.parent / "README.md").read_text(encoding="utf-8")
        def shares(name):
            return re.search(rf"<b>{name}.*?</b></td>" + r'<td align="center">\S ([\d.]+)%</td>' * 3 + "</tr>", table).groups()

        def row(name):
            return [f"{int(float(x))}%" for x in shares(name)]
        (_, code, most), (ai_docs, code_docs, most_docs) = row("Client names in source code"), row("Documents and mails")
        self.assertEqual(re.findall(r"\d+%", menu.MODES["--zytto-ai"]), [ai_docs])
        self.assertEqual(re.findall(r"\d+%", menu.MODES["--zytto-code"]), [code, code_docs])
        self.assertEqual(re.findall(r"\d+%", menu.MODES["--zytto-max"]), [most_docs, most])
        self.assertTrue(all(float(x) < 75 for x in shares("Client names like normal words")))
        self.assertLess(max(len(line) for text in (*menu.MODES.values(), menu.HEADER) for line in text.split("\n")), 74)  # a small terminal


class Config(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name, "zytto", "config.json")
        for p in (patch.object(config, "FILE", self.file), patch("sys.stdin.isatty", return_value=True), patch("sys.stdout.isatty", return_value=True), patch("zytto.scan.FZF", Path(sys.executable)), patch("builtins.print")):
            p.start()
            self.addCleanup(p.stop)

    def test_every_file_is_listed_and_ticked_at_first(self):
        rows = config.rows()
        self.assertEqual({key for kind, key, *_ in rows if kind == "file"}, {f.key for f in (*rules.files(), *dictionary.files(), *typos.files())})
        self.assertTrue(all(on == (kind == "file") for kind, _, on, _ in rows))
        built = {str(p.relative_to(FOLDER)).replace("\\", "/") for folder, ending in (("patterns", "toml"), ("languages", "txt"), ("typos", "txt"), ("programming", "txt"), ("whitelist", "txt")) for p in (FOLDER / folder).glob(f"*.{ending}")}
        self.assertLessEqual(built, {row[1] for row in rows})

    def test_untick_and_tick(self):
        rows = config.rows()
        leave = [n for n, row in enumerate(rows) if row[1] not in ("patterns/2-internet.toml", "languages/it.txt")]  # the dates are ticked too
        with patch("zytto.scan.tick", return_value=("save", "", leave)):
            self.assertEqual(config.main([]), 0)
        self.assertEqual(config.load(), ({"dates"}, {"patterns/2-internet.toml", "languages/it.txt"}))
        m = mode.load()
        self.assertEqual((m.hide, "EMAIL" in {r.name for r in m.rules.rules}, "it" in m.dictionary.languages), ({"dates"}, False, False))
        with patch("zytto.scan.tick", return_value=None):
            config.main([])
        self.assertEqual(config.load()[0], {"dates"})  # Esc changes nothing

    def test_a_damaged_file_stops(self):
        self.file.parent.mkdir()
        for text in ("{", "[]", '{"hide": 3}'):
            self.file.write_text(text)
            with self.assertRaises(SystemExit):
                config.load()

    def test_clear_keeps_the_choices(self):
        from zytto import STATE
        self.assertFalse(Path(config.__dict__["DATA"], "zytto", "config.json").is_relative_to(STATE))


class BothModes(unittest.TestCase):
    TEXT = "The invoice for ferretto, 48213"

    def test_the_normal_mode_does_not_change(self):
        e = Engine([], b"k" * 32)
        self.assertIsNone(e.code)
        self.assertEqual(anonymize_request({"messages": [{"role": "user", "content": self.TEXT}]}, e)["messages"][0]["content"], self.TEXT)

    def test_an_ordinary_word_in_a_name_stays_readable_elsewhere(self):
        """The AI took "Conti user" for a person. Every "user" was hidden then, also in the field user_id, and the provider refused the request."""
        class Finds:
            def detect(self, text):
                return [Span(m.start(), m.end(), "PERSON", "model", .99) for m in re.finditer("Conti user|Verdi mail|(?<=tell the )user", text)]
        for picked in ({}, {"Mario User": "PERSON"}):
            with self.subTest(picked=picked):
                e = Engine([Finds()], b"k" * 32)
                e.code, e.strict = engine().code, True
                e.hide_always(picked)
                body = {"system": "Help the user with mail.", "metadata": {"user_id": "abc"}, "messages": [
                    {"role": "user", "content": "look, then tell the user"}, {"role": "assistant", "content": [{"type": "tool_use", "id": "toolu_1", "name": "Read", "input": {"file_path": "a.txt"}}]},
                    {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "Conti user, Mario User, Verdi mail"}]}]}
                out = anonymize_request(body, e)
                self.assertEqual((list(out["metadata"]), out["system"][0]["text"]), (["user_id"], "Help the user with mail."))
                self.assertIn("look, then tell the user", json.dumps(out["messages"]))
                self.assertNotRegex(json.dumps(out["messages"]), "Conti|Mario|Verdi")
                self.assertLessEqual({"conti", "verdi"}, e.chosen.keys())

    def test_the_instructions_of_the_client_stay(self):
        e = engine()
        body = {"system": "Use the frobnicate tool 12345.", "messages": [{"role": "user", "content": self.TEXT}], "tools": [{"name": "frobnicate", "description": "Frobnicate it", "input_schema": {"type": "object"}}]}
        out = anonymize_request(body, e)
        self.assertIn("Use the frobnicate tool 12345.", out["system"][0]["text"])
        self.assertEqual(out["tools"][0]["description"], "Frobnicate it")
        self.assertNotIn("ferretto", json.dumps(out["messages"]))

    def test_a_system_message_in_the_conversation_is_conversation(self):
        """The client quotes files of the user there. But the AI needs today's date and the names of tools."""
        today = time.strftime("%Y-%m-%d")
        text = f"notes.md changed: Quillmarsh is closed, 14.03.2031.\nToday's date is {today}.\nTools:\nWebFetch\nmcp__quillmail__find"
        for content in (text, [{"type": "text", "text": text}]):
            with self.subTest(type(content).__name__):
                e = engine(hide={"dates"})
                body = {"system": "Use the Quibblex tool.", "messages": [{"role": "user", "content": "hi"}, {"role": "system", "content": content}]}
                out = anonymize_request(body, e)
                got = out["messages"][1]["content"]
                got = got if isinstance(got, str) else got[0]["text"]
                self.assertNotRegex(got, "(?i)quillmarsh|quillmail|2031")
                self.assertIn(f"Today's date is {today}.", got)
                self.assertIn("WebFetch", got)
                self.assertEqual(e.restore(got), text)
                self.assertIn("Quibblex", out["system"][0]["text"])
                name = got.split()[-1]
                self.assertEqual(restore_input(e, "ToolSearch", {"query": f"select:{name}"})["query"], "select:mcp__quillmail__find")
                self.assertEqual(restore_input(e, "WebFetch", {"url": name})["url"], name)

    def test_the_rest_of_zytto_uses_only_the_front_door(self):
        """zytto/code can be removed: see its README.md."""
        users = set()
        for path in FOLDER.parent.rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            if FOLDER in path.parents:
                continue
            self.assertNotRegex(text, r"from \.+code[. ]", path)
            if re.search(r"import .*\bcode\b|\.code\b", text):
                users.add(str(path.relative_to(FOLDER.parent)).replace("\\", "/"))
        self.assertEqual(users, {"cli.py", "collect.py", "engine.py", "policy.py", "typed.py", "formats/__init__.py"})

    def test_passwords_are_found_as_in_the_normal_mode(self):
        for text in ("password: bQENtPvFL!%BDs", "the gate code is 4821", "DATABASE_URL=postgres://app:Tulip77river@db/x"):
            with self.subTest(text):
                self.assertIn("SECRET", sent(text))

    def test_every_client_can_use_it_but_not_every_option(self):
        from zytto import adapters, cli
        for name in adapters.names():
            cli.check_options({"--zytto-code", "--no-review"}, adapters.load(name))
            for option in ("--zytto-strict", "--zytto-images"):
                with self.subTest(name=name, option=option), self.assertRaises(SystemExit):
                    cli.check_options({"--zytto-code", option}, adapters.load(name))

    def test_both_together(self):
        """--zytto-max: what the AI finds, what no dictionary has, and every date."""
        class Models:
            def detect(self, text):
                return [Span(m.start(), m.end(), label, "gliner", .9) for v, label in (("Oak Harbor Partners", "ORG"), ("Rose Banks", "PERSON"), ("Reading", "CITY")) for m in re.finditer(v, text)]
        def both():
            e = Engine([Models()], b"k" * 32)
            e.code, e.strict = built_in(frozenset(["dates"])), True
            return e
        text = "Rose Banks of Oak Harbor Partners met Ferretto in Reading on 12 March 2031, order 4821"
        for role in ("prompt", "file"):
            e = both()
            content = text if role == "prompt" else [{"type": "tool_result", "tool_use_id": "a", "content": text}]
            out = anonymize_request({"system": "You are in /srv/project. Today is 2031-03-12.", "messages": [{"role": "user", "content": content}]}, e)
            got = out["messages"][0]["content"]
            got = got if isinstance(got, str) else got[0]["content"] if isinstance(got[0]["content"], str) else got[0]["content"][0]["text"]
            with self.subTest(role):
                self.assertEqual(e.restore(got), text)
                self.assertNotRegex(got, "Rose|Banks|Oak|Harbor|Ferretto|March|2031" + ("|Reading" if role == "file" else ""))
                self.assertIn("order 4821", got)
                self.assertIn("2031-03-12", json.dumps(out["system"]))  # the client may still say what day it is
                code = "class OakHarborPartnersClient: oak_harbor_partners = 1"  # learned from the text, for the rest of the session
                self.assertNotRegex(sent(code, e), "(?i)oak|harbor")

    def test_together_they_hide_what_each_hides_alone(self):
        """A finding of the AI can end in the middle of a date or a number."""
        which = built_in(frozenset(["dates"]))
        for text in ("visit on 14/02/2031 with Ferretto", "IBAN IT60X0542811101000000123456, order 4821567", "api_prod_7WaR4pKmXj and m.bellandi@example.com", "/home/ferretto/oak_harbor/getFerrettoInvoice.py"):
            alone = {i for s in which.spans(text, [], {}) for i in range(s.start, s.end)}
            for start in range(0, len(text) - 6, 3):
                for label in ("PERSON", "SECRET"):
                    found = Span(start, start + 6, label, "gliner", .9)
                    out = sorted(which.with_models(text, [found], {}), key=lambda s: s.start)
                    with self.subTest(text[start:start + 6], label=label):
                        self.assertLessEqual(alone | set(range(start, start + 6)), {i for s in out for i in range(s.start, s.end)})
                        self.assertTrue(all(a.end <= b.start for a, b in zip(out, out[1:])))

    def test_max_hides_names_of_files_in_the_instructions_too(self):
        e = Engine([Mock(spec=["detect"])], b"k" * 32)
        e.code, text = built_in(), "Files: Ferretto_Visentin.pdf"
        self.assertEqual({(s.start, s.end) for s in engine().in_file_names(text)} - {(s.start, s.end) for s in e.in_file_names(text)}, set())
        self.assertTrue(engine().in_file_names(text))

    def test_max_hides_whole_paths_like_the_normal_mode(self):
        e = Engine([Mock(spec=["detect"], detect=lambda text: [])], b"k" * 32)
        e.code = built_in()
        self.assertNotIn("bluebird", sent("open /srv/bluebird/report/summary.txt", e))
        self.assertIn("bluebird", sent("open /srv/bluebird/report/summary.txt"))  # each word of a path is judged alone there

    def test_max_hides_the_rest_of_a_link(self):
        """The dictionaries hide the host, after the models had nothing to say."""
        e = Engine([Mock(spec=["detect"], detect=lambda text: [])], b"k" * 32)
        e.code = built_in()
        for text, out in (("https://www.orbelloni.test/campagna/it/x9?utm_source=news|grep x", "https://www.ID/ID|grep x"),
                          ("https://orbelloni.test/reset?token=9f8a7b6c5d4e3f2a&lang=it", "https://ID/ID=SECRET&ID"),
                          ("https://github.com/pallets/flask/pull/12", "https://github.com/pallets/flask/pull/12")):
            with self.subTest(text):
                self.assertEqual(sent(text, e), out)

    def test_a_session_with_both(self):
        from zytto import cli
        e = Engine([Mock()], b"k" * 32)
        with patch.object(cli, "say"), patch("zytto.scan.load", return_value={"hide": {}, "skip": []}), patch.object(e, "anonymize_many"), patch("zytto.scan.asker", side_effect=AssertionError):
            self.assertTrue(cli.prepare(e, b"", {"--zytto-max"}, [], {}))
        self.assertEqual((e.strict, "dates" in e.code.hide), (True, True))
        for wrong in ({"--zytto-ai"}, {"--zytto-code"}, {"--zytto-strict"}, {"--zytto-images"}):
            with self.subTest(wrong), self.assertRaises(SystemExit):
                cli.check_options({"--zytto-max", "--no-review"} | wrong, Mock())

    def test_an_instruction_that_comes_back_in_the_conversation(self):
        e = engine()
        for said in ("hello", self.TEXT):
            out = anonymize_request({"system": self.TEXT, "messages": [{"role": "user", "content": said}]}, e)
        self.assertNotIn("ferretto", out["messages"][0]["content"])

    def test_what_the_user_types_reaches_a_search(self):
        e = engine()
        e.receives = frozenset({"mail"})
        anonymize_request({"messages": [{"role": "user", "content": "find the mail from Ferretto"}]}, e)
        tag = e.by_value["Ferretto"]
        self.assertEqual(restore_input(e, "mcp__mail__search", {"query": tag})["query"], "Ferretto")
        self.assertEqual(restore_input(e, "mcp__other__search", {"query": tag})["query"], tag)

    def test_an_edit_finds_the_real_text(self):
        e = engine()
        anonymize_request({"messages": [{"role": "user", "content": "class HouseOfFerretto(Base): id = 4821337"}]}, e)
        old = f"class HouseOf{e.by_value['Ferretto']}(Base): id = {e.by_value['4821337']}"
        self.assertEqual(restore_input(e, "Edit", {"file_path": "/a.py", "old_string": old, "new_string": "x"})["old_string"], "class HouseOfFerretto(Base): id = 4821337")


if __name__ == "__main__":
    unittest.main()
