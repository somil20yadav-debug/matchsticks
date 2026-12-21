"""Matchsticks tests — stdlib unittest, koi bhaari model/render nahi.
Chalao: python -m unittest discover -s tests -v
"""
import json, os, sys, tempfile, unittest
import numpy as np
from scipy.io import wavfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import audio_engine, pipeline, project_tools


def make_project(tmp, scenes=None):
    proj = os.path.join(tmp, "demo")
    os.makedirs(os.path.join(proj, "img", "clean"))
    os.makedirs(os.path.join(proj, "exports"))
    scenes = scenes or [
        {"text": "[ominous] The sky explosion over the forest.", "start": 0, "end": 2.5},
        {"text": "Rain fell on the river in the calm morning.", "start": 2.5, "end": 5.0},
    ]
    with open(os.path.join(proj, "SCENES.tsv"), "w") as f:
        f.write("scene\ttext\tstart\tend\timage_prompt\tcamera\tmood\n")
        for i, s in enumerate(scenes, 1):
            f.write(f"{i}\t{s['text']}\t{s['start']}\t{s['end']}\t\t slow-zoom-in\t\n".replace("\t ", "\t"))
    return proj, scenes


class TestAudio(unittest.TestCase):
    def test_mood(self):
        self.assertEqual(audio_engine.detect_mood("dark ghost in the grave"), "horror")
        self.assertEqual(audio_engine.detect_mood("a calm quiet river"), "calm")
        self.assertEqual(audio_engine.detect_mood("the man walked home"), "neutral")

    def test_sfx_mapping_hadd(self):
        sfx = audio_engine.sfx_for_text("rain and thunder, sword and fire and glass")
        self.assertLessEqual(len(sfx), 2)
        self.assertIn("rain", audio_engine.sfx_for_text("heavy rain fell"))

    def test_emotion(self):
        self.assertEqual(audio_engine.emotion_of("[whisper] listen"), "whisper")
        self.assertIsNone(audio_engine.emotion_of("plain line"))

    def test_ducking(self):
        fs = 8000
        voice = np.concatenate([np.ones(fs) * 0.3, np.zeros(fs)]).astype(np.float32)
        g = audio_engine.duck_gain(voice, fs)
        self.assertLess(g[fs // 2], g[-100])

    def test_loudness_and_mix_qc(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj, scenes = make_project(tmp)
            fs = 22050
            t = np.arange(fs * 5) / fs
            wavfile.write(os.path.join(proj, "VO.wav"), fs,
                          (0.2 * np.sin(2 * np.pi * 140 * t) * 32767).astype(np.int16))
            report = audio_engine.build_mix(os.path.join(proj, "VO.wav"), scenes,
                                            os.path.join(proj, "mix.wav"))
            self.assertTrue(os.path.exists(os.path.join(proj, "mix.wav")))
            self.assertTrue(report["hook_sound"] and report["ducking"])
            self.assertLess(abs(report["loudness_lufs_approx"] + 14), 3.5)
            self.assertEqual(report["scenes"][0]["mood"], "tension")


class TestProjectTools(unittest.TestCase):
    def test_doctor_runs(self):
        self.assertIn(project_tools.doctor(), (0, 1))

    def test_image_order_and_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj, scenes = make_project(tmp)
            check = project_tools.image_order_check(proj, 2)
            self.assertEqual(check["missing"], [1, 2])
            project_tools.mock_images(proj, scenes)
            check = project_tools.image_order_check(proj, 2)
            self.assertTrue(check["ok"], check)

    def test_pack_import_and_version_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj, _ = make_project(tmp)
            pack = {"format": "matchsticks-pack", "version": 1, "title": "T",
                    "scenes": [{"text": "Hello mystery", "duration": 2.0}]}
            p = os.path.join(tmp, "pack.json")
            json.dump(pack, open(p, "w"))
            self.assertEqual(project_tools.import_pack(p, proj)["scenes"], 1)
            pack["version"] = 99
            json.dump(pack, open(p, "w"))
            with self.assertRaises(project_tools.PackError):
                project_tools.import_pack(p, proj)

    def test_style_save_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj, _ = make_project(tmp)
            project_tools.save_style(proj, font="impact", camera="pan")
            style = project_tools.load_style(proj)
            self.assertEqual(style["font"], "impact")
            self.assertEqual(style["camera"], "pan")

    def test_upload_pack_and_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj, _ = make_project(tmp)
            up = project_tools.upload_pack(proj, "My Title")
            self.assertTrue(os.path.exists(up["srt"]))
            self.assertIn("My Title", open(up["upload_txt"]).read())
            path, report = project_tools.write_report(proj)
            self.assertEqual(report["format"], "matchsticks-report")
            self.assertTrue(os.path.exists(path))

    def test_caption_sync_estimate_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj, _ = make_project(tmp)
            rep = project_tools.caption_sync_check(proj)
            self.assertEqual(rep["source"], "scene-estimate")


class TestPipeline(unittest.TestCase):
    def test_make_dry_run_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            slug = os.path.join(tmp, "demo")
            proj, scenes = make_project(tmp)
            res = pipeline.make(slug, mock=True, draft=True, dry_run=True)
            self.assertTrue(res["dry_run"])
            # poora mock make (draft render) — asli e2e saboot
            pipeline.make(slug, mock=True, draft=True)
            exports = os.listdir(os.path.join(proj, "exports"))
            self.assertTrue(any(e.endswith(".mp4") for e in exports), exports)
            self.assertTrue(os.path.exists(os.path.join(proj, "matchsticks_report.json")))
            # resume: dobara chalao, steps skip hone chahiye, error nahi
            pipeline.make(slug, mock=True, draft=True)


if __name__ == "__main__":
    unittest.main()
