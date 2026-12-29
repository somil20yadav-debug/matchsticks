"""Clear errors: a wrong setting or project must say what is wrong and
what shape was expected, never leak a bare int()/float() message."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import manga_reel as mr  # noqa: E402
import shorts_builder as sb  # noqa: E402


class TestClearErrors(unittest.TestCase):
    def test_reel_bad_number_names_the_setting(self):
        with self.assertRaises(ValueError) as ctx:
            sb.resolve_reel_settings({"badge_size": "abc"})
        self.assertIn("badge_size", str(ctx.exception))
        with self.assertRaises(ValueError) as ctx:
            sb.resolve_reel_settings({"motion_zoom": "fast"})
        self.assertIn("motion_zoom", str(ctx.exception))

    def test_manga_bad_number_and_flag_shape_name_the_setting(self):
        with self.assertRaises(ValueError) as ctx:
            mr.resolve_manga_settings({"margin": "abc"})
        self.assertIn("margin", str(ctx.exception))
        with self.assertRaises(ValueError) as ctx:
            mr.resolve_manga_settings({"pop_speed": "fast"})
        self.assertIn("pop_speed", str(ctx.exception))
        for argv, flag in ((["--focus", "bogus"], "--focus"),
                           (["--hold", "bogus"], "--hold"),
                           (["--shimmer-at", "x"], "--shimmer-at")):
            with self.assertRaises(ValueError) as ctx:
                mr.parse_manga_flags(argv)
            self.assertIn(flag, str(ctx.exception))

    def test_style_json_section_must_be_an_object(self):
        with tempfile.TemporaryDirectory() as tmp:
            for section, resolve in (("reel", sb.resolve_reel_settings),
                                     ("manga", mr.resolve_manga_settings)):
                with open(os.path.join(tmp, "style.json"), "w") as f:
                    json.dump({section: "not-an-object"}, f)
                with self.assertRaises(ValueError) as ctx:
                    resolve(project_dir=tmp)
                self.assertIn(section, str(ctx.exception))

    def test_missing_project_error_is_clear(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = os.path.join(tmp, "no-such-project")
            with self.assertRaises(FileNotFoundError) as ctx:
                mr.build_manga_reel(missing)
            self.assertIn("no scene images", str(ctx.exception))
            self.assertIn(missing, str(ctx.exception))
        with self.assertRaises(SystemExit) as ctx:
            sb.build_short_video("no-such-project-xyz-123")
        self.assertIn("not found", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
