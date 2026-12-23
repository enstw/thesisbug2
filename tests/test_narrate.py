"""narrate: episode files → timeline, subtitles, playlist. Invented episodes only.

Speech synthesis and Remotion are not run here: one needs the network, the
other a Node install. What is checked is everything that decides what the
listener hears and sees once the speech service has answered.
"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
spec = importlib.util.spec_from_file_location("narrate", REPO / "scripts/narrate.py")
nr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nr)

EPISODE = {
    "title": "泡茶 1｜水溫",
    "description": "三種茶的水溫",
    "slides": [
        {"kicker": "第 1 集", "title": "水溫", "parts": [
            {"show": "綠茶八十度", "say": "綠茶用八十度的水。"},
            {"show": "烏龍九十度", "say": "烏龍用九十度的水"},
            {"show": "紅茶用沸水", "say": ""}]},
        {"kicker": "自己答", "title": "綠茶為什麼怕燙？", "pause": 3, "parts": [
            {"show": None, "say": "綠茶為什麼怕燙？"}]},
    ],
}


def write(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


class Loading(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_a_part_is_closed_as_a_sentence(self):
        ep, errors = nr.load_episode(write(self.dir / "01.json", EPISODE))
        self.assertEqual(errors, [])
        self.assertEqual(ep["slides"][0]["parts"][1]["say"], "烏龍用九十度的水。")
        self.assertEqual(ep["slides"][1]["pause"], 3.0)

    def test_what_is_wrong_is_named_by_slide(self):
        bad = {"title": "T", "slides": [{"title": "有字沒聲音", "parts": [{"show": "只有畫面", "say": ""}]},
                                         {"parts": [{"say": "沒有標題。"}]}]}
        _, errors = nr.load_episode(write(self.dir / "01.json", bad))
        self.assertEqual(len(errors), 2)
        self.assertIn("slide 1: nothing to say", errors)
        self.assertIn("slide 2", errors[1])

    def test_not_json_is_reported_not_raised(self):
        (self.dir / "01.json").write_text("{", encoding="utf-8")
        ep, errors = nr.load_episode(self.dir / "01.json")
        self.assertIsNone(ep)
        self.assertTrue(errors)


class Lint(unittest.TestCase):
    def episode(self, say, show="要點"):
        return {"title": "T", "description": "", "slides": [
            {"kicker": "", "title": "標題", "pause": 0.0, "parts": [{"show": show, "say": say}]}]}

    def test_markup_in_narration_is_an_error(self):
        for say in ("水溫見 [@lu2020, 頁 3]。", "**綠茶**怕燙。", "看 https://example.org 。", "用 `80` 度。", "<b>綠茶</b>。"):
            with self.subTest(say=say):
                errors, _ = nr.lint(self.episode(say))
                self.assertEqual(len(errors), 1, say)

    def test_clean_narration_passes(self):
        self.assertEqual(nr.lint(self.episode("綠茶用八十度的水，泡一到兩分鐘。")), ([], []))

    def test_the_authors_name_is_a_warning_wherever_it_is(self):
        for ep in (self.episode("我是陸羽，今天泡茶。"), self.episode("今天泡茶。", show="報告人：陸羽")):
            errors, warnings = nr.lint(ep, "陸羽")
            self.assertEqual(errors, [])
            self.assertEqual(len(warnings), 1)

    def test_a_bullet_too_long_for_the_slide_is_a_warning(self):
        _, warnings = nr.lint(self.episode("短句。", show="茶" * (nr.LONG_BULLET + 1)))
        self.assertEqual(len(warnings), 1)


class Pages(unittest.TestCase):
    def slide(self, n, pause=0.0):
        return {"kicker": "K", "title": "標題", "pause": pause,
                "parts": [{"show": f"要點{i}", "say": f"第{i}句。"} for i in range(n)]}

    def test_a_slide_that_fits_is_left_alone(self):
        pages = nr.paginate([self.slide(nr.MAX_BULLETS)])
        self.assertEqual([p["title"] for p in pages], ["標題"])

    def test_extra_bullets_go_to_continuation_slides_and_the_pause_stays_last(self):
        pages = nr.paginate([self.slide(nr.MAX_BULLETS * 2 + 1, pause=2.0)])
        self.assertEqual([p["title"] for p in pages], ["標題", "標題（續）", "標題（續）"])
        self.assertEqual([p["pause"] for p in pages], [0.0, 0.0, 2.0])
        self.assertEqual(sum(len(p["parts"]) for p in pages), nr.MAX_BULLETS * 2 + 1)

    def test_long_bullets_split_before_the_count_is_reached(self):
        s = self.slide(3)
        for p in s["parts"]:
            p["show"] = "茶" * 80
        self.assertEqual(len(nr.paginate([s])), 2)

    def test_no_page_is_left_without_speech(self):
        s = self.slide(nr.MAX_BULLETS)
        s["parts"].append({"show": "沒有旁白的要點", "say": ""})
        pages = nr.paginate([s])
        self.assertEqual(len(pages), 1)
        self.assertEqual(len(pages[0]["parts"]), nr.MAX_BULLETS + 1)


class Subtitles(unittest.TestCase):
    def test_lines_fit_and_cover_the_sentence_in_order(self):
        text = "綠茶不發酵，用八十度左右的水，浸泡一到兩分鐘；水太燙，苦澀會先跑出來，香氣就被蓋住了。"
        lines = nr.split_cue(2.0, 12.0, text)
        self.assertGreater(len(lines), 1)
        self.assertTrue(all(len(t) <= nr.CUE_HARD for _, _, t in lines))
        self.assertAlmostEqual(lines[0][0], 2.0)
        self.assertAlmostEqual(lines[-1][1], 12.0)
        for (_, e, _), (s, _, _) in zip(lines, lines[1:]):
            self.assertAlmostEqual(e, s)
        self.assertFalse(any(t[-1] in "，。；" for _, _, t in lines), "closing punctuation is not shown")

    def test_a_sentence_without_commas_is_still_cut(self):
        lines = nr.split_cue(0.0, 6.0, "茶" * 60 + "。")
        self.assertTrue(all(len(t) <= nr.CUE_HARD for _, _, t in lines))

    def test_srt_round_trip(self):
        cues = nr.parse_srt("1\n00:00:00,100 --> 00:00:01,547\n今天泡茶。\n\n2\n00:01:01,497 --> 00:01:03,325\n水溫八十度。\n")
        self.assertEqual([(round(a, 3), round(b, 3), t) for a, b, t in cues],
                         [(0.1, 1.547, "今天泡茶。"), (61.497, 63.325, "水溫八十度。")])
        self.assertEqual(nr.srt_time(61.497), "00:01:01,497")


class Placing(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ep, errors = nr.load_episode(write(Path(tmp.name) / "01.json", EPISODE))
        self.assertEqual(errors, [])
        self.slides = nr.paginate(ep["slides"])
        self.measured = [(4 * nr.SR, [(0.1, 2.0, "綠茶用八十度的水。"), (2.0, 3.9, "烏龍用九十度的水。")]),
                         (2 * nr.SR, [(0.1, 1.9, "綠茶為什麼怕燙？")])]
        self.timeline, self.gaps = nr.place(self.slides, self.measured)

    def test_slides_follow_each_other_and_the_pause_is_silence(self):
        first, second = self.timeline["slides"]
        self.assertEqual(first["start"], 0.0)
        self.assertAlmostEqual(first["end"], nr.LEAD + 4 + nr.TAIL)
        self.assertAlmostEqual(second["start"], first["end"])
        self.assertAlmostEqual(second["end"] - second["start"], nr.LEAD + 2 + nr.TAIL + 3)
        self.assertAlmostEqual(self.timeline["total"], second["end"])
        self.assertEqual(sum(lead + tail for lead, tail in self.gaps) + 6 * nr.SR,
                         round(self.timeline["total"] * nr.SR))

    def test_a_bullet_appears_when_its_sentence_starts(self):
        reveal = self.timeline["slides"][0]["reveal"]
        self.assertEqual(reveal[0], 0.0, "the first bullet is there when the slide opens")
        self.assertAlmostEqual(reveal[1], nr.LEAD + 2.0 - nr.ANTICIPATE, places=2)

    def test_a_bullet_without_narration_follows_the_one_before_it(self):
        # Timed by its position in the script it would sit at the end of the speech
        # and appear as the slide leaves.
        reveal = self.timeline["slides"][0]["reveal"]
        self.assertAlmostEqual(reveal[2], reveal[1] + nr.STAGGER)
        self.assertLess(reveal[2], self.timeline["slides"][0]["end"] - 1)

    def test_a_bullet_steps_back_when_the_voice_moves_to_the_next_point(self):
        first = self.timeline["slides"][0]
        self.assertEqual(first["dim"], [first["reveal"][1], None, None],
                         "the last spoken bullet and the one that follows it stay lit together")

    def test_subtitles_are_on_the_same_axis_as_the_audio(self):
        subs = self.timeline["subs"]
        self.assertEqual([t for _, _, t in subs], ["綠茶用八十度的水", "烏龍用九十度的水", "綠茶為什麼怕燙？"])
        self.assertAlmostEqual(subs[0][0], nr.LEAD + 0.1)
        self.assertAlmostEqual(subs[2][0], self.timeline["slides"][1]["start"] + nr.LEAD + 0.1)

    def test_a_slide_with_no_bullets_has_none(self):
        self.assertEqual(self.timeline["slides"][1]["bullets"], [])


class Outputs(unittest.TestCase):
    def test_playlist_lists_every_episode_with_its_length(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = nr.write_playlist(Path(tmp), "tea", [
                {"stem": "01-水溫", "title": "泡茶 1｜水溫", "description": "三種茶", "seconds": 125.4},
                {"stem": "02-時間", "title": "泡茶 2|時間", "description": "", "seconds": 61.0}])
            text = path.read_text(encoding="utf-8")
        self.assertIn("| 1 | `01-水溫` | 泡茶 1｜水溫 | 2:05 | 三種茶 |", text)
        self.assertIn("泡茶 2｜時間", text, "a bar in a title would break the table")
        self.assertIn("合計 3:06", text)

    def test_episodes_are_picked_by_number_or_stem(self):
        files = [Path("01-水溫.json"), Path("02-時間.json"), Path("10-茶具.json")]
        self.assertEqual(nr.pick(files, []), files)
        self.assertEqual(nr.pick(files, ["02", "10-茶具"]), files[1:])
        with self.assertRaises(SystemExit):
            nr.pick(files, ["1"])

    def test_engine_packages_share_one_pinned_version(self):
        # Remotion refuses to render when its packages are at different versions, and a
        # range would let an install drift from the version the composition was checked on.
        deps = json.loads((REPO / "assets/narrate/package.json").read_text(encoding="utf-8"))["dependencies"]
        self.assertEqual(deps["remotion"], deps["@remotion/cli"])
        self.assertRegex(deps["remotion"], r"^\d+\.\d+\.\d+$")
        self.assertIn(deps["remotion"], nr.engine_dir().name)

    def test_the_fonts_the_composition_loads_are_shipped(self):
        main = (REPO / "assets/narrate/src/Main.jsx").read_text(encoding="utf-8")
        for name in nr.FONT_FILES:
            self.assertTrue((nr.FONTS / name).is_file(), name)
            self.assertIn(f"staticFile('{name}')", main)


class Command(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.unit = self.root / "units/01-paper-tea"
        write(self.unit / "WORK.json", {"type": "paper", "title": "茶", "author": "陸羽", "date": "2026-01-01"})
        self.series = self.unit / "videos/review"
        self.env = dict(os.environ, FW_COURSE_ROOT=str(self.root))

    def run_check(self, *args):
        return subprocess.run([sys.executable, str(REPO / "scripts/narrate.py"), *args, "--check"],
                              cwd=self.root, env=self.env, capture_output=True, text=True, timeout=60)

    def files(self):
        return sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*"))

    def test_check_reports_and_writes_nothing(self):
        write(self.series / "01-水溫.json", EPISODE)
        before = self.files()
        r = self.run_check("units/01-paper-tea/videos/review")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("01-水溫: 2 slides", r.stdout)
        self.assertEqual(self.files(), before)

    def test_check_fails_on_markup_and_names_the_author(self):
        bad = json.loads(json.dumps(EPISODE))
        bad["slides"][0]["parts"][0]["say"] = "陸羽說，見 [@lu0760]。"
        write(self.series / "01-水溫.json", bad)
        r = self.run_check("units/01-paper-tea/videos/review")
        self.assertEqual(r.returncode, 1)
        self.assertIn("error: slide 1", r.stdout)
        self.assertIn("warning: the author's name", r.stdout)

    def test_a_unit_is_not_a_series(self):
        r = self.run_check("units/01-paper-tea")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("videos/<name>/", r.stderr)


if __name__ == "__main__":
    unittest.main()
