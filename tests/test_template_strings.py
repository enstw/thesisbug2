"""Template language strings print as typed, so none may carry a format placeholder."""

from pathlib import Path
import re
import unittest


REPO = Path(__file__).resolve().parents[1]


class CrossrefPrefixTests(unittest.TestCase):
    def test_no_crossref_string_carries_a_placeholder(self):
        templates = sorted((REPO / "assets/templates").glob("*/_quarto*.yml"))
        self.assertTrue(templates)
        for template in templates:
            for line in template.read_text(encoding="utf-8").splitlines():
                m = re.match(r'\s*(crossref-[\w-]+):\s*"([^"]*)"', line)
                if m:
                    self.assertNotIn("%", m.group(2), f"{template.parent.name}/{template.name}: {m.group(1)} "
                                     "— Quarto appends the number and prints the rest as typed")


if __name__ == "__main__":
    unittest.main()
