"""Doctor, image order, caption sync, QC, style save, upload pack, A10 pack."""
import csv, importlib.util, json, os, re, shutil, subprocess, sys

PACK_FORMAT = "matchsticks-pack"
PACK_VERSION = 1
BASE_PACKAGES = [("PIL", "Pillow"), ("numpy", "numpy"), ("scipy", "scipy"),
                 ("requests", "requests"), ("edge_tts", "edge-tts"),
                 ("soundfile", "soundfile"), ("cv2", "opencv-python"),
                 ("skimage", "scikit-image")]
LOCAL_PACKAGES = [("kokoro", "kokoro"),
                  ("torch", "torch"), ("diffusers", "diffusers"),
                  ("transformers", "transformers")]


def doctor():
    rows = []
    ok_py = sys.version_info >= (3, 10)
    rows.append(("Python >= 3.10", ok_py, sys.version.split()[0],
                 "install Python 3.10+ from python.org"))
    for tool in ("ffmpeg", "ffprobe"):
        rows.append((tool, shutil.which(tool) is not None, shutil.which(tool) or "-",
                     "install ffmpeg (winget install Gyan.FFmpeg / brew install ffmpeg / apt install ffmpeg)"))
    for mod, pkg in BASE_PACKAGES:
        rows.append((f"package {pkg}", importlib.util.find_spec(mod) is not None, "",
                     "pip install -r requirements.txt"))
    # faster-whisper is optional to install, but it is what makes caption
    # timing exact: without it the pipeline warns loudly and falls back to
    # scene-timing estimates. Doctor must say that plainly, not bury it.
    rows.append(("optional caption-sync faster-whisper",
                 importlib.util.find_spec("faster_whisper") is not None, "",
                 "pip install faster-whisper (or -r requirements-local.txt) "
                 "— without it captions follow scene timing and can drift"))
    # WhisperX forced alignment is a further optional step (model
    # download on first use); report it, never require it.
    rows.append(("optional caption-align whisperx",
                 importlib.util.find_spec("whisperx") is not None, "",
                 "pip install whisperx only if you accept the aligner "
                 "model download; captions work without it"))
    for mod, pkg in LOCAL_PACKAGES:
        rows.append((f"optional local {pkg}", importlib.util.find_spec(mod) is not None, "",
                     "pip install -r requirements-local.txt (only for local Kokoro/GPU)"))
    # HyperFrames cards are optional sugar (title/counter clips); the
    # engine renders full videos without Node. Report it, never fail on it.
    try:
        import hyperframes_cards
        rows.append(hyperframes_cards.doctor_row())
    except Exception:
        rows.append(("optional hyperframes cards", False, "",
                     "optional, only for `card` clips: Node.js 22.19+ + FFmpeg"))
    print("MATCHSTICKS DOCTOR")
    hard_fail = False
    for name, ok, detail, fix in rows:
        optional = name.startswith("optional")
        print(f"  {'OK     ' if ok else 'MISSING'} {name} {detail}".rstrip())
        if not ok:
            print(f"           fix: {fix}")
            if not optional:
                hard_fail = True
    print("RESULT:", "some required pieces are missing" if hard_fail else "everything required is ready")
    return 1 if hard_fail else 0


# ---------- scenes / captions ----------
def read_scenes(project_dir):
    """Scene rows from SCENES.tsv or LINES.tsv; if absent, lines from SCRIPT.md."""
    for name in ("SCENES.tsv", "LINES.tsv"):
        path = os.path.join(project_dir, name)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                rows = list(csv.DictReader(f, delimiter="\t"))
            scenes = []
            for i, r in enumerate(rows):
                text = r.get("text") or r.get("line") or r.get("narration") or ""
                scenes.append({"text": text,
                               "image_index": int(r["image"]) if (r.get("image") or "").strip().isdigit() else i + 1,
                               "start": float(r.get("start") or i * 2.5),
                               "end": float(r.get("end") or (i + 1) * 2.5),
                               "image_prompt": r.get("image_prompt") or r.get("prompt") or "",
                               "camera": r.get("camera") or "slow-zoom-in",
                               "mood": r.get("mood") or ""})
            if scenes:
                return scenes
    script = os.path.join(project_dir, "SCRIPT.md")
    if os.path.exists(script):
        lines = [l.strip() for l in open(script, encoding="utf-8")
                 if l.strip() and not l.startswith("#")]
        return [{"text": l, "start": i * 2.5, "end": (i + 1) * 2.5,
                 "image_prompt": "", "camera": "slow-zoom-in", "mood": ""}
                for i, l in enumerate(lines)]
    return []


def caption_sync_check(project_dir):
    """Check WORDS.tsv timing; return a report dict. Without Whisper, flag the estimate."""
    words_path = os.path.join(project_dir, "WORDS.tsv")
    scenes = read_scenes(project_dir)
    report = {"words_file": os.path.exists(words_path), "scenes": len(scenes),
              "problems": [], "warning": None,
              "source": "whisper-words" if os.path.exists(words_path) else "scene-estimate"}
    if os.path.exists(words_path):
        with open(words_path, encoding="utf-8") as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        times = []
        for r in rows:
            try:
                times.append((float(r.get("start", 0)), float(r.get("end", 0))))
            except ValueError:
                report["problems"].append(f"bad timing row: {r}")
        report["words"] = len(times)
        for (s, e), (s2, _e2) in zip(times, times[1:]):
            if e < s or s2 < s:
                report["problems"].append(f"timing out of order at {s}")
            if s2 - e > 3:
                report["problems"].append(f"gap {round(s2 - e, 1)}s at {round(e, 1)}s")
    else:
        report["warning"] = ("CAPTION SYNC FALLBACK: no WORDS.tsv, so live "
                             "captions follow scene timing and can drift "
                             "from the voice. Install faster-whisper "
                             "(pip install faster-whisper) and the pipeline "
                             "will generate exact word timing automatically.")
        report["problems"].append(report["warning"])
    report["exact"] = report["source"] == "whisper-words"
    report["ok"] = report["exact"] and not report["problems"]
    return report


def _srt_time(sec):
    ms = int(round(sec * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def write_srt(scenes, path):
    with open(path, "w", encoding="utf-8") as f:
        for i, sc in enumerate(scenes, 1):
            text = re.sub(r"\[[^\]]+\]", "", sc["text"]).strip()
            f.write(f"{i}\n{_srt_time(sc['start'])} --> {_srt_time(sc['end'])}\n{text}\n\n")
    return path


# ---------- images ----------
IMG_EXT = (".jpg", ".jpeg", ".png", ".webp")


def image_order_check(project_dir, scene_count):
    """s01.. pattern in img/clean; s01b also works for two-image motion."""
    img_dir = os.path.join(project_dir, "img", "clean")
    files = sorted(os.listdir(img_dir)) if os.path.isdir(img_dir) else []
    images = [f for f in files if f.lower().endswith(IMG_EXT)]
    by_scene, problems = {}, []
    for f in images:
        m = re.match(r"s0*(\d+)(b?)\.", f, re.I)
        if not m:
            problems.append(f"unrecognised name: {f} (use the s01.jpg pattern)")
            continue
        by_scene.setdefault(int(m.group(1)), {})[m.group(2).lower() or "a"] = f
    missing = [i for i in range(1, scene_count + 1) if i not in by_scene]
    extra = [i for i in by_scene if i > scene_count]
    if missing:
        problems.append(f"scene image missing: {missing}")
    if extra:
        problems.append(f"extra scene image (no such scene): {extra}")
    two_image = sorted(i for i, v in by_scene.items() if "b" in v)
    return {"images": len(images), "scenes_covered": len(by_scene),
            "missing": missing, "extra": extra, "two_image_scenes": two_image,
            "problems": problems, "ok": not problems}


def mock_images(project_dir, scenes, size=(960, 540)):
    """Offline placeholder images (for demo/tests, clearly labelled)."""
    from PIL import Image, ImageDraw
    img_dir = os.path.join(project_dir, "img", "clean")
    os.makedirs(img_dir, exist_ok=True)
    palettes = [(18, 24, 48), (48, 18, 24), (16, 42, 36), (52, 40, 14), (30, 18, 52)]
    for i, sc in enumerate(scenes, 1):
        path = os.path.join(img_dir, f"s{i:02d}.jpg")
        if os.path.exists(path):
            continue
        img = Image.new("RGB", size, palettes[i % len(palettes)])
        d = ImageDraw.Draw(img)
        d.ellipse([size[0] * .62, size[1] * .12, size[0] * .8, size[1] * .42], fill=(235, 220, 180))
        d.rectangle([0, size[1] * .72, size[0], size[1]], fill=(10, 10, 14))
        d.text((40, 40), f"SCENE {i}", fill=(255, 255, 255))
        d.text((40, 70), (sc["text"][:60] or "mock"), fill=(200, 200, 210))
        img.save(path, quality=88)
    return img_dir


# ---------- thumbnail (always generated separately, never a video frame) ----------
THUMBNAIL_FILES = ("thumbnail.jpg", "thumbnail.png", "thumbnail.webp",
                   "thumbnail-final.jpg", "thumbnail-final.png")


def thumbnail_status(project_dir):
    """A thumbnail must be its own generated file in exports/.

    Matchsticks never cuts a thumbnail out of the rendered video: a frame
    grab is blurry, badly composed, and was explicitly rejected in
    production. Missing file = clear warning + the prompt to generate it.
    """
    exports = os.path.join(project_dir, "exports")
    for name in THUMBNAIL_FILES:
        path = os.path.join(exports, name)
        if os.path.exists(path):
            # Research default: at least 1280x720 (YouTube downsamples
            # smaller Test & Compare variants). Warn, never block.
            warning = None
            try:
                from PIL import Image
                with Image.open(path) as img:
                    if img.width < 1280 or img.height < 720:
                        warning = (f"THUMBNAIL SMALL: {img.width}x"
                                   f"{img.height}, research default is "
                                   "at least 1280x720")
            except Exception:
                pass
            return {"present": True, "path": path, "source": "separate_file",
                    "warning": warning}
    meta = {}
    meta_path = os.path.join(project_dir, "pack_meta.json")
    if os.path.exists(meta_path):
        meta = json.load(open(meta_path, encoding="utf-8"))
    spec = meta.get("thumbnail_spec") or {}
    ideas = meta.get("thumbnail_ideas") or []
    prompt = spec.get("prompt") or (ideas[0] if ideas else "")
    return {"present": False, "path": None, "source": "missing",
            "expected_file": os.path.join(exports, "thumbnail.jpg"),
            "prompt": prompt,
            "warning": ("THUMBNAIL MISSING: generate it separately and save as "
                        "exports/thumbnail.jpg (1280x720). Do not cut it from "
                        "a video frame."
                        + (f" Prompt: {prompt}" if prompt else ""))}


# ---------- quality check ----------
def quality_check(project_dir):
    scenes = read_scenes(project_dir)
    problems, warnings = [], []
    if not scenes:
        problems.append("no scenes found (SCENES.tsv/LINES.tsv/SCRIPT.md)")
    try:
        import scene_timing
    except ImportError:  # imported as a package module
        from scripts import scene_timing
    long_scenes = []
    for i, sc in enumerate(scenes, 1):
        if not sc["text"].strip():
            problems.append(f"scene {i} is empty")
        suggestion = scene_timing.split_suggestion(sc, i)
        if suggestion:
            warnings.append(suggestion)
            long_scenes.append(i)
    img = image_order_check(project_dir, len(scenes))
    problems += img["problems"]
    # black frame: catch an image that is almost entirely black
    try:
        from PIL import Image
        import numpy as np
        img_dir = os.path.join(project_dir, "img", "clean")
        for f in sorted(os.listdir(img_dir)) if os.path.isdir(img_dir) else []:
            if f.lower().endswith(IMG_EXT):
                arr = np.asarray(Image.open(os.path.join(img_dir, f)).convert("L"), dtype=float)
                if arr.mean() < 6:
                    problems.append(f"{f} is almost entirely black (black frame risk)")
    except Exception as e:
        warnings.append(f"black-frame check could not run: {e}")
    # Retention hook contract: first line must be the hook, not a
    # greeting/CTA (under 60% viewed-vs-swiped rarely performs).
    try:
        import retention as _retention
    except ImportError:
        from scripts import retention as _retention
    if scenes:
        for problem in _retention.validate_hook_opening(
                scenes[0]["text"]):
            warnings.append(f"hook: {problem}")
    cap = caption_sync_check(project_dir)
    warnings += cap["problems"]
    vo = os.path.join(project_dir, "VO.wav")
    if not os.path.exists(vo):
        warnings.append("no VO.wav — the voice step is still pending")
    thumb = thumbnail_status(project_dir)
    if not thumb["present"]:
        warnings.append(thumb["warning"])
    return {"ok": not problems, "problems": problems, "warnings": warnings,
            "scenes": len(scenes), "images": img, "captions": cap,
            "scene_cap_seconds": scene_timing.MAX_SCENE_SECONDS,
            "long_scenes": long_scenes, "thumbnail": thumb}


# ---------- style save ----------
DEFAULT_STYLE = {"font": "anton", "caption_style": "minimal", "camera": "slow-zoom-in",
                 "accent": "#f5c542", "preset": "cinematic"}


def save_style(project_dir, **kw):
    style = load_style(project_dir)
    style.update({k: v for k, v in kw.items() if v})
    with open(os.path.join(project_dir, "style.json"), "w", encoding="utf-8") as f:
        json.dump(style, f, indent=2)
    return style


def load_style(project_dir):
    path = os.path.join(project_dir, "style.json")
    if os.path.exists(path):
        return {**DEFAULT_STYLE, **json.load(open(path, encoding="utf-8"))}
    return dict(DEFAULT_STYLE)


# ---------- A10 pack ----------
class PackError(Exception):
    pass


def _normalise_pack(pack):
    """Accept a Matchsticks pack as-is, and translate a legacy A10 schema-2.0
    production pack (format='long'/'shorts', caption/seconds fields) so old
    packs keep importing without a hand-written adapter."""
    if pack.get("format") == PACK_FORMAT:
        return pack
    if pack.get("schema_version") == "2.0" and pack.get("scenes"):
        packaging = pack.get("packaging") or {}
        titles = packaging.get("titles") or []
        first_title = titles[0].get("title") if titles and isinstance(titles[0], dict) else None
        cameras = {"slow zoom in": "slow-zoom-in", "slow zoom out": "slow-zoom-out",
                   "pan left": "pan", "pan right": "pan"}
        scenes = []
        for sc in pack["scenes"]:
            scenes.append({
                "text": sc.get("text") or sc.get("caption", ""),
                "duration": sc.get("duration") or sc.get("seconds", 2.5),
                "image_prompt": sc.get("image_prompt", ""),
                "camera": sc.get("camera") or cameras.get(sc.get("camera_movement", ""), "slow-zoom-in"),
                "mood": sc.get("mood", ""),
            })
        return {"format": PACK_FORMAT, "version": PACK_VERSION,
                "source": pack.get("source_engine", "ashoka-10-legacy"),
                "title": pack.get("title") or first_title or pack.get("topic", "Untitled"),
                "tags": pack.get("tags", []),
                "thumbnail_ideas": [t.get("prompt", "") for t in packaging.get("thumbnails", [])
                                    if isinstance(t, dict)],
                "thumbnail_spec": packaging.get("thumbnail_spec"),
                "retention": pack.get("retention"),
                "style": {"font": "anton", "caption_style": "minimal",
                          "camera": "slow-zoom-in"},
                "scenes": scenes}
    raise PackError(f"this is not a Matchsticks pack (format={pack.get('format')!r}, "
                    f"expected {PACK_FORMAT!r} or a legacy A10 schema 2.0 pack)")


def import_pack(pack_path, project_dir):
    """A10 pack (JSON) -> project files. Clear error on version mismatch."""
    with open(pack_path, encoding="utf-8") as f:
        pack = _normalise_pack(json.load(f))
    if pack.get("version") != PACK_VERSION:
        raise PackError(f"pack version is {pack.get('version')}, Matchsticks understands "
                        f"version {PACK_VERSION} — make a new pack from A10")
    scenes = pack.get("scenes") or []
    if not scenes:
        raise PackError("the pack has no scenes")
    os.makedirs(os.path.join(project_dir, "img", "clean"), exist_ok=True)
    os.makedirs(os.path.join(project_dir, "exports"), exist_ok=True)
    with open(os.path.join(project_dir, "SCRIPT.md"), "w", encoding="utf-8") as f:
        f.write(f"# {pack.get('title', 'Untitled')}\n\n")
        for sc in scenes:
            f.write(sc.get("text", "") + "\n")
    with open(os.path.join(project_dir, "SCENES.tsv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["scene", "text", "start", "end", "image_prompt", "camera", "mood"])
        t = 0.0
        for i, sc in enumerate(scenes, 1):
            dur = float(sc.get("duration", 2.5))
            w.writerow([i, sc.get("text", ""), round(t, 2), round(t + dur, 2),
                        sc.get("image_prompt", ""), sc.get("camera", "slow-zoom-in"),
                        sc.get("mood", "")])
            t += dur
    if pack.get("style"):
        save_style(project_dir, **pack["style"])
    meta = {"title": pack.get("title", ""), "source": pack.get("source", "a10-pack"),
            "thumbnail_ideas": pack.get("thumbnail_ideas", []),
            "thumbnail_spec": pack.get("thumbnail_spec"),
            "retention": pack.get("retention"),
            "tags": pack.get("tags", [])}
    with open(os.path.join(project_dir, "pack_meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
    return {"scenes": len(scenes), "title": meta["title"],
            "thumbnail": thumbnail_status(project_dir)}


def write_report(project_dir, extra=None):
    """Report back after rendering — A10 can read this file."""
    scenes = read_scenes(project_dir)
    exports = os.path.join(project_dir, "exports")
    videos = sorted(os.listdir(exports)) if os.path.isdir(exports) else []
    audio_qc = {}
    qc_path = os.path.join(project_dir, "audio_qc.json")
    if os.path.exists(qc_path):
        audio_qc = json.load(open(qc_path, encoding="utf-8"))
    weak = [s["scene"] for s in audio_qc.get("scenes", []) if s.get("mood") == "neutral"]
    report = {"format": "matchsticks-report", "version": PACK_VERSION,
              "project": os.path.basename(os.path.abspath(project_dir)),
              "scenes": len(scenes),
              "duration_sec": round(scenes[-1]["end"], 2) if scenes else 0,
              "exports": [v for v in videos if v.endswith(".mp4")],
              "audio": {"loudness_lufs_approx": audio_qc.get("loudness_lufs_approx"),
                        "warnings": audio_qc.get("warnings", [])},
              "weak_scenes_no_mood": weak}
    if extra:
        report.update(extra)
    path = os.path.join(project_dir, "matchsticks_report.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    return path, report


# ---------- upload pack ----------
def upload_pack(project_dir, title=None):
    scenes = read_scenes(project_dir)
    meta = {}
    meta_path = os.path.join(project_dir, "pack_meta.json")
    if os.path.exists(meta_path):
        meta = json.load(open(meta_path, encoding="utf-8"))
    title = title or meta.get("title") or os.path.basename(os.path.abspath(project_dir)).replace("-", " ").title()
    out = os.path.join(project_dir, "exports")
    os.makedirs(out, exist_ok=True)
    write_srt(scenes, os.path.join(out, "captions.srt"))
    chapters, t = [], 0.0
    for i, sc in enumerate(scenes, 1):
        if i == 1 or sc["start"] - t >= 30:
            chapters.append(f"{int(sc['start']) // 60:02d}:{int(sc['start']) % 60:02d} "
                            f"{re.sub(r'[^A-Za-z0-9 ]', '', sc['text'])[:48].strip() or 'Part ' + str(i)}")
            t = sc["start"]
    tags = meta.get("tags") or ["history", "mystery", "documentary"]
    desc = (f"{title}\n\n" + "\n".join(chapters) +
            "\n\nMade with Matchsticks (local, no paid API).\n" +
            " ".join("#" + re.sub(r"\W", "", t) for t in tags) + "\n")
    with open(os.path.join(out, "upload.txt"), "w", encoding="utf-8") as f:
        f.write(f"TITLE: {title}\n\nDESCRIPTION:\n{desc}\nTAGS: {', '.join(tags)}\n")
        if meta.get("thumbnail_ideas"):
            f.write("\nTHUMBNAIL IDEAS (A10):\n" + "\n".join("- " + str(x) for x in meta["thumbnail_ideas"]) + "\n")
        thumb = thumbnail_status(project_dir)
        if thumb["present"]:
            f.write(f"\nTHUMBNAIL: {thumb['path']} (separately generated file)\n")
            if thumb["warning"]:
                f.write(thumb["warning"] + "\n")
        else:
            f.write(f"\n{thumb['warning']}\n")
        # Retention metadata for upload: pin the A/B comment question
        # (65% of comments arrive day one), end on the next episode.
        retention_meta = meta.get("retention") or {}
        prompt = (retention_meta.get("comment_prompt") or {}).get(
            "pinned_comment")
        if prompt:
            f.write(f"\nPINNED COMMENT (pin at upload): {prompt}\n")
        end_hook = retention_meta.get("end_hook") or {}
        if end_hook.get("question"):
            f.write(f"END HOOK: {end_hook['question']} "
                    f"(next episode: {end_hook.get('next_episode_id')})\n")
    return {"title": title, "srt": os.path.join(out, "captions.srt"),
            "upload_txt": os.path.join(out, "upload.txt"), "chapters": len(chapters),
            "thumbnail": thumb}
