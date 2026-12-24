"""Manga reel mode: auto layout never makes a square panel, panels stay
inside the margin, lines/word timing parse cleanly, and the defaults are
neutral starting values only, no preset format (every part changeable
via flags/style.json, and changing a setting changes the output)."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

from PIL import Image  # noqa: E402

import manga_reel as mr  # noqa: E402


class TestLayout(unittest.TestCase):
    def test_no_square_panels_any_scene_count(self):
        for n in range(1, 31):
            for tbc in (True, False):
                for page in mr.plan_pages(n, to_be_continued=tbc):
                    for _, (x, y, w, h) in page:
                        self.assertNotEqual(w, h, f"n={n} square {(x, y, w, h)}")
                        self.assertFalse(0.9 < w / h < 1.1,
                                         f"n={n} square-ish {(x, y, w, h)}")

    def test_panels_inside_margin_and_no_overlap(self):
        for n in range(1, 31):
            plan = mr.plan_pages(n)
            seen = []
            for page in plan:
                boxes = [box for _, box in page]
                for x, y, w, h in boxes:
                    self.assertGreaterEqual(x, mr.MARGIN)
                    self.assertGreaterEqual(y, mr.MARGIN)
                    self.assertLessEqual(x + w, mr.W - mr.MARGIN)
                    self.assertLessEqual(y + h, mr.H - mr.MARGIN)
                for i, (x1, y1, w1, h1) in enumerate(boxes):
                    for x2, y2, w2, h2 in boxes[i + 1:]:
                        overlap = (x1 < x2 + w2 and x2 < x1 + w1
                                   and y1 < y2 + h2 and y2 < y1 + h1)
                        self.assertFalse(overlap, f"n={n} overlap")
                seen.extend(s for s, _ in page)
            self.assertEqual(seen, list(range(n)))

    def test_mix_of_wide_and_tall(self):
        plan = mr.plan_pages(10)
        widths = {box[2] for page in plan for _, box in page}
        self.assertIn(mr.PAGE_W, widths)   # wide panels
        self.assertIn(mr.COL_W, widths)    # tall half-width panels

    def test_page_counts(self):
        self.assertEqual([len(p) for p in mr.plan_pages(10)], [2, 3, 3, 2])
        self.assertEqual(len(mr.plan_pages(22)), 8)
        self.assertEqual(len(mr.plan_pages(1)), 1)
        self.assertEqual(len(mr.plan_pages(2)), 1)
        with self.assertRaises(ValueError):
            mr.plan_pages(0)

    def test_custom_margin_gutter_still_no_square(self):
        plan = mr.plan_pages(9, margin=64, gutter=30)
        for page in plan:
            for _, (x, y, w, h) in page:
                self.assertGreaterEqual(x, 64)
                self.assertLessEqual(x + w, mr.W - 64)
                self.assertFalse(0.9 < w / h < 1.1)


class TestLinesAndTiming(unittest.TestCase):
    def test_parse_lines(self):
        lines = mr.parse_lines(
            "null|It burned... on her too.\n\n# comment\ngirl|Stay with me.\n"
            "A narration line without a speaker\n")
        self.assertEqual(lines, [("null", "It burned... on her too."),
                                 ("girl", "Stay with me."),
                                 ("narrator",
                                  "A narration line without a speaker")])

    def test_word_timings_cover_slot_in_order(self):
        words = mr.word_timings("One thread. Two wrists.", 1.0, 3.0)
        self.assertEqual([w for w, _, _ in words],
                         ["One", "thread", "Two", "wrists"])
        self.assertAlmostEqual(words[0][1], 1.0)
        self.assertAlmostEqual(words[-1][2], 3.0)
        for (_, s1, e1), (_, s2, _) in zip(words, words[1:]):
            self.assertLess(s1, e1)
            self.assertAlmostEqual(e1, s2)

    def test_panel_caption_shortens(self):
        cap = mr.panel_caption("Everyone who sees me... dies tonight, Ira.")
        self.assertLessEqual(len(cap), 32)
        self.assertEqual(cap, cap.upper())

    def test_emotional_pause_longer(self):
        self.assertGreater(mr.line_pause("Wait..."), mr.line_pause("Wait."))
        self.assertGreater(mr.line_pause("Why?"), mr.line_pause("Why."))


class TestSettings(unittest.TestCase):
    def test_starting_values_are_neutral_fallbacks(self):
        st = mr.resolve_manga_settings()
        self.assertEqual(st["page_colour"], "#F3EFE6")   # cream (243,239,230)
        self.assertEqual(mr._hex(st["page_colour"]), mr.CREAM)
        self.assertEqual((st["margin"], st["gutter"]), (36, 22))
        self.assertEqual(st["panel_border"], 6)
        self.assertTrue(st["header_on"] and st["to_be_continued"]
                        and st["caption_on"] and st["panel_captions_on"])
        self.assertEqual(st["to_be_continued_text"], "TO BE CONTINUED")
        self.assertEqual(st["caption_active_colour"], "#FFD02A")
        self.assertEqual(st["pop_speed"], 1.0)
        self.assertEqual((st["crf"], st["maxrate"], st["audio_bitrate"]),
                         (15, "20M", "256k"))
        self.assertEqual(st["rain_gain_db"], -40.0)
        self.assertEqual(st["bgm_duck_db"], 8.5)

    def test_changing_settings_changes_output(self):
        scenes = [Image.new("RGB", (576, 1024), (i * 20, 40, 60))
                  for i in range(5)]
        lines = [("null", f"Line number {i} here.") for i in range(5)]
        plan = mr.plan_pages(5)
        base = mr.compose_pages(scenes, lines, plan, "THREAD", "PART 4")
        restyled = mr.compose_pages(
            scenes, lines, plan, "THREAD", "PART 4",
            settings={"page_colour": "#FFFFFF", "header_on": False,
                      "to_be_continued_text": "THE END",
                      "panel_border": 2})
        self.assertNotEqual([p.tobytes() for p in base],
                            [p.tobytes() for p in restyled])
        # margin/gutter settings reshape the layout itself
        wide = mr.plan_pages(5, margin=90, gutter=40)
        self.assertNotEqual(plan, wide)

    def test_flags_and_style_json(self):
        overrides, extras = mr.parse_manga_flags(
            ["--title", "X", "--margin", "48", "--no-tbc",
             "--page-colour", "#FFFFFF", "--bgm-volume", "-20",
             "--bgm", "track.mp3", "--shimmer-at", "3,7"])
        st = mr.resolve_manga_settings(overrides)
        self.assertEqual((st["title"], st["margin"]), ("X", 48))
        self.assertFalse(st["to_be_continued"])
        self.assertEqual(st["bgm_gain_db"], -20.0)
        self.assertEqual(extras["shimmer_at"], [3, 7])
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "style.json"), "w") as f:
                json.dump({"manga": {"margin": 60, "pop_speed": 1.4}}, f)
            st = mr.resolve_manga_settings({"margin": 48}, project_dir=tmp)
            self.assertEqual(st["margin"], 48)      # flag wins
            self.assertEqual(st["pop_speed"], 1.4)  # style.json fills rest

    def test_bad_setting_clear_error(self):
        with self.assertRaises(ValueError):
            mr.resolve_manga_settings({"bogus": 1})
        with self.assertRaises(ValueError):
            mr.resolve_manga_settings({"page_colour": "cream"})
        with self.assertRaises(ValueError):
            mr.resolve_manga_settings({"pop_speed": 0})


if __name__ == "__main__":
    unittest.main()
