"""One-command make + batch queue + resume. Steps are remembered in a state file."""
import json, os, subprocess, sys
import numpy as np
from scipy.io import wavfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audio_engine, project_tools, simple_render, word_timing
from project_resolver import resolve_project_dir

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STEPS = ["story", "images", "voice", "captions", "audio", "render", "upload", "report"]


def _state(project_dir):
    path = os.path.join(project_dir, ".matchsticks_state.json")
    return json.load(open(path)) if os.path.exists(path) else {"done": []}


def _save_state(project_dir, state):
    with open(os.path.join(project_dir, ".matchsticks_state.json"), "w") as f:
        json.dump(state, f, indent=2)


def _mock_voice(project_dir, scenes):
    """Demo placeholder voice (tone) — not a real voice, clearly labelled."""
    fs = 22050
    total = scenes[-1]["end"] if scenes else 5
    t = np.arange(int(fs * total)) / fs
    # speech-like rhythm: 130Hz hum, pauses at scenes
    wave = 0.12 * np.sin(2 * np.pi * 130 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 2.2 * t))
    for sc in scenes:
        i0, i1 = int(sc["end"] * fs) - int(0.25 * fs), int(sc["end"] * fs)
        wave[max(0, i0):i1] *= 0.05
    wavfile.write(os.path.join(project_dir, "VO.wav"), fs,
                  (wave * 32767).astype(np.int16))


def make(slug, topic=None, script_file=None, pack=None, mock=False, draft=False,
         preset="long", engine="edge", dry_run=False, force=False):
    project_dir = resolve_project_dir(slug)
    os.makedirs(os.path.join(project_dir, "img", "clean"), exist_ok=True)
    os.makedirs(os.path.join(project_dir, "exports"), exist_ok=True)
    state = {"done": []} if force else _state(project_dir)
    plan = []
    for step in STEPS:
        skip = step in state["done"] and not force
        plan.append((step, "skip (already done)" if skip else "will run"))
    print(f"MAKE {slug} -> {project_dir}")
    for step, how in plan:
        print(f"  [{step}] {how}")
    if dry_run:
        print("dry-run: nothing was run")
        return {"project": project_dir, "dry_run": True, "plan": plan}

    def run(step, fn):
        if step in state["done"] and not force:
            print(f"[{step}] skip — already done (resume)")
            return None
        print(f"[{step}] ...")
        result = fn()
        state["done"].append(step)
        _save_state(project_dir, state)
        print(f"[{step}] OK")
        return result

    def do_story():
        if pack:
            return project_tools.import_pack(pack, project_dir)
        if project_tools.read_scenes(project_dir):
            return {"scenes": len(project_tools.read_scenes(project_dir))}
        cmd = [sys.executable, os.path.join(BASE_DIR, "scripts", "story_engine.py"), slug]
        if script_file:
            cmd += ["--file", script_file]
        elif topic:
            cmd += ["--topic", topic]
        else:
            raise RuntimeError("give one of: topic, --script or --pack")
        subprocess.run(cmd, check=True)
    run("story", do_story)
    scenes = project_tools.read_scenes(project_dir)
    if not scenes:
        raise RuntimeError("no scenes found even after the story step")

    def do_images():
        check = project_tools.image_order_check(project_dir, len(scenes))
        if check["missing"]:
            if mock:
                project_tools.mock_images(project_dir, scenes)
            else:
                raise RuntimeError(f"image missing scene {check['missing']} — "
                                   f"drop s01.jpg-style images into img/clean or run with --mock")
        return project_tools.image_order_check(project_dir, len(scenes))
    run("images", do_images)

    def do_voice():
        vo = os.path.join(project_dir, "VO.wav")
        if os.path.exists(vo):
            return {"voice": "existing VO.wav"}
        if mock:
            _mock_voice(project_dir, scenes)
            return {"voice": "mock placeholder (not a real voice)"}
        cmd = [sys.executable, os.path.join(BASE_DIR, "scripts", "voice_director.py"),
               slug, "--synthesize", "--engine", engine]
        subprocess.run(cmd, check=True)
    run("voice", do_voice)

    def do_captions():
        # Exact word timing is generated here, automatically, from VO.wav
        # (faster-whisper when installed). No manual ingest step. Mock
        # voice is a placeholder tone, so timing it would be meaningless.
        if mock:
            print("[captions] mock voice: skipping word timing, "
                  "captions will follow scene timing (demo only)")
            return {"source": "scene-estimate", "mock": True}
        report = word_timing.ensure_word_timing(project_dir)
        if report["warning"]:
            print(f"[captions] WARNING: {report['warning']}")
        else:
            print(f"[captions] exact word timing ready: "
                  f"{report['words']} words -> WORDS.tsv")
        check = project_tools.caption_sync_check(project_dir)
        return {**report, "check": check}
    # Resume must not skip captions forever if WORDS.tsv never got made
    # (e.g. faster-whisper was installed after the first run).
    if "captions" in state["done"] and not mock and \
            not word_timing.words_are_fresh(project_dir):
        state["done"].remove("captions")
    run("captions", do_captions)

    def do_audio():
        report = audio_engine.build_mix(os.path.join(project_dir, "VO.wav"),
                                        scenes, os.path.join(project_dir, "mix.wav"))
        audio_engine.write_qc(project_dir, report)
        return report
    run("audio", do_audio)

    style = project_tools.load_style(project_dir)
    run("render", lambda: simple_render.render(
        project_dir, scenes, preset=preset, draft=draft, style=style,
        auto_word_timing=not mock))
    run("upload", lambda: project_tools.upload_pack(project_dir))
    result = run("report", lambda: project_tools.write_report(project_dir)[1])
    print(f"MAKE DONE: {project_dir}/exports")
    return {"project": project_dir, "report": result}


def batch(slugs, **kw):
    """Queue: one after another; if one fails the rest still run, resuming from state."""
    results = {}
    for slug in slugs:
        try:
            results[slug] = {"ok": True, "result": make(slug, **kw)}
        except Exception as e:
            results[slug] = {"ok": False, "error": str(e)}
            print(f"[batch] {slug} FAIL: {e} — moving to the next")
    return results
