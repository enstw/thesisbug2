"""Every command answers --help with its usage, and does nothing else."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "scripts"
COMMANDS = sorted(p for p in SCRIPTS.glob("*.py") if not p.name.startswith("_"))


class HelpTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.unit = self.root / "units/01-paper-demo"
        self.unit.mkdir(parents=True)
        (self.unit / "WORK.json").write_text(
            json.dumps({"type": "paper", "title": "T", "author": "A", "date": "2026-01-01"}),
            encoding="utf-8")
        (self.unit / "paper.qmd").write_text("# 內文\n", encoding="utf-8")
        self.env = dict(os.environ, FW_COURSE_ROOT=str(self.root))

    def files(self):
        return sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*"))

    def test_every_python_command_prints_usage_and_exits_zero(self):
        self.assertGreater(len(COMMANDS), 20, "the command list is read from scripts/")
        for script in COMMANDS:
            for flag in ("--help", "-h"):
                with self.subTest(command=script.stem, flag=flag):
                    # From inside a unit: a command that drops the flag as
                    # unknown resolves this unit and runs on it.
                    before = self.files()
                    r = subprocess.run([sys.executable, str(script), flag], cwd=self.unit,
                                       env=self.env, capture_output=True, text=True, timeout=60)
                    if "ModuleNotFoundError" in r.stderr:
                        self.skipTest(f"{script.stem} needs a dependency uv provisions through ./fw")
                    self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                    self.assertTrue(r.stdout.strip(), "help goes to stdout")
                    self.assertNotIn("not a unit", r.stdout + r.stderr)
                    self.assertEqual(self.files(), before, "asking for help writes nothing")

    def test_help_wins_over_other_arguments(self):
        r = subprocess.run([sys.executable, str(SCRIPTS / "build.py"), "demo", "--format", "html", "--help"],
                           cwd=self.root, env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("./fw build", r.stdout)
        self.assertFalse((self.unit / "_quarto.yml").exists(), "no build was started")

    def test_shell_commands_answer_help(self):
        for name in ("yt2sub", "refs-snapshot.sh"):
            with self.subTest(command=name):
                r = subprocess.run([str(SCRIPTS / name), "--help"], cwd=self.root, env=self.env,
                                   capture_output=True, text=True, timeout=60)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertTrue((r.stdout + r.stderr).strip())


if __name__ == "__main__":
    unittest.main()
