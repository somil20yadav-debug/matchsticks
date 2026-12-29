"""Whisper caption sync: proven recipe (small, hi, script prompt) with
Roman script words mapped scene by scene onto heard word times.

The model is mocked; the real-model proof is a production run, not a
unit test (it downloads ~484 MB).
"""
import csv
import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import word_timing  # noqa: E402


def make_project(tmp, scenes, style=None):
    proj = os.path.join(tmp, "demo")
    os.makedirs(proj)
    with open(os.path.join(proj, "SCENES.tsv"), "w", encoding="utf-8") as f:
        f.write("scene\ttext\tstart\tend\n")
        for i, text in enumerate(scenes, 1):
            f.write(f"{i}\t{text}\t{(i - 1) * 3}\t{i * 3}\n")
    with open(os.path.join(proj, "VO.wav"), "wb") as f:
        f.write(b"RIFF")
    if style is not None:
        with open(os.path.join(proj, "style.json"), "w") as f:
            json.dump(style, f)
    return proj


def mock_factory(heard, seen):
    def factory(model=None):
        seen["model"] = model

        def transcribe(path, **kw):
            seen["kw"] = kw
            seg = SimpleNamespace(id=0, words=[
                SimpleNamespace(word=" " + w, start=s, end=e)
                for w, s, e in heard])
            return [seg], SimpleNamespace(language="hi")
        return SimpleNamespace(transcribe=transcribe)
    return factory


class WhisperSettingsTest(unittest.TestCase):
    def test_defaults_are_proven_recipe_align_off(self):
        s = word_timing.resolve_whisper_settings()
        self.assertEqual(s, {"enabled": True, "model": "small",
                             "language": "hi", "align": False})

    def test_style_json_and_override_and_clear_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = make_project(tmp, ["ek line"],
                                {"whisper": {"model": "base",
                                             "enabled": False}})
            s = word_timing.resolve_whisper_settings(project_dir=proj)
            self.assertEqual((s["model"], s["enabled"]), ("base", False))
            s = word_timing.resolve_whisper_settings(
                {"language": ""}, project_dir=proj)
            self.assertEqual(s["language"], "")  # auto-detect
        with self.assertRaisesRegex(ValueError, "unknown whisper setting"):
            word_timing.resolve_whisper_settings({"modle": "small"})
        with self.assertRaisesRegex(ValueError, "enabled must be"):
            word_timing.resolve_whisper_settings({"enabled": "yes"})
        with self.assertRaisesRegex(ValueError, "model must be"):
            word_timing.resolve_whisper_settings({"model": ""})


class RomanMappingTest(unittest.TestCase):
    def test_devanagari_heard_roman_caption_scene_wise(self):
        heard = [("भैया", 0.0, 0.44), ("वो", 0.44, 1.12),
                 ("आदमी", 1.12, 1.52), ("मेरा", 1.52, 2.08),
                 ("रात", 3.36, 3.74), ("के", 3.74, 3.86),
                 ("बारह", 3.86, 4.28)]
        seen = {}
        with tempfile.TemporaryDirectory() as tmp:
            proj = make_project(tmp, ["bhaiya woh aadmi mera",
                                      "Raat ke baarah"])
            report = word_timing.ensure_word_timing(
                proj, model_factory=mock_factory(heard, seen))
            self.assertEqual(report["source"], "whisper-words", report)
            self.assertTrue(report["mapped"])
            self.assertEqual((report["model"], report["language"]),
                             ("small", "hi"))
            # Script went in as the prompt, language hi, model small.
            self.assertEqual(seen["model"], "small")
            self.assertEqual(seen["kw"]["language"], "hi")
            self.assertIn("bhaiya woh aadmi mera", seen["kw"]
                          ["initial_prompt"])
            with open(os.path.join(proj, "WORDS.tsv"),
                      encoding="utf-8") as f:
                rows = list(csv.DictReader(f, delimiter="\t"))
            self.assertEqual([r["word"] for r in rows],
                             "bhaiya woh aadmi mera Raat ke baarah".split())
            self.assertEqual([(r["line"], r["i"]) for r in rows],
                             [("1", "0"), ("1", "1"), ("1", "2"), ("1", "3"),
                              ("2", "0"), ("2", "1"), ("2", "2")])
            self.assertAlmostEqual(float(rows[1]["start"]), 0.44)
            self.assertAlmostEqual(float(rows[4]["start"]), 3.36)

    def test_count_mismatch_interpolates_monotonic(self):
        heard = [("ek", 0.0, 0.5), ("do", 1.0, 1.5), ("teen", 2.0, 2.6)]
        lines = [{"text": "one two three four five",
                  "words": "one two three four five".split()}]
        heard_rows = [{"line": "0", "i": str(i), "start": f"{s:.3f}",
                       "end": f"{e:.3f}", "word": w}
                      for i, (w, s, e) in enumerate(heard)]
        out = word_timing.map_script_words(heard_rows, lines)
        starts = [float(w["start"]) for w in out]
        self.assertEqual(starts, sorted(starts))
        self.assertAlmostEqual(starts[0], 0.0)
        self.assertAlmostEqual(float(out[-1]["end"]), 2.6)
        self.assertTrue(all(float(w["end"]) > float(w["start"])
                            for w in out))

    def test_script_lines_strip_speaker_and_tags(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "SCRIPT.md"), "w",
                      encoding="utf-8") as f:
                f.write("# title\nLadki: [whisper] bhaiya woh aadmi\n")
            lines = word_timing.read_script_lines(tmp)
            self.assertEqual(lines[0]["words"],
                             ["bhaiya", "woh", "aadmi"])


    def test_hallucinated_filler_words_dropped(self):
        # Real run over BGM/pauses heard bare "ौ" marks and a
        # zero-duration prompt echo; neither may reach WORDS.tsv.
        heard = [("ौ", 0.0, 0.2), ("bhaiya", 0.2, 0.48),
                 ("woh", 0.48, 1.1), ("bhaiya", 7.98, 7.98)]
        seen = {}
        with tempfile.TemporaryDirectory() as tmp:
            proj = make_project(tmp, ["bhaiya woh"])
            report = word_timing.ensure_word_timing(
                proj, model_factory=mock_factory(heard, seen))
            self.assertEqual(report["heard_words"], 2)
            words = word_timing.load_words(
                os.path.join(proj, "WORDS.tsv"))
            self.assertEqual([w["word"] for w in words],
                             ["bhaiya", "woh"])
            self.assertAlmostEqual(words[0]["start"], 0.2)


class FallbackTest(unittest.TestCase):
    def test_disabled_setting_is_loud_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = make_project(tmp, ["ek line"],
                                {"whisper": {"enabled": False}})
            report = word_timing.ensure_word_timing(
                proj, model_factory=lambda: 1 / 0)
            self.assertEqual(report["source"], "scene-estimate")
            self.assertIn("CAPTION SYNC OFF", report["warning"])
            self.assertFalse(os.path.exists(
                os.path.join(proj, "WORDS.tsv")))

    def test_model_failure_is_loud_fallback_not_crash(self):
        def boom(model=None):
            raise RuntimeError("download failed")
        with tempfile.TemporaryDirectory() as tmp:
            proj = make_project(tmp, ["ek line"])
            report = word_timing.ensure_word_timing(
                proj, model_factory=boom)
            self.assertEqual(report["source"], "scene-estimate")
            self.assertIn("CAPTION SYNC FALLBACK", report["warning"])
            self.assertIn("download failed", report["warning"])

    def test_align_stays_off_by_default(self):
        heard = [("door", 0.0, 0.3), ("moved", 0.3, 0.6)]
        seen = {}
        with tempfile.TemporaryDirectory() as tmp:
            proj = make_project(tmp, ["door moved"])
            report = word_timing.ensure_word_timing(
                proj, model_factory=mock_factory(heard, seen),
                aligner=lambda *a: 1 / 0)
            self.assertEqual(report["timing_quality"],
                             "whisper-timestamps")


if __name__ == "__main__":
    unittest.main()
