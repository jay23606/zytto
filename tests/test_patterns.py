"""The rules in zytto/patterns/*.toml and how they are read."""
import re
import tempfile
import unittest
from pathlib import Path

from zytto import rules
from zytto.patternfiles import FOLDER, PATTERNS, Patterns


def read(*files, checks=None):
    with tempfile.TemporaryDirectory() as d:
        for i, text in enumerate(files):
            Path(d, f"{i}.toml").write_text(text, encoding="utf-8")
        return Patterns(Path(d)).rules(checks or {})


def found(text, *files, **kw):
    return [(text[s.start:s.end], s.label) for rule in read(*files, **kw) for s in rule.find(text)]


class TestPatterns(unittest.TestCase):
    def test_words_of_another_file_in_a_pattern(self):
        rule = """[[rule]]\nlabel = "SECRET"\npattern = ['(?i){place} ', 'code (\\d{4})']\ngroup = 1"""
        self.assertEqual(found("Gate code 4821, porta code 1234, tree code 9999", rule, """[words]\nplace = ["gate", 'port[ae]']"""), [("4821", "SECRET"), ("1234", "SECRET")])

    def test_needs_unless_and_check(self):
        rule = """[[rule]]\nlabel = "ID"\npattern = '[a-z0-9]+'\nneeds = '[0-9]'\nunless = '^x'\ncheck = "short" """
        self.assertEqual(found("abc a1 x2 b234567", rule, checks={"short": lambda m, value: value[:3]}), [("a1", "ID"), ("b23", "ID")])

    def test_mistakes_stop(self):
        for files in (['[words]\na = ["x"]', '[words]\na = ["y"]'], ['[[rule]]\nlabel = "ID"\npatern = "x"'], ['[[rule]]\nlabel = "ID"\npattern = "{nobody}"'], ['[[rule]]\nlabel = "ID"\npattern = "x"\ncheck = "nobody"']):
            with self.subTest(files), self.assertRaises((ValueError, TypeError, KeyError)):
                read(*files)

    def test_every_check_and_list_is_used(self):
        text = "".join(p.read_text(encoding="utf-8") for p in [*FOLDER.glob("*.toml"), *FOLDER.parent.glob("*.py")])
        for name in rules.CHECKS:
            self.assertIn(f'check = "{name}"', text)
        for name in PATTERNS.words:
            self.assertRegex(text, rf"""\{{{name}\}}|["']{name}["']""", name)

    def test_birth_number_after_its_label_is_hidden_whole(self):
        """Czech and Slovak birth number: the whole number after its label, not only the last digits. Without the label, or when the ten digits are not divisible by 11, it stays."""
        for text in ("rodné číslo: 800101/1238", "rodné čislo 800101/1238", "r. č. 800101/1238", "RČ 800101/1238"):
            with self.subTest(text):
                self.assertEqual([text[s.start:s.end] for s in rules.detect(text) if s.label == "ID"], ["800101/1238"])
        for text in ("rodné číslo: 800101/1237", "Invoice 800101/1238"):
            with self.subTest(text):
                self.assertEqual([text[s.start:s.end] for s in rules.detect(text) if s.label == "ID"], [])

    def test_nothing_specific_in_the_code(self):
        """What a thing is called in some language belongs in the text files."""
        words = {w for name in ("month_name", "document", "company_word", "login_name", "place", "person_key", "when", "health", "sends", "sends_as_command") for w in PATTERNS.words[name] if re.fullmatch(r"\w{6,}", w)}
        self.assertGreater(len(words), 100)
        for name in ("rules", "fields", "records", "columns", "privacy", "policy", "tools", "typed", "detectors", "engine", "scan", "leaks", "mrz", "checksums", "patternfiles"):
            code = re.sub(r'""".*?"""|#.*', "", (FOLDER.parent / f"{name}.py").read_text(encoding="utf-8"), flags=re.S)
            self.assertEqual(words & set(re.findall(r"[^\W\d_]+", code)), set(), name)


if __name__ == "__main__":
    unittest.main()
