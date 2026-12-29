"""Retention research settings (Manus, 29 Dec 2026) in Matchsticks."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import project_tools  # noqa: E402
import retention  # noqa: E402
import word_timing  # noqa: E402


def words(text):
    return [{"word": w, "start": i * 0.3, "end": i * 0.3 + 0.25}
            for i, w in enumerate(text.split())]


class RetentionSettingsTest(unittest.TestCase):
    def test_defaults_are_research_values(self):
        s = retention.resolve_retention_settings()
        self.assertEqual(s["hook_proposition_by_seconds"], 0.5)
        self.assertEqual(s["intro_window_seconds"], 30)
        self.assertEqual(s["brand_animation_seconds"], 0)
        self.assertEqual(retention.scene_max_hold("reel", s), 4.0)
        self.assertEqual(retention.scene_max_hold("long", s), 8.0)
        self.assertEqual(retention.scene_max_hold("manga", s), 6.0)
        self.assertEqual(s["thumbnail_width"], 1280)

    def test_style_json_and_override_and_clear_errors(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "style.json"), "w") as f:
                json.dump({"retention": {"scene_max_hold_reel_seconds": 3}},
                          f)
            s = retention.resolve_retention_settings(project_dir=d)
            self.assertEqual(s["scene_max_hold_reel_seconds"], 3.0)
            s = retention.resolve_retention_settings(
                {"scene_max_hold_reel_seconds": 5}, project_dir=d)
            self.assertEqual(s["scene_max_hold_reel_seconds"], 5.0)
        with self.assertRaisesRegex(ValueError, "unknown retention"):
            retention.resolve_retention_settings({"nope": 1})
        with self.assertRaisesRegex(ValueError, "comment_prompt_seconds"):
            retention.resolve_retention_settings(
                {"comment_prompt_seconds": 9})

    def test_chunk_words_two_to_five_and_line_cap(self):
        chunks = retention.chunk_words(words(
            "one two three four five six seven. eight nine"))
        self.assertTrue(all(len(c) <= 5 for c in chunks))
        self.assertEqual([len(c) for c in chunks], [5, 2, 2])
        tail = retention.chunk_words(words("one two three four. five"))
        self.assertEqual(len(tail[-1]), 5)  # one-word tail merged

    def test_hook_and_comment_validators(self):
        self.assertTrue(retention.validate_hook_opening("Hello guys!"))
        self.assertTrue(retention.validate_hook_opening(
            "The door moved.", frame0_is_title_card=True))
        self.assertEqual(retention.validate_hook_opening(
            "The door was already moving."), [])
        with self.assertRaises(ValueError):
            retention.validate_comment_prompt("Comment below!")
        self.assertEqual(retention.validate_comment_prompt(
            "Sahi kiya ya galat — A ya B?"), "Sahi kiya ya galat — A ya B?")
        self.assertIsNotNone(retention.series_render_check(
            retention.DEFAULT_RETENTION_SETTINGS))
        self.assertIsNone(retention.series_render_check(
            {"next_episode_id": 2}))


class WhisperXOptionalTest(unittest.TestCase):
    def test_only_permissive_aligners(self):
        self.assertEqual(word_timing.ALIGN_MODELS["hi"],
                         "ai4bharat/indicwav2vec-hindi")
        self.assertNotIn("pyannote", str(word_timing.ALIGN_MODELS).lower())
        aligned, quality = word_timing.align_words_whisperx(
            "x.wav", words("a b"), language="hinglish")
        self.assertEqual(quality, "fallback")  # honest, no fake precision

    def test_align_is_opt_in_with_injected_aligner(self):
        seen = {}

        def fake_aligner(wav, ws, model_name):
            seen["model"] = model_name
            return ws

        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "VO.wav"), "wb") as f:
                f.write(b"RIFF")

            class W:
                def __init__(self, word, start, end):
                    self.word, self.start, self.end = word, start, end

            class Seg:
                id = 0
                words = [W("door", 0.0, 0.3), W("moved", 0.3, 0.6)]

            class Model:
                def transcribe(self, path, **kw):
                    seen["kw"] = kw
                    return [Seg()], None

            report = word_timing.ensure_word_timing(
                d, model_factory=Model, language="hi",
                initial_prompt="door", align=True, aligner=fake_aligner)
            self.assertEqual(report["timing_quality"], "forced-alignment")
            self.assertEqual(seen["model"], "ai4bharat/indicwav2vec-hindi")
            self.assertEqual(seen["kw"]["language"], "hi")


class PackRetentionTest(unittest.TestCase):
    def test_pack_retention_reaches_upload_metadata(self):
        pack = {"format": "matchsticks-pack", "version": 1,
                "title": "Door", "tags": ["door"],
                "retention": {
                    "comment_prompt": {"pinned_comment": "A ya B?"},
                    "end_hook": {"question": "What next?",
                                 "next_episode_id": 2}},
                "scenes": [{"text": "The door moved.", "duration": 3}]}
        with tempfile.TemporaryDirectory() as d:
            pack_path = os.path.join(d, "pack.json")
            with open(pack_path, "w") as f:
                json.dump(pack, f)
            proj = os.path.join(d, "proj")
            project_tools.import_pack(pack_path, proj)
            meta = json.load(open(os.path.join(proj, "pack_meta.json")))
            self.assertEqual(meta["retention"]["end_hook"]
                             ["next_episode_id"], 2)
            project_tools.upload_pack(proj)
            upload = open(os.path.join(proj, "exports", "upload.txt")).read()
            self.assertIn("PINNED COMMENT", upload)
            self.assertIn("A ya B?", upload)
            qc = project_tools.quality_check(proj)
            self.assertFalse(any("hook:" in w for w in qc["warnings"]))


if __name__ == "__main__":
    unittest.main()
