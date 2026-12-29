import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bench.code import built_in
from bench.through import anonymize_request
from zytto import hide, scan
from zytto.engine import Engine
from zytto.policy import PLACEHOLDER


class Terminal(io.StringIO):
    def isatty(self):
        return True


class HideTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name, "known.json")
        for p in (patch.object(scan, "STORE", self.path), patch.object(scan.load, "__defaults__", (self.path,)), patch.object(scan.save, "__defaults__", (self.path,))):
            p.start()
            self.addCleanup(p.stop)

    def run_it(self, *args, typed=None, piped=""):
        with patch("sys.stdin", Terminal() if typed is not None else io.StringIO(piped)), patch("builtins.input", side_effect=typed), \
                patch("sys.stdout", new_callable=Terminal if typed is not None else io.StringIO) as out:
            return hide.main(list(args)), out.getvalue()

    def saved(self):
        return set(scan.load()["hide"])

    def test_words_are_saved_encrypted_and_only_once(self):
        self.assertIn("2 new", self.run_it("Bluebird", " Green   Valley ", "bluebird")[1])
        self.assertIn("0 new", self.run_it("BLUEBIRD")[1])
        self.assertEqual({v.casefold() for v in self.saved()}, {"bluebird", "green valley"})
        self.assertNotRegex(self.path.read_text(), "(?i)bluebird|valley")

    def test_a_better_label_stays(self):
        scan.save({"hide": {"Bluebird": "ORG"}, "skip": [], "files": []})
        self.run_it("bluebird", "Sunrise")
        self.assertEqual(scan.load()["hide"], {"Bluebird": "ORG", "Sunrise": "MANUAL"})

    def test_asked_and_piped(self):
        self.run_it(typed=["Bluebird", "Green Valley", ""])
        self.run_it(piped="Sunrise\n\nRed Rock\n")
        self.assertEqual(self.saved(), {"Bluebird", "Green Valley", "Sunrise", "Red Rock"})
        self.assertEqual(self.run_it(typed=["Lighthouse", KeyboardInterrupt])[0], 1)
        self.assertNotIn("Lighthouse", self.saved())
        self.assertEqual(self.run_it(typed=["Lighthouse", EOFError])[0], 0)
        self.assertIn("Lighthouse", self.saved())

    def test_nothing_is_saved_if_one_is_too_short(self):
        with self.assertRaisesRegex(SystemExit, "at least 3"):
            self.run_it("Bluebird", "ab")
        self.assertEqual(self.saved(), set())
        self.assertEqual(self.run_it("--lsit")[0], 2)  # a mistyped option is no word
        self.assertEqual(self.saved(), set())

    def test_the_list_removes_and_needs_a_terminal(self):
        self.run_it("Bluebird", "Sunrise")
        with self.assertRaisesRegex(SystemExit, "only shown in a terminal"):
            self.run_it("--list")
        with patch.object(scan, "FZF", self.path), patch.object(scan, "tick", return_value=None):
            self.run_it("--list", typed=[])
        self.assertEqual(self.saved(), {"Bluebird", "Sunrise"})
        with patch.object(scan, "FZF", self.path), patch.object(scan, "tick", return_value=("save", "", [1])):
            self.run_it("--list", typed=[])
        self.assertEqual(self.saved(), {"Sunrise"})
        self.assertEqual(scan.load()["skip"], [])  # it can be found and asked about again
        self.run_it("Bluebird")
        self.assertEqual(self.saved(), {"Bluebird", "Sunrise"})

    def test_hidden_in_every_spelling(self):
        self.run_it("Bluebird", "Green Valley", "Route 66")
        for code in (None, built_in()):
            for text in ("Bluebird called", "class BluebirdInvoiceService:", "bluebird_orders = 1", "/srv/bluebird/orders.csv", "BLUEBIRD_URL", "Green Valley pays", "Green\nValley pays",
                         "class GreenValleyApi:", "green_valley_api", "GREEN_VALLEY_URL", "green-valley.example", "greenvalley.example", "greenValley", "Route 66", "class Route66Api:", "route_66_api"):
                with self.subTest(text, code=bool(code)):
                    engine = Engine([], b"k" * 32)
                    engine.code = code
                    engine.hide_always(scan.load()["hide"])
                    sent = json.dumps(body := anonymize_request({"messages": [{"role": "user", "content": text}]}, engine))
                    self.assertNotRegex(PLACEHOLDER.sub("", sent), "(?i)bluebird|green|valley|route")
                    self.assertEqual(engine.restore(body["messages"][0]["content"]), text)
        engine = Engine([], b"k" * 32)
        engine.hide_always(scan.load()["hide"])
        text = "a green tree in the valley, two evergreen valleys"
        self.assertEqual(anonymize_request({"messages": [{"role": "user", "content": text}]}, engine)["messages"][0]["content"], text)


if __name__ == "__main__":
    unittest.main()
