"""A thesis unit can carry its proposal: scaffolded once, built from the thesis's own template."""

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import unittest.mock


REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build", REPO / "scripts/build.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)
import _sources  # noqa: E402 — on the path once build is loaded

BIB = ("@misc{zh_one, author = {{甲}}, title = {中文一}, year = {2020}, langid = {chinese}}\n"
       "@misc{en_one, author = {Doe, Jane}, title = {English One}, year = {1999}, langid = {english}}\n")


class ProposalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.env = dict(os.environ, FW_COURSE_ROOT=str(self.root))
        (self.root / "COURSE.md").write_text(
            "# C\n\n| | |\n| :--- | :--- |\n| Author | 王小明 |\n"
            "| Institution / programme | 示範大學示範研究所碩士班 |\n", encoding="utf-8")

    def unit(self, name="01-thesis-demo", **work):
        unit = self.root / "units" / name
        unit.mkdir(parents=True)
        work = {"type": "thesis", "title": "題目 A&B", "subtitle": "副題", "author": "王小明",
                "date": "2026-01-01", **work}
        (unit / "WORK.json").write_text(json.dumps(work, ensure_ascii=False), encoding="utf-8")
        for key, entry in _sources.split_entries(BIB):
            (unit / "refs" / key).mkdir(parents=True)
            (unit / "refs" / key / "source.bib").write_text(entry, encoding="utf-8")
        return unit, work

    def run_fw(self, script, *args):
        return subprocess.run([sys.executable, str(REPO / "scripts" / script), *args],
                              cwd=self.root, env=self.env, capture_output=True,
                              text=True, timeout=120)

    def test_init_scaffolds_the_skeleton_and_fills_the_cover(self):
        unit, _ = self.unit()
        r = self.run_fw("proposal-init.py", "demo")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        qmd = (unit / "proposal/proposal.qmd").read_text(encoding="utf-8")
        self.assertIn("\n# 緒論\n", qmd)
        self.assertIn("## 研究範圍與限制", qmd)
        self.assertNotIn("{{REFERENCES}}", qmd)
        self.assertIn("::: {#refs}", qmd, "the default style prints one reference list")
        cover = (unit / "proposal/cover.tex").read_text(encoding="utf-8")
        self.assertIn(r"題目 A\&B", cover, "LaTeX specials in the title are escaped")
        self.assertIn("示範大學示範研究所碩士班", cover)
        self.assertIn("王小明", cover)
        self.assertRegex(cover, r"中華民國 \d+ 年 \d+ 月")
        self.assertIn("[指導教授姓名]", cover, "the advisor is not in WORK.json or COURSE.md")
        self.assertIn("[指導教授姓名]", r.stdout, "the author is told which slot is left")

    def test_init_follows_the_thesis_citation_style(self):
        unit, _ = self.unit(citation="apa-zh")
        self.assertEqual(self.run_fw("proposal-init.py", "demo").returncode, 0)
        qmd = (unit / "proposal/proposal.qmd").read_text(encoding="utf-8")
        self.assertIn("::: {#refs-zh}", qmd)
        self.assertIn("::: {#refs-en}", qmd)

    def test_init_drops_the_subtitle_line_when_there_is_none(self):
        unit, _ = self.unit(subtitle="")
        self.assertEqual(self.run_fw("proposal-init.py", "demo").returncode, 0)
        self.assertNotIn("[副標題]", (unit / "proposal/cover.tex").read_text(encoding="utf-8"))

    def test_init_never_overwrites_a_proposal(self):
        unit, _ = self.unit()
        self.assertEqual(self.run_fw("proposal-init.py", "demo").returncode, 0)
        (unit / "proposal/proposal.qmd").write_text("mine\n", encoding="utf-8")
        again = self.run_fw("proposal-init.py", "demo")
        self.assertNotEqual(again.returncode, 0)
        self.assertIn("already exists", again.stderr)
        self.assertEqual((unit / "proposal/proposal.qmd").read_text(encoding="utf-8"), "mine\n")

    def test_only_a_thesis_unit_takes_a_proposal(self):
        unit, _ = self.unit("01-paper-demo", type="paper")
        r = self.run_fw("proposal-init.py", "demo")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("thesis unit", r.stderr)
        self.assertFalse((unit / "proposal").exists())
        built = self.run_fw("build.py", "demo", "--proposal", "--no-progress-gate")
        self.assertNotEqual(built.returncode, 0)
        self.assertIn("--proposal is for thesis units", built.stderr)

    def test_build_asks_for_the_scaffold_first(self):
        self.unit()
        built = self.run_fw("build.py", "demo", "--proposal", "--no-progress-gate")
        self.assertNotEqual(built.returncode, 0)
        self.assertIn("proposal-init", built.stderr)

    def test_build_names_a_missing_cover(self):
        unit, _ = self.unit()
        self.assertEqual(self.run_fw("proposal-init.py", "demo").returncode, 0)
        (unit / "proposal/cover.tex").unlink()
        built = self.run_fw("build.py", "demo", "--proposal", "--no-progress-gate")
        self.assertNotEqual(built.returncode, 0)
        self.assertIn("no cover at", built.stderr)

    def generated(self, **work):
        unit, work = self.unit(**work)
        pdir = unit / "proposal"
        pdir.mkdir()
        build.generate(unit, self.root, work, "pdf", base=pdir)
        return unit, (pdir / build.GEN_YML).read_text(encoding="utf-8")

    def test_generated_project_is_one_document_in_the_thesis_class(self):
        unit, yml = self.generated()
        self.assertIn("project:\n  type: default\n  output-dir: _output\n", yml)
        self.assertNotIn("\nbook:\n", yml, "a book project cannot render one file on its own")
        self.assertNotIn("chapters/", yml)
        self.assertIn('title-meta: "題目 A&B"', yml)
        self.assertIn("    documentclass: book\n    classoption: [oneside]\n"
                      "    include-before-body:\n      - cover.tex\n", yml)
        self.assertIn("      - _preamble.tex\n", yml)
        self.assertTrue((unit / "proposal" / build.GEN_PREAMBLE).is_file())
        self.assertFalse((unit / build.GEN_YML).exists(), "the thesis's own project file is not touched")

    def test_generated_paths_resolve_from_the_proposal_directory(self):
        unit, yml = self.generated()
        self.assertIn("bibliography:\n  - ../_bib-all.bib\n", yml)
        fw = os.path.relpath(REPO, unit / "proposal")
        self.assertIn(f"csl: {fw}/assets/apa.csl", yml)
        self.assertNotIn("{{FW}}", yml)
        pre = (unit / "proposal" / build.GEN_PREAMBLE).read_text(encoding="utf-8")
        self.assertNotIn("{{FW}}", pre)
        self.assertIn(fw, pre, "the font path is resolved from proposal/, one level below the unit")

    def test_apa_zh_proposal_reads_the_units_split_bibliography(self):
        unit, yml = self.generated(citation="apa-zh")
        self.assertRegex(yml, r"bibliography:\n  zh: \.\./_bib-zh\.(json|bib)\n  en: \.\./_bib-en\.(json|bib)\n")
        self.assertTrue((unit / build.GEN_BIB_ZH).is_file(), "the split files stay in the unit")
        self.assertIn("apa-zh/headings.tex", yml, "the proposal numbers 第一章／第一節 as the thesis does")
        self.assertIn("multibib.lua", yml)

    def test_layout_file_is_merged_only_when_the_author_keeps_one(self):
        _, yml = self.generated()
        self.assertNotIn("metadata-files", yml)
        unit, work = self.unit("02-thesis-layout")
        pdir = unit / "proposal"
        pdir.mkdir()
        (pdir / "layout.yml").write_text("format:\n  pdf:\n    toc: false\n", encoding="utf-8")
        build.generate(unit, self.root, work, "pdf", base=pdir)
        yml = (pdir / build.GEN_YML).read_text(encoding="utf-8")
        self.assertIn("project:\n  type: default\n  output-dir: _output\n\n"
                      "metadata-files:\n  - layout.yml\n", yml)
        self.assertEqual((pdir / "layout.yml").read_text(encoding="utf-8"),
                         "format:\n  pdf:\n    toc: false\n", "the layout file is the author's")

    def cited(self, proposal_text, chapter_text="# 緒論\n"):
        unit, work = self.unit()
        (unit / "proposal").mkdir()
        (unit / "proposal/proposal.qmd").write_text(proposal_text, encoding="utf-8")
        (unit / "chapters").mkdir()
        (unit / "chapters/01-introduction.qmd").write_text(chapter_text, encoding="utf-8")
        (unit / "speaker-notes.md").write_text("## K1\n\n- 備查 [@only_spoken]\n", encoding="utf-8")
        return unit, work

    def test_a_citation_with_no_entry_blocks_the_build_that_prints_it(self):
        unit, work = self.cited("甲說 [@zh_one]，乙說 [@zh_typo]。\n")
        with self.assertRaises(SystemExit) as blocked:
            build.citation_gate(unit, self.root, work, proposal=True)
        self.assertIn("@zh_typo  <- proposal/proposal.qmd", str(blocked.exception))
        self.assertNotIn("zh_one", str(blocked.exception))
        self.assertNotIn("only_spoken", str(blocked.exception), "knowledge points are in no PDF")
        build.citation_gate(unit, self.root, work)  # the thesis itself cites nothing missing

    def test_each_build_answers_for_its_own_files(self):
        unit, work = self.cited("甲說 [@zh_one]。\n", "# 緒論\n\n見 @en_typo 與圖 @fig-one。\n")
        build.citation_gate(unit, self.root, work, proposal=True)
        with self.assertRaises(SystemExit) as blocked:
            build.citation_gate(unit, self.root, work)
        self.assertIn("@en_typo  <- chapters/01-introduction.qmd", str(blocked.exception))
        self.assertNotIn("fig-one", str(blocked.exception))

    def test_citation_gate_can_be_skipped_once_and_leaves_other_types_alone(self):
        unit, work = self.cited("乙說 [@zh_typo]。\n")
        with unittest.mock.patch.object(sys, "argv", ["build.py", "--no-citation-gate"]):
            build.citation_gate(unit, self.root, work, proposal=True)
        build.citation_gate(unit, self.root, {**work, "type": "homework"}, proposal=True)

    def test_thesis_build_is_unchanged(self):
        unit, work = self.unit()
        (unit / "chapters").mkdir()
        (unit / "chapters/01-introduction.qmd").write_text("# 緒論\n", encoding="utf-8")
        build.generate(unit, self.root, work, "pdf")
        yml = (unit / build.GEN_YML).read_text(encoding="utf-8")
        self.assertIn("project:\n  type: book\n", yml)
        self.assertIn("bibliography:\n  - _bib-all.bib\n", yml)
        self.assertNotIn("cover.tex", yml)


if __name__ == "__main__":
    unittest.main()
