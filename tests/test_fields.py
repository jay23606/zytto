"""Values named by a column or a key, and what stands beside a finding."""
import unittest

from bench.public import replaced
from bench.sessions import make
from bench.through import agy_request, anonymize_request
from zytto import fields, rules
from zytto.engine import Engine
from zytto.policy import filter_spans
from zytto.privacy import also
from zytto.spans import Span


def found(text):
    return {(s.label, text[s.start:s.end]) for s in fields.detect(text)}


def sent(engine, text):
    return anonymize_request({"messages": [{"role": "user", "content": text}]}, engine)["messages"][0]["content"]


def ruled(text, label=None):
    return {text[s.start:s.end] for s in rules.detect(text) if label in (None, s.label)}


class Columns(unittest.TestCase):
    def test_csv(self):
        for sep in ",;\t":
            text = sep.join(["id", "nome", "cognome", "data_nascita", "citta"]) + "\n" + sep.join(["9236", "Sean", "Davies", "1950-09-19", "Lecco"]) + "\n" + sep.join(["9237", "Ada", '"Dal Pra"', "03/02/1961", "Pisa"])
            want = {("PERSON", "Sean"), ("PERSON", "Davies"), ("BIRTHDATE", "1950-09-19"), ("PERSON", "Ada"), ("PERSON", "Dal Pra"), ("BIRTHDATE", "03/02/1961")}
            self.assertEqual(found(text), want)
            read = "\n".join(f"{i:>6}\t{line}" for i, line in enumerate(text.split("\n"), 1))
            self.assertEqual(found(read), want, "with the line numbers of Read")
            self.assertEqual(found("\n".join("+" + line for line in text.split("\n"))), want, "in a diff")

    def test_a_quoted_cell_may_hold_the_separator(self):
        self.assertEqual(found('first_name,address,dob\nAnna,"3, Rose Lane",1980-01-02'), {("PERSON", "Anna"), ("ADDRESS", "3, Rose Lane"), ("BIRTHDATE", "1980-01-02")})

    def test_psql_and_markdown(self):
        for rule in (" ------+----------------+-----------", "|---|---|---|"):
            bar = "|" if rule[0] == "|" else ""
            self.assertIn(("PERSON", "Ornella Brivio"), found(f"{bar} id | full_name | phone {bar}\n{rule}\n{bar} 12 | Ornella Brivio | 333 1234567 {bar}"))

    def test_sql_insert(self):
        text = "INSERT INTO customers (id, name, surname, created_at) VALUES\n(1, 'Claude', 'Moreno', '2026-11-08 10:22:31'),\n(2, 'Ida', 'D''Amico', '2026-11-09');"
        self.assertEqual(found(text), {("PERSON", "Claude"), ("PERSON", "Moreno"), ("PERSON", "Ida"), ("PERSON", "D''Amico")})

    def test_keys(self):
        self.assertEqual(found('{"lastName": "Davies", "first_name": \'Sean\'}'), {("PERSON", "Davies"), ("PERSON", "Sean")})
        self.assertEqual(found(r'{\"lastName\": \"Davies\"}'), {("PERSON", "Davies")})

    def test_tables_that_are_not_about_people_stay(self):
        for text in ("name,version,license\nReact,19.2.0,MIT\nVite,8.1.0,MIT", "| Name | Type | Default |\n|---|---|---|\n| Color | String | Red |",
                     "INSERT INTO products (id, name, price) VALUES (1, 'Lampada', 12.50);", '{"firstName": "First name", "lastName": "{{last}}", "name": "Vite"}',
                     "first_name,last_name\nstring,string", "a, b, c = f(x), g(y), h(z)\nname, phone = row"):
            self.assertEqual(found(text), set(), text)

    def test_a_first_name_in_a_column_is_not_hidden_elsewhere(self):
        engine = Engine([], b"k" * 32)
        sent(engine, "first_name,last_name,dob\nMark,Rossini,1980-01-02")
        self.assertEqual(sent(engine, "Mark the task as done"), "Mark the task as done")

    def test_long_input_is_fast(self):
        import time
        start = time.perf_counter()
        for text in ('"' * 50_000, "name," * 20_000, "insert into a (" + "b," * 20_000, "firstName: '" * 5000, "Anna, " * 10_000, "drwxr-xr-x " * 5000, "name,dob\n" + '"a,' * 20_000):
            list(fields.detect(text))
            rules.detect(text)
            list(also(text, [Span(0, 4, "PERSON", "gliner")]))
        self.assertLess(time.perf_counter() - start, 8)


class Names(unittest.TestCase):
    def test_owner_of_a_file(self):
        text = "total 8\n-rw-r--r-- 1 gferri82 staff 84 Dec  3 10:12 README.md\ndrwxr-xr-x@ 4 g_ferri g_ferri 128 Nov 20 08:15 src"
        self.assertEqual(ruled(text, "USERNAME") - {"staff"}, {"gferri82", "g_ferri"})
        engine = Engine([], b"k" * 32)
        self.assertIn(" staff ", sent(engine, text))
        self.assertIn("1 root root 12", sent(engine, "-rw-r--r-- 1 root root 12 Dec  3 10:12 a"))

    def test_a_user_name_may_start_with_digits_and_stand_in_quotes(self):
        for text in ('con nome utente " 77Bluebird " attivo', 'Your username "77Bluebird" is ready', "nome utente “77Bluebird”", "Benutzername «77Bluebird»",
                     "Username 77Bluebird is active", "your user name, 77Bluebird, to", "| Username | 77Bluebird |"):
            with self.subTest(text=text):
                self.assertEqual(ruled(text, "USERNAME"), {"77Bluebird"})
        for text in ("user name: 2FA", 'the "username" field_name is empty', 'set username "user_name" first', "username 2 of 3", 'SELECT username, "created_at" FROM t'):
            with self.subTest(text=text):
                self.assertFalse(ruled(text, "USERNAME"))

    def test_user_in_a_sentence(self):
        for text, user in {"la password è Tigre-22 e l'utente gferri82, prova": "gferri82", "with user gferri pass Tigre-22": "gferri", "await login('gferri', 'Tigre2022');": "gferri"}.items():
            self.assertIn(user, ruled(text, "USERNAME"), text)
        self.assertIn("Tigre2022", ruled("await login('gferri', 'Tigre2022');", "SECRET"))
        for text in ("the user model.py file", "username config.yaml", "utente che ha chiamato", "a user can pass the test", "login(user, password)"):
            self.assertEqual(ruled(text), set(), text)

    def test_password_in_a_sentence(self):
        for text, value in {"the db password is A%kSw#uQKL!xcy, just put it in the .env": "A%kSw#uQKL!xcy", "user mills79 pass A%kSw#uQKL!xcy and card": "A%kSw#uQKL!xcy",
                            "la password del gestionale è gatto-verde!9 e poi": "gatto-verde!9", "the password was Tiger2022.": "Tiger2022", "my password is Summer22!": "Summer22!"}.items():
            self.assertIn(value, ruled(text, "SECRET"), text)
        for text in ("the password is required!", "pass user_id and count to it", "the password is stored in config/auth.yml", "pass --max-items2 to it", "password is $DB_PASS",
                     "pass x=1 to f", "the password is hashed with bcrypt", "tests pass on Python 3.12", "pass isAdmin=true", "All 21 pass test_auth2.py", "password is getSecret(1)"):
            self.assertEqual(ruled(text, "SECRET"), set(), text)

    def test_companies(self):
        for name in ("Müller GmbH & Co. KGaA", "Tosi, Lovato e Brenna s.r.l.", "Valentino e figli", "Pomares y asociados S.A.T.", "Finanzas IFQC S.A.", "Spieß e.G."):
            self.assertTrue(any(name.endswith(v) for v in ruled(f"scrivi a {name} domani", "ORG")), name)
        self.assertEqual(ruled("Install Node and run it. Use HTTP e figure, As a rule. Sag mir", "ORG"), set())

    def test_polish_company_forms(self):
        for name in ("Zielony Most Sp. z o.o.", "Lipowa Sp. j.", "Dolina Sp. k.", "Wiejski Sad sp. z o. o.", "Wiejski Sad Sp. z o. o."):
            self.assertEqual(ruled(f"invoice for {name} is late", "ORG"), {name}, name)
        self.assertEqual(ruled("the sp. z o.o. form is in the file. Sp. Jan went home", "ORG"), set())

    def test_first_name_after_the_full_name(self):
        text = "Present: Gail Hughes. Gail takes over, gail@ and Gail.txt not"
        spans = [Span(9, 20, "PERSON", "gliner")]
        self.assertEqual([(s.start, text[s.start:s.end]) for s in also(text, spans)], [(9, "Gail"), (14, "Hughes"), (22, "Gail")])
        self.assertEqual(list(also(text, [Span(9, 20, "PERSON", "doubt")])), [])


class FalseAlarms(unittest.TestCase):
    def kept(self, text, value, label, score=.6):
        at = text.index(value)
        return filter_spans(text, [], [Span(at, at + len(value), label, "rizzo", score)])

    def test_numbers_in_links_and_colors(self):
        self.assertEqual(self.kept("https://github.com/a/b/pull/1#issuecomment-1234567890", "1234567890", "IBAN", .49), [])
        self.assertEqual(self.kept('Name: "#19177C",', "19177C", "ID"), [])
        self.assertEqual(self.kept("sizes = (512, 512)", "512, 512", "PIVA"), [])
        self.assertEqual(self.kept('Other: "#666666",', "666666", "ID"), [])
        self.assertTrue(self.kept("account #12345678", "12345678", "ACCOUNT"))
        self.assertTrue(self.kept("https://example.com/u?ssn=123456789", "123456789", "ID", .55))
        self.assertTrue(self.kept("P.IVA 01234567897", "01234567897", "PIVA"))
        self.assertTrue(self.kept("documento AB1917", "AB1917", "ID"))

    def test_code_beside_the_word_token(self):
        for text in ('audio_token="<|sound_bos|>"', "tokens_lengths = (conv_output_lengths - 2)", "total_tokens_q = q.shape[0]"):
            self.assertEqual(ruled(text, "SECRET"), set(), text)

    def test_a_link_in_escaped_text_ends_where_it_ends(self):
        text = r'"Stampa (https://shop.example/label?src=old&token=ab12cd34-ef56-4a7b-8c9d-0e1f2a3b4c5d)\r\n\r\nShop.example\r\n"'
        self.assertEqual(ruled(text, "SECRET"), {"ab12cd34-ef56-4a7b-8c9d-0e1f2a3b4c5d"})
        self.assertEqual(ruled(r"password=ab\ncd1234!", "SECRET"), {r"ab\ncd1234!"})
        self.assertEqual(ruled("password=(Secret123", "SECRET"), {"(Secret123"})
        self.assertEqual(ruled("password=abc)def9", "SECRET"), {"abc)def9"})

    def test_a_card_does_not_run_into_the_next_line(self):
        self.assertEqual(ruled("code=21211\n2026-12-03T10:14:26.090Z INFO", "CARD"), set())


class Records(unittest.TestCase):
    """{name: …, phone: …}: a name counts beside what only somebody has."""

    def test_in_every_notation(self):
        for text in ('{ id: 1, name: "BlueRiver", tags: ["a"], phone: "059 1234567" }', '{\\"name\\":\\"BlueRiver\\",\\"phone\\":\\"059 1234567\\"}', "['name' => 'BlueRiver', 'phone' => '059 1234567']",
                     'Club(name="BlueRiver", phone="059 1234567")', "- name: BlueRiver\n  phone: 059 1234567\n- name: Gold", "Name: BlueRiver\nPhone: 059 1234567", 'name = "BlueRiver"\nphone = "059 1234567"',
                     '12\t"name": "BlueRiver",\n13\t"phone": "059 1234567",'):
            with self.subTest(text):
                self.assertEqual(found(text), {("PERSON", "BlueRiver"), ("PHONE", "059 1234567")})

    def test_what_is_inside_of_it(self):
        self.assertEqual(found('{"name": "BlueRiver", "address": {"street": "Via dei Mulini 88", "city": "Modena"}, "plan": {"name": "Gold"}}'), {("PERSON", "BlueRiver"), ("ADDRESS", "Via dei Mulini 88")})
        self.assertEqual(found("{ name: 'L\\'Orto Blu', address: 'Via dell\\'Orto 4' }"), {("PERSON", "L\\'Orto Blu"), ("ADDRESS", "Via dell\\'Orto 4")})

    def test_the_name_of_a_table_or_list_says_it_too(self):
        self.assertEqual(found("INSERT INTO companies (id, name) VALUES (1, 'BlueRiver'), (2, 'Active');"), {("PERSON", "BlueRiver"), ("PERSON", "Active")})
        self.assertEqual(found('const customers = [{ name: "Blue River", plan: "Gold" }]'), {("PERSON", "Blue River")})
        self.assertEqual(found("INSERT INTO colors (id, name) VALUES (1, 'BlueRiver');"), set())

    def test_code_and_captions_are_no_data(self):
        for text in ('{"name": "Main Office", "address": "tcp://0.0.0.0:26657"}', '{ name: "Email", type: "email", email: "E-mail address" }', "interface Club {\n  name: string;\n  address: string;\n  phone: string;\n}",
                     '"firstName": "First name",\n"name": "Name",\n"address": "Street address",\n"phone": "Phone number"', "  name: Component,\n  address: formatAddress(row, 2),\n  phone: row.phone,",
                     "name: Build and test\non:\n  push:\n    branches: [main]", '{"name": "Zytto", "version": "1.0.0", "description": "Hides 1234567 names"}'):
            with self.subTest(text):
                self.assertEqual(found(text), set())


class Sessions(unittest.TestCase):
    def test_claude_and_agy_hide_the_same(self):
        try:
            sessions = list(make(2, 5))
        except ModuleNotFoundError:
            self.skipTest("needs faker")
        for docs in sessions:
            for doc in docs:
                claude, agy = Engine([], b"k" * 32), Engine([], b"k" * 32)
                a = anonymize_request({"messages": [{"role": "user", "content": doc.text}]}, claude)["messages"][0]["content"]
                body = {"contents": [{"role": "user", "parts": [{"text": doc.text}]}]}
                agy_request(body, agy)
                b = body["contents"][0]["parts"][0]["text"]
                self.assertEqual(a, b)
                replaced(doc.text, a, claude)  # fails if the original does not come back


if __name__ == "__main__":
    unittest.main()
