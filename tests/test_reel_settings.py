"""Reel format settings: defaults reproduce the locked format exactly,
and every part (badge/title/caption/motion/background) can be changed
per render (CLI flags) or per project (style.json "reel")."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

from PIL import Image  # noqa: E402

import shorts_builder as sb  # noqa: E402
from caption_renderer import CaptionEngine  # noqa: E402

TITLE = "ALREADY YOURS: PART 3"
BADGE = "@echoes.unsealed"


def header_frame(settings=None, badge=BADGE, title=TITLE):
    frame = Image.new("RGB", (1080, 1920), (0, 0, 0))
    sizes = sb.draw_black_header(frame, badge, title, 656,
                                 settings=settings)
    return frame, sizes


def colours(frame, box=(0, 0, 1080, 656)):
    return {c for _, c in frame.crop(box).getcolors(box[2] * box[3])}


class TestDefaultsUnchanged(unittest.TestCase):
    """No setting changed = byte-identical to the locked format."""

    def test_default_settings_are_the_locked_format(self):
        st = sb.resolve_reel_settings()
        self.assertEqual(st["badge_size"], 48)
        self.assertEqual(st["badge_colour"], "#58a6ff")
        self.assertTrue(st["badge_on"] and st["title_on"]
                        and st["motion_on"])
        self.assertIsNone(st["title_size"])  # auto-fit
        self.assertEqual(st["motion_zoom"], 0.07)

    def test_header_default_equals_explicit_defaults(self):
        plain, sizes_plain = header_frame()
        explicit, sizes_explicit = header_frame(
            sb.resolve_reel_settings(dict(sb.DEFAULT_REEL_SETTINGS)))
        self.assertEqual(sizes_plain, sizes_explicit)
        self.assertEqual(plain.tobytes(), explicit.tobytes())

    def test_scene_box_default_equals_explicit_defaults(self):
        img = Image.new("RGB", (1920, 1080))
        for prog in (0.0, 0.5, 1.0):
            for idx in (0, 1):
                self.assertEqual(
                    sb.black_scene_box(img, prog, idx),
                    sb.black_scene_box(
                        img, prog, idx,
                        settings=sb.resolve_reel_settings(
                            dict(sb.DEFAULT_REEL_SETTINGS))))

    def test_reel_frame_default_equals_explicit_defaults(self):
        img = Image.new("RGB", (1920, 1080), (90, 60, 30))
        kw = dict(title=TITLE, caption_words=["already", "yours"],
                  active=1)
        plain = sb.render_reel_frame(img, **kw)
        explicit = sb.render_reel_frame(
            img, settings=sb.resolve_reel_settings(
                dict(sb.DEFAULT_REEL_SETTINGS)), **kw)
        self.assertEqual(plain.tobytes(), explicit.tobytes())


class TestSettingsChangeOutput(unittest.TestCase):
    def test_badge_off_removes_badge(self):
        frame, (badge_size, _) = header_frame(
            sb.resolve_reel_settings({"badge_on": False}))
        self.assertEqual(badge_size, 0)
        self.assertNotIn((0x58, 0xA6, 0xFF), colours(frame))

    def test_badge_text_size_and_colour(self):
        frame, (badge_size, _) = header_frame(
            sb.resolve_reel_settings({"badge_size": 30,
                                      "badge_colour": "#FF0000"}),
            badge="@someoneelse")
        self.assertEqual(badge_size, 30)
        self.assertIn((255, 0, 0), colours(frame))
        self.assertNotIn((0x58, 0xA6, 0xFF), colours(frame))

    def test_title_off_and_fixed_size_and_colour(self):
        frame, (_, title_size) = header_frame(
            sb.resolve_reel_settings({"title_on": False}))
        self.assertEqual(title_size, 0)
        self.assertNotIn((255, 255, 255), colours(frame))

        frame, (_, title_size) = header_frame(
            sb.resolve_reel_settings({"title_size": 40,
                                      "title_colour": "#00FF00"}))
        self.assertEqual(title_size, 40)
        self.assertIn((0, 255, 0), colours(frame))

    def test_motion_off_is_static_and_zoom_amount_scales(self):
        img = Image.new("RGB", (1920, 1080))
        off = sb.resolve_reel_settings({"motion_on": False})
        self.assertEqual(sb.black_scene_box(img, 0.0, 0, settings=off),
                         sb.black_scene_box(img, 1.0, 0, settings=off))
        self.assertEqual(sb.black_scene_box(img, 0.0, 0, settings=off)[0],
                         1080)
        big = sb.resolve_reel_settings({"motion_zoom": 0.2})
        self.assertLess(sb.black_scene_box(img, 0.0, 0, settings=big)[0],
                        sb.black_scene_box(img, 0.0, 0)[0])
        fast = sb.resolve_reel_settings({"motion_speed": 2.0})
        self.assertEqual(sb.black_scene_box(img, 0.5, 0, settings=fast),
                         sb.black_scene_box(img, 1.0, 0))

    def test_caption_and_background_settings_in_reel_frame(self):
        img = Image.new("RGB", (1920, 1080), (90, 60, 30))
        kw = dict(title=TITLE, caption_words=["already", "yours"],
                  active=1)
        custom = sb.render_reel_frame(img, settings=sb.resolve_reel_settings(
            {"background_colour": "#102030", "caption_colour": "#00FFFF",
             "caption_active_colour": "#FF00FF", "caption_size": 40}),
            **kw)
        self.assertEqual(custom.getpixel((5, 5)), (0x10, 0x20, 0x30))
        present = {c for _, c in custom.getcolors(1080 * 1920)}
        self.assertIn((0, 255, 255), present)
        self.assertIn((255, 0, 255), present)
        self.assertNotEqual(custom.tobytes(),
                            sb.render_reel_frame(img, **kw).tobytes())

    def test_caption_engine_colours(self):
        with tempfile.TemporaryDirectory() as d:
            words = os.path.join(d, "WORDS.tsv")
            with open(words, "w", encoding="utf-8") as f:
                f.write("line\tword\tstart\tend\ti\n")
                f.write("1\talready\t0.0\t0.5\t0\n")
                f.write("1\tyours\t0.5\t1.0\t1\n")
            base = Image.new("RGB", (1080, 1920), (0, 0, 0))
            default = CaptionEngine(words, font_size=58, W=1080,
                                    H=1920).render_caption_on_image(
                                        base.copy(), 0.75, y_pos=1600)
            custom = CaptionEngine(
                words, font_size=58, W=1080, H=1920,
                caption_colour="#00FFFF",
                active_colour="#FF00FF").render_caption_on_image(
                    base.copy(), 0.75, y_pos=1600)
            present = {c for _, c in custom.getcolors(1080 * 1920)}
            self.assertIn((0, 255, 255), present)
            self.assertIn((255, 0, 255), present)
            self.assertNotEqual(default.tobytes(), custom.tobytes())


class TestConfigAndFlags(unittest.TestCase):
    def test_style_json_reel_section_and_cli_override_wins(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "style.json"), "w",
                      encoding="utf-8") as f:
                json.dump({"font": "anton",
                           "reel": {"badge_text": "@you",
                                    "badge_colour": "#FF0000",
                                    "motion_on": False}}, f)
            st = sb.resolve_reel_settings(project_dir=d)
            self.assertEqual(st["badge_text"], "@you")
            self.assertEqual(st["badge_colour"], "#FF0000")
            self.assertFalse(st["motion_on"])
            self.assertEqual(st["badge_size"], 48)  # default kept
            st = sb.resolve_reel_settings({"badge_colour": "#00FF00"},
                                          project_dir=d)
            self.assertEqual(st["badge_colour"], "#00FF00")  # CLI wins

    def test_parse_reel_flags(self):
        overrides = sb.parse_reel_flags(
            ["--badge", "@you", "--badge-size", "60", "--no-title",
             "--motion-zoom", "0.12", "--background", "#111111"])
        st = sb.resolve_reel_settings(overrides)
        self.assertEqual(st["badge_text"], "@you")
        self.assertEqual(st["badge_size"], 60)
        self.assertFalse(st["title_on"])
        self.assertEqual(st["motion_zoom"], 0.12)
        self.assertEqual(st["background_colour"], "#111111")

    def test_bad_settings_fail_loudly(self):
        with self.assertRaises(ValueError):
            sb.resolve_reel_settings({"badge_colour": "blue-ish"})
        with self.assertRaises(ValueError):
            sb.resolve_reel_settings({"nonsense": 1})
        with self.assertRaises(ValueError):
            sb.resolve_reel_settings({"motion_zoom": 2})


if __name__ == "__main__":
    unittest.main()
