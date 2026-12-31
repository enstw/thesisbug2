"""Sources as folders: migration keeps every entry, listing, withdrawal, promotion."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import _sources  # noqa: E402

BIB = """% a section heading
% ─────

% Direct PDF: https://example.org/a.pdf
@article{doe2020,
  author = {Doe, Jane},
  title = {A {Nested {Title}}},
  year = {2020},
}

@misc{roe2021,
  author = {Roe, R.},
  title = {Plain},
  year = {2021},
}
"""
LINE = '{"ts":"2026-01-01T00:00:00+08:00","actor":"a","key":"doe2020","check":"identity","verdict":"genuine","evidence":"e"}\n'


class SourcesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.unit = self.root / "units" / "01-paper-x"
        self.env = dict(os.environ, FW_COURSE_ROOT=str(self.root), GIT_CONFIG_GLOBAL=os.devnull)
        self.write("units/01-paper-x/WORK.json", '{"type": "paper"}')
        self.write("units/01-paper-x/paper.qmd", "內文 [@doe2020, p. 1]。\n")
        self.write("library/refs/.gitkeep", "")

    def write(self, name, text):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def flat(self):
        u = "units/01-paper-x/"
        self.write(u + "references.bib", BIB)
        self.write(u + "refs/doe2020.md", "**[Page 1 start]**\n\nfull text\n")
        self.write(u + "refs/doe2020-summary.md", "early role note\n")
        self.write(u + "refs/roe2021.md", "text\n")
        self.write(u + "refs/pending2022.md", "not in the bib\n")
        self.write(u + "refs/audit/doe2020.jsonl", LINE)
        self.write(u + "refs/README.md", "# status\n")
        self.write(u + "notes/doe2020.md", "# 摘要\n\n見 `refs/doe2020.md`。\n")
        self.write(u + "bib-scores.yml", "schema: 1\nentries:\n  doe2020:\n    class: academic\n"
                                        "    authority: 3\n    load: 2\n    note: 錨點: 主要理論\n")
        self.write("library/refs/MANIFEST.tsv", f"# m\n{u}refs/archive/doe2020.pdf\tabc\t1\trefs\n"
                                                f"{u}refs/doe2020_en.html\tdef\t1\trefs\n")
        self.git("init", "-q")
        self.commit()

    def git(self, *args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
                              cwd=self.root, env=self.env, capture_output=True, text=True, check=True)

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "x")

    def fw(self, script, *args):
        r = subprocess.run([sys.executable, str(REPO / "scripts" / script), *args], cwd=self.root,
                           env=self.env, capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout + r.stderr

    def test_the_old_layout_stops_with_the_command_that_converts_it(self):
        self.flat()
        for script, args in (("check-citations.py", ["01-paper-x"]), ("check-bib.py", ["01-paper-x"]),
                             ("refs.py", ["list", "01-paper-x"])):
            code, out = self.fw(script, *args)
            self.assertNotEqual(code, 0, script)
            self.assertIn("./fw refs migrate", out)

    def test_migrate_moves_every_file_and_keeps_every_entry(self):
        self.flat()
        code, out = self.fw("refs.py", "migrate", "--check")
        self.assertEqual(code, 0, out)
        self.assertTrue((self.unit / "references.bib").is_file(), "--check changes nothing")
        code, out = self.fw("refs.py", "migrate")
        self.assertEqual(code, 0, out)
        self.assertEqual({e.key: e.text for e in _sources.entries(self.unit)}, dict(_sources.split_entries(BIB)))
        src = _sources.Source(self.unit, "doe2020")
        self.assertTrue(src.entry.read_text(encoding="utf-8").startswith("% Direct PDF: https://example.org/a.pdf\n@"))
        self.assertEqual(src.log.read_text(encoding="utf-8"), LINE)
        self.assertEqual(_sources.front_matter(src.note),
                         {"description": "錨點: 主要理論", "class": "academic", "authority": "3", "load": "2"})
        self.assertIn("見 `text.md`。", src.note.read_text(encoding="utf-8"))
        self.assertEqual((src.folder / "source-note.md").read_text(encoding="utf-8"), "early role note\n")
        self.assertFalse(_sources.Source(self.unit, "pending2022").entry.exists())
        for gone in ("references.bib", "bib-scores.yml", "refs/audit", "notes/doe2020.md"):
            self.assertFalse((self.unit / gone).exists(), gone)
        manifest = (self.root / "library/refs/MANIFEST.tsv").read_text(encoding="utf-8")
        self.assertIn("units/01-paper-x/refs/doe2020/doe2020.pdf\tabc", manifest)
        self.assertIn("units/01-paper-x/refs/doe2020/doe2020_en.html\tdef", manifest)
        self.assertIn("**/refs/*/*.pdf", (self.root / ".gitignore").read_text(encoding="utf-8"))
        # a moved log is not a tampered log, before and after the commit; an edited one is
        for _ in range(2):
            code, out = self.fw("check-bib.py", "01-paper-x", "--audit")
            self.assertEqual(code, 0, out)
            self.commit()
            self.write("spacer", str(_))
        src.log.write_text(LINE.replace("genuine", "stub"), encoding="utf-8")
        self.assertEqual(self.fw("check-bib.py", "01-paper-x", "--audit")[0], 1)
        self.assertIn("nothing to migrate", self.fw("refs.py", "migrate")[1])

    def test_migrate_refuses_a_dirty_tree(self):
        self.flat()
        self.write("units/01-paper-x/refs/roe2021.md", "edited\n")
        code, out = self.fw("refs.py", "migrate")
        self.assertNotEqual(code, 0)
        self.assertIn("commit them first", out)
        self.assertTrue((self.unit / "references.bib").is_file())

    def folders(self):
        for key, entry in _sources.split_entries(BIB):
            self.write(f"units/01-paper-x/refs/{key}/source.bib", entry)
        self.write("units/01-paper-x/refs/doe2020/text.md", "full text\n")
        self.write("units/01-paper-x/refs/doe2020/audit.jsonl", LINE)
        self.write("units/01-paper-x/refs/doe2020/SOURCE.md",
                   "---\ndescription: 說明貨幣權力\nclass: academic\nload: 3\n---\n\n摘要談到制裁。\n")

    def test_list_reads_the_folders_and_filters(self):
        self.folders()
        out = self.fw("refs.py", "list", "01-paper-x")[1]
        self.assertIn("- doe2020 (2020, academic): A Nested Title — 說明貨幣權力\n", out)
        self.assertIn("- roe2021 (2021): Plain [no transcript]", out)
        out = self.fw("refs.py", "list", "01-paper-x", "--find", "制裁")[1]
        self.assertIn("doe2020", out)
        self.assertNotIn("roe2021", out)

    def test_a_withdrawn_source_is_hidden_and_cannot_be_cited(self):
        self.folders()
        self.assertEqual(self.fw("check-citations.py", "01-paper-x")[0], 0)
        self.write("units/01-paper-x/refs/doe2020/SOURCE.md", "---\nwithdrawn: 不符合品質標準\n---\n")
        self.assertNotIn("- doe2020", self.fw("refs.py", "list", "01-paper-x")[1])
        self.assertIn("[withdrawn: 不符合品質標準]", self.fw("refs.py", "list", "01-paper-x", "--withdrawn")[1])
        code, out = self.fw("check-citations.py", "01-paper-x")
        self.assertEqual(code, 1)
        self.assertIn("WITHDRAWN", out)

    def test_a_folder_named_otherwise_than_its_key_fails(self):
        self.folders()
        self.write("units/01-paper-x/refs/wrong/source.bib", "@misc{other2020,\n  author = {A},\n  title = {T},\n  year = {2020},\n}\n")
        code, out = self.fw("check-citations.py", "01-paper-x")
        self.assertEqual(code, 1)
        self.assertIn("MISNAMED", out)

    def test_promote_merges_the_logs_of_two_homes_and_refuses_two_texts(self):
        self.folders()
        other = json.loads(LINE) | {"ts": "2026-02-01T00:00:00+08:00", "actor": "b"}
        self.write("units/02-paper-y/WORK.json", '{"type": "paper"}')
        self.write("units/02-paper-y/refs/doe2020/audit.jsonl", json.dumps(other) + "\n")
        self.write("units/02-paper-y/refs/doe2020/text.md", "another text\n")
        self.git("init", "-q")
        self.commit()
        code, out = self.fw("refs.py", "promote", "doe2020")
        self.assertNotEqual(code, 0)
        self.assertIn("differ", out)
        self.write("units/02-paper-y/refs/doe2020/text.md", "full text\n")
        code, out = self.fw("refs.py", "promote", "doe2020")
        self.assertEqual(code, 0, out)
        lib = _sources.Source(self.root / "library", "doe2020")
        self.assertEqual(len(lib.log.read_text(encoding="utf-8").splitlines()), 2)
        self.assertTrue(lib.entry.is_file())
        self.assertFalse((self.unit / "refs/doe2020").exists())
        self.assertEqual(self.fw("check-citations.py", "01-paper-x")[0], 0)


if __name__ == "__main__":
    unittest.main()
