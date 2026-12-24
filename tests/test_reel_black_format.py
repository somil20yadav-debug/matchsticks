"""Black-mode reel format lock (23 Dec): readable badge, big auto-fit
title, gentle zoom that never crops the 16:9 scene."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

from PIL import Image, ImageDraw  # noqa: E402

import shorts_builder  # noqa: E402
from caption_renderer import resolve_font  # noqa: E402


class TestBlackHeader(unittest.TestCase):
    def test_badge_font_resolves_on_linux_at_phone_size(self):
        font = resolve_font("bahnschrift", shorts_builder.BADGE_SIZE)
        # Real bold sans, not the tiny bitmap default.
        self.assertGreater(font.getlength("@echoes.unsealed"), 300)

    def test_short_title_renders_big(self):
        frame = Image.new("RGB", (1080, 1920), (0, 0, 0))
        draw = ImageDraw.Draw(frame)
        font, lines, size = shorts_builder.fit_title(
            draw, "ALREADY YOURS: PART 3")
        self.assertGreaterEqual(size, 84)
        self.assertEqual(len(lines), 1)
        self.assertLessEqual(draw.textlength(lines[0], font=font),
                             shorts_builder.TITLE_MAX_W)

    def test_long_title_wraps_and_fits(self):
        frame = Image.new("RGB", (1080, 1920), (0, 0, 0))
        draw = ImageDraw.Draw(frame)
        font, lines, size = shorts_builder.fit_title(
            draw, "POV YOUR WIFE LEFT YOU FOR A RICH MAN PART 3")
        self.assertLessEqual(len(lines), 2)
        for line in lines:
            self.assertLessEqual(draw.textlength(line, font=font),
                                 shorts_builder.TITLE_MAX_W)

    def test_header_draws_blue_badge_and_white_title(self):
        frame = Image.new("RGB", (1080, 1920), (0, 0, 0))
        badge_size, title_size = shorts_builder.draw_black_header(
            frame, "@echoes.unsealed", "ALREADY YOURS: PART 3", 656)
        self.assertEqual(badge_size, 48)
        self.assertGreaterEqual(title_size, 84)
        colours = frame.crop((0, 0, 1080, 656)).getcolors(1080 * 656)
        present = {c for _, c in colours}
        self.assertIn((0x58, 0xA6, 0xFF), present)
        self.assertIn((255, 255, 255), present)


class TestBlackSceneMotion(unittest.TestCase):
    def setUp(self):
        self.img = Image.new("RGB", (1920, 1080), (90, 60, 30))

    def test_zoom_moves_but_never_crops(self):
        start = shorts_builder.black_scene_box(self.img, 0.0, 0)
        end = shorts_builder.black_scene_box(self.img, 1.0, 0)
        self.assertNotEqual(start[:2], end[:2])  # motion exists
        for w, h, x, y in (start, end):
            self.assertLessEqual(w, 1080)
            self.assertLessEqual(h, 608)
            self.assertGreaterEqual(x, 0)
            self.assertGreaterEqual(y, 0)
        self.assertEqual(end[0], 1080)  # ends at full uncropped width

    def test_odd_scene_pulls_back(self):
        start = shorts_builder.black_scene_box(self.img, 0.0, 1)
        end = shorts_builder.black_scene_box(self.img, 1.0, 1)
        self.assertGreater(start[0], end[0])


if __name__ == "__main__":
    unittest.main()
