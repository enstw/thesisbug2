"""logic-check: premise tags, file order, the report, and (where Lean is installed) a real run."""

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts/logic-check.py"
_spec = importlib.util.spec_from_file_location("logic_check", SCRIPT)
lc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lc)


def row(name, kind, doc="", deps=()):
    return {"name": name, "kind": kind, "doc": doc, "deps": list(deps)}


class PureTests(unittest.TestCase):
    def test_tags(self):
        for ok in ("fact｜年報，頁 3", "bridge｜過程追蹤｜斷：另有原因"):
            self.assertIsNone(lc.tag_problem(ok), ok)
        for bad in ("", "年報，頁 3", "fact｜", "bridge｜過程追蹤", "bridge｜過程追蹤｜斷：", "bridge｜｜斷：同源"):
            self.assertIsNotNone(lc.tag_problem(bad), bad)

    def test_imports_come_first(self):
        self.assertEqual(lc.order({"A": "import B\n", "B": "import Lean\n"}), ["B", "A"])
        with self.assertRaises(SystemExit):
            lc.order({"A": "import B\n", "B": "import A\n"})

    def test_report(self):
        rows = [row("f", "premise", "fact｜待查"), row("g", "premise", "fact｜年報"),
                row("T", "term"), row("H", "theorem", deps=["f", "T", "propext"]),
                row("S.mk.inj", "theorem")]
        lines, problems = lc.assess(rows)
        text = "\n".join(lines)
        self.assertEqual(problems, [])
        self.assertIn("待查的前提：f", text)
        self.assertIn("沒有結論用到的前提：g", text)
        self.assertNotIn("S.mk.inj", text)

    def test_sorry_untagged_and_foreign_axioms_fail(self):
        rows = [row("f", "premise", "年報"), row("H", "theorem", deps=["f", "sorryAx", "Lean.ofReduceBool"])]
        _, problems = lc.assess(rows)
        self.assertEqual(len(problems), 3)


class CommandTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.unit = self.root / "units/01-paper-demo"
        self.unit.mkdir(parents=True)
        (self.unit / "WORK.json").write_text(json.dumps({"type": "paper", "title": "T"}), encoding="utf-8")

    def run_it(self, *args, **env):
        return subprocess.run([sys.executable, str(SCRIPT), str(self.unit), *args], cwd=self.root,
                              env=dict(os.environ, FW_COURSE_ROOT=str(self.root), **env),
                              capture_output=True, text=True)

    def test_init_never_overwrites(self):
        self.assertEqual(self.run_it().returncode, 2)
        self.assertEqual(self.run_it("--init").returncode, 0)
        f = self.unit / "logic/Argument.lean"
        f.write_text("mine", encoding="utf-8")
        self.assertEqual(self.run_it("--init").returncode, 2)
        self.assertEqual(f.read_text(encoding="utf-8"), "mine")

    def test_without_lean_reports_not_checked(self):
        self.run_it("--init")
        r = self.run_it(PATH=str(self.root))
        self.assertEqual(r.returncode, 3)
        self.assertIn("not checked", r.stderr)
        self.assertNotIn("OK", r.stdout)

    @unittest.skipUnless(shutil.which("lean") and lc.lean_ready(lc.TEMPLATE) is None, "Lean is not installed")
    def test_example_passes_and_planted_defects_fail(self):
        self.run_it("--init")
        logic = self.unit / "logic"
        r = self.run_it()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("同時支持又推翻 1", r.stdout)
        self.assertIn("沒有結論用到的前提：c_changed", r.stdout)
        with (logic / "Argument.lean").open("a", encoding="utf-8") as f:
            f.write("\naxiom loose : Announced caseC\ntheorem lazy : Caused caseC := sorry\n")
        (logic / "Rejected.lean").write_text(
            "import Argument\ntheorem c_counts : Caused caseC := B1 _ loose c_changed\n", encoding="utf-8")
        (logic / "RejectedTypo.lean").write_text(
            "import Argument\ntheorem t : Caused caseC := B1 _ typo c_changed\n", encoding="utf-8")
        r = self.run_it()
        self.assertEqual(r.returncode, 1)
        for want in ("loose: tag it", "lazy: uses sorry", "Rejected.lean: Lean accepted",
                     "RejectedTypo.lean: failed for another reason"):
            self.assertIn(want, r.stderr)


if __name__ == "__main__":
    unittest.main()
