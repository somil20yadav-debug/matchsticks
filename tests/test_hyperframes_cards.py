"""HyperFrames cards are optional: HTML writing needs no Node, rendering
fails with a plain message when Node/npx/FFmpeg are missing, and doctor
reports the row without failing on it. No real render in tests (slow)."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import hyperframes_cards as hf


class TitleCardTest(unittest.TestCase):
    def test_title_card_escapes_and_registers_timeline(self):
        page = hf.title_card_html("OHMI <b>", subtitle="15 years", kicker="Part 1")
        self.assertIn("OHMI &lt;b&gt;", page)
        self.assertIn("15 years", page)
        self.assertIn('window.__timelines["main"]', page)
        self.assertIn('data-width="1920"', page)

    def test_duration_is_capped_to_cards(self):
        with self.assertRaises(ValueError):
            hf.title_card_html("Long film", duration=60)


class CounterCardTest(unittest.TestCase):
    def test_counter_ticks_every_value(self):
        page = hf.counter_card_html("YEAR", 1, 15, caption="EK HI CELL.")
        for n in (1, 7, 15):
            self.assertIn(f'<div class="num">{n}</div>', page)
        self.assertIn("EK HI CELL.", page)
        self.assertIn('data-height="1920"', page)

    def test_counter_rejects_huge_ranges(self):
        with self.assertRaises(ValueError):
            hf.counter_card_html("MONEY", 0, 100000)


class AvailabilityTest(unittest.TestCase):
    def test_missing_node_is_reported_not_raised(self):
        with mock.patch.object(hf.shutil, "which", return_value=None):
            info = hf.availability()
            self.assertFalse(info["ok"])
            self.assertTrue(any("Node" in p for p in info["problems"]))
            name, ok, _detail, fix = hf.doctor_row()
            self.assertTrue(name.startswith("optional"))
            self.assertFalse(ok)
            self.assertIn("without it", fix)

    def test_render_without_node_raises_plain_message(self):
        with mock.patch.object(hf.shutil, "which", return_value=None):
            with self.assertRaises(hf.HyperFramesUnavailable) as ctx:
                hf.render_composition("/tmp/nope", "/tmp/nope.mp4")
            self.assertIn("Matchsticks itself works without it", str(ctx.exception))


class WriteCompositionTest(unittest.TestCase):
    def test_writes_renderable_project(self):
        with tempfile.TemporaryDirectory() as d:
            hf.write_composition(d, hf.title_card_html("TEST"), name="t")
            for f in ("index.html", "hyperframes.json", "package.json", "meta.json"):
                self.assertTrue(os.path.exists(os.path.join(d, f)), f)
            with open(os.path.join(d, "package.json")) as fh:
                self.assertIn(hf.HYPERFRAMES_CLI, fh.read())


if __name__ == "__main__":
    unittest.main()
