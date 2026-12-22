"""v1.3.0 tests: automatic word timing, reel layout v2, scene cap.

Run: python -m unittest discover -s tests -v
The whisper model is mocked (faster-whisper is an optional dependency);
the mock proves WORDS.tsv is written by the pipeline/render path itself
and that live-caption timing comes from those exact word times.
"""
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace

import numpy as np
from PIL import Image
from scipy.io import wavfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import project_tools  # noqa: E402
import scene_timing  # noqa: E402
import shorts_builder  # noqa: E402
import simple_render  # noqa: E402
import word_timing  # noqa: E402


def make_project(tmp, scenes=None):
    proj = os.path.join(tmp, "demo")
    os.makedirs(os.path.join(proj, "img", "clean"))
    os.makedirs(os.path.join(proj, "exports"))
    scenes = scenes or [
        {"text": "Your boss laughs at your car", "start": 0, "end": 3.0},
        {"text": "Then the office went silent", "start": 3.0, "end": 6.0},
    ]
    with open(os.path.join(proj, "SCENES.tsv"), "w") as f:
        f.write("scene\ttext\tstart\tend\timage_prompt\tcamera\tmood\n")
        for i, s in enumerate(scenes, 1):
            f.write(f"{i}\t{s['text']}\t{s['start']}\t{s['end']}\t\t"
                    f"slow-zoom-in\t\n")
    for i in range(1, len(scenes) + 1):
        Image.new("RGB", (640, 360), (30 + i * 40, 60, 90)).save(
            os.path.join(proj, "img", "clean", f"s{i:02d}.jpg"))
    fs = 22050
    t = np.arange(fs * 6) / fs
    wavfile.write(os.path.join(proj, "VO.wav"), fs,
                  (0.2 * np.sin(2 * np.pi * 140 * t) * 32767).astype(np.int16))
    return proj, scenes


# Word times deliberately uneven: scene-estimate would light "boss" at
# ~0.5s and "laughs" at ~1.0s; exact timing says 1.6s and 2.2s.
MOCK_WORDS = [("Your", 0.10, 0.40), ("boss", 1.60, 1.90),
              ("laughs", 2.20, 2.60), ("at", 2.65, 2.80),
              ("your", 2.82, 2.90), ("car", 2.92, 3.00),
              ("Then", 3.20, 3.50), ("the", 3.55, 3.70),
              ("office", 3.80, 4.40), ("went", 4.50, 4.90),
              ("silent", 5.00, 5.80)]


def mock_model_factory():
    seg = SimpleNamespace(
        id=0, words=[SimpleNamespace(word=" " + w, start=s, end=e)
                     for w, s, e in MOCK_WORDS])
    return SimpleNamespace(transcribe=lambda path, word_timestamps=True:
                           ([seg], SimpleNamespace(language="en")))


class TestWordTiming(unittest.TestCase):
    def test_ensure_generates_words_tsv_with_mocked_whisper(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj, _ = make_project(tmp)
            self.assertFalse(os.path.exists(os.path.join(proj, "WORDS.tsv")))
            report = word_timing.ensure_word_timing(
                proj, model_factory=mock_model_factory)
            self.assertTrue(report["generated"], report)
            self.assertEqual(report["source"], "whisper-words")
            self.assertEqual(report["words"], len(MOCK_WORDS))
            words = word_timing.load_words(os.path.join(proj, "WORDS.tsv"))
            self.assertEqual([w["word"] for w in words],
                             [w for w, _, _ in MOCK_WORDS])
            self.assertAlmostEqual(words[1]["start"], 1.60)
            # Second call: fresh file is reused, model not needed again.
            again = word_timing.ensure_word_timing(
                proj, model_factory=lambda: 1 / 0)
            self.assertFalse(again["generated"])

    def test_missing_faster_whisper_is_clear_error_and_loud_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj, _ = make_project(tmp)
            if word_timing.faster_whisper_available():
                self.skipTest("faster-whisper installed in this environment")
            with self.assertRaises(word_timing.WordTimingUnavailable) as ctx:
                word_timing.transcribe_words(os.path.join(proj, "VO.wav"))
            self.assertIn("pip install faster-whisper", str(ctx.exception))
            report = word_timing.ensure_word_timing(proj)
            self.assertEqual(report["source"], "scene-estimate")
            self.assertIn("CAPTION SYNC FALLBACK", report["warning"])
            check = project_tools.caption_sync_check(proj)
            self.assertEqual(check["source"], "scene-estimate")
            self.assertFalse(check["ok"])
            self.assertIn("CAPTION SYNC FALLBACK", check["warning"])
            qc = project_tools.quality_check(proj)
            self.assertTrue(any("CAPTION SYNC FALLBACK" in w
                                for w in qc["warnings"]), qc["warnings"])

    def test_stale_words_regenerated_when_voice_newer(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj, _ = make_project(tmp)
            word_timing.ensure_word_timing(proj,
                                           model_factory=mock_model_factory)
            vo = os.path.join(proj, "VO.wav")
            words_path = os.path.join(proj, "WORDS.tsv")
            os.utime(vo, (os.path.getmtime(words_path) + 10,) * 2)
            self.assertFalse(word_timing.words_are_fresh(proj))
            report = word_timing.ensure_word_timing(
                proj, model_factory=mock_model_factory)
            self.assertTrue(report["generated"])

    def test_caption_active_word_uses_exact_timing_not_estimate(self):
        scene_words = [{"word": w, "start": s, "end": e}
                       for w, s, e in MOCK_WORDS[:6]]
        caption = " ".join(w["word"] for w in scene_words)
        # t=1.7: exact timing lights "boss" (index 1). The old estimate
        # (progress 1.7/3.0 of 6 words) would light index 3.
        _, active, _ = simple_render._caption_state(
            scene_words, caption, 1.7, progress=1.7 / 3.0)
        self.assertEqual(active, 1)
        # Gap between words: nothing lit, phrase stays.
        _, active, chunk = simple_render._caption_state(
            scene_words, caption, 1.0, progress=1.0 / 3.0)
        self.assertEqual((active, chunk), (-1, 0))
        # Fallback estimate still works when no timing exists.
        _, active, _ = simple_render._caption_state(
            [], caption, 1.7, progress=1.7 / 3.0)
        self.assertEqual(active, 3)

    def test_render_auto_generates_words_and_reports_exact_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj, scenes = make_project(tmp)
            out = simple_render.render(
                proj, [dict(s, camera="slow-zoom-in") for s in scenes],
                preset="long", draft=True, workers=1,
                word_model_factory=mock_model_factory)
            self.assertTrue(os.path.exists(os.path.join(proj, "WORDS.tsv")))
            self.assertEqual(out["caption_source"], "whisper-words")
            self.assertIsNone(out["caption_warning"])
            self.assertTrue(out["word_timing"]["generated"])
            self.assertTrue(os.path.exists(out["path"]))


class TestReelLayout(unittest.TestCase):
    def test_reel_frame_zones(self):
        img = Image.new("RGB", (1920, 1080), (200, 60, 40))
        frame = shorts_builder.render_reel_frame(
            img, title="Your boss laughed at your car",
            caption_words=["then", "one", "day", "silence"], active=2)
        self.assertEqual(frame.size, (1080, 1920))
        arr = np.asarray(frame).astype(int)
        zones = {"title": shorts_builder.REEL_TITLE_ZONE,
                 "image": shorts_builder.REEL_IMAGE_ZONE,
                 "caption": shorts_builder.REEL_CAPTION_ZONE}
        # Zones tile the frame top-to-bottom without overlap.
        self.assertEqual(zones["title"][3], zones["image"][1])
        self.assertEqual(zones["image"][3], zones["caption"][1])
        self.assertEqual(zones["caption"][3], 1920)
        for name, (x0, y0, x1, y1) in zones.items():
            zone = arr[y0:y1, x0:x1]
            self.assertGreater(zone.std(), 5, f"{name} zone looks empty")
        # Title + caption zones contain bright text pixels on dark bg.
        for name in ("title", "caption"):
            x0, y0, x1, y1 = zones[name]
            bright = (arr[y0:y1, x0:x1].max(axis=2) > 200).mean()
            self.assertGreater(bright, 0.005, f"{name} zone has no text")
        # Image zone is dominated by the (red) scene image, blur-fit.
        x0, y0, x1, y1 = zones["image"]
        centre = arr[(y0 + y1) // 2, x0:x1]
        self.assertGreater(centre[:, 0].mean(), 120)
        # Live caption word is yellow somewhere in the caption zone.
        x0, y0, x1, y1 = zones["caption"]
        cap = arr[y0:y1, x0:x1]
        yellow = (cap[:, :, 0] > 200) & (cap[:, :, 1] > 160) \
            & (cap[:, :, 2] < 110)
        self.assertTrue(yellow.any(), "live word must be yellow")

    def test_reel_panel_blur_fit_no_crop(self):
        # A tall image must fit whole inside the middle zone (contain),
        # with blurred fill at the sides instead of a crop.
        img = Image.new("RGB", (600, 1200), (40, 180, 60))
        panel = shorts_builder.reel_image_panel(img)
        zw = shorts_builder.REEL_IMAGE_ZONE[2]
        zh = shorts_builder.REEL_IMAGE_ZONE[3] \
            - shorts_builder.REEL_IMAGE_ZONE[1]
        self.assertEqual(panel.size, (zw, zh))
        arr = np.asarray(panel).astype(int)
        self.assertGreater(arr[zh // 2, zw // 2, 1], 120)  # green centre


class TestSceneCap(unittest.TestCase):
    LONG = {"text": "One two three four five six seven. Eight nine ten "
                    "eleven twelve thirteen fourteen. Fifteen sixteen "
                    "seventeen eighteen nineteen twenty.",
            "start": 0.0, "end": 11.0, "camera": "slow-zoom-in"}

    def test_auto_split_under_cap_keeps_image_and_text(self):
        pieces, splits = scene_timing.split_scenes([dict(self.LONG)])
        self.assertEqual(splits, 1)
        self.assertEqual(len(pieces), 2)
        for piece in pieces:
            self.assertLessEqual(piece["end"] - piece["start"],
                                 scene_timing.MAX_SCENE_SECONDS)
            self.assertEqual(piece["image_index"], 1)
        self.assertEqual(pieces[0]["start"], 0.0)
        self.assertEqual(pieces[-1]["end"], 11.0)
        joined = " ".join(p["text"] for p in pieces)
        self.assertEqual(joined.split(), self.LONG["text"].split())
        # Fresh camera on the second sub-scene: the shot visibly changes.
        self.assertNotEqual(pieces[0]["camera"], pieces[1]["camera"])

    def test_short_scene_untouched_and_unsafe_split_kept(self):
        short = {"text": "Quick beat here now", "start": 0, "end": 3.0}
        pieces, splits = scene_timing.split_scenes([short])
        self.assertEqual((len(pieces), splits), (1, 0))
        # 9s but only two words: splitting would stutter captions.
        sparse = {"text": "Silence falls", "start": 0, "end": 9.0}
        pieces, splits = scene_timing.split_scenes([sparse])
        self.assertEqual((len(pieces), splits), (1, 0))
        suggestion = scene_timing.split_suggestion(sparse, 3)
        self.assertIn("too little text to auto-split safely", suggestion)

    def test_split_cuts_snap_to_word_starts(self):
        words = [{"word": f"w{i}", "start": i * 0.55, "end": i * 0.55 + 0.4}
                 for i in range(20)]
        pieces, _ = scene_timing.split_scenes([dict(self.LONG)],
                                              word_timings=words)
        cut = pieces[0]["end"]
        self.assertTrue(any(abs(cut - w["start"]) < 1e-6 for w in words),
                        f"cut {cut} is not on a spoken word start")

    def test_qc_flags_long_scene_with_split_suggestion(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj, _ = make_project(tmp, scenes=[dict(self.LONG)])
            qc = project_tools.quality_check(proj)
            self.assertEqual(qc["long_scenes"], [1])
            self.assertEqual(qc["scene_cap_seconds"], 6.0)
            self.assertTrue(any("auto-split into 2 sub-scenes" in w
                                for w in qc["warnings"]), qc["warnings"])


if __name__ == "__main__":
    unittest.main()
