"""Doctor, image order, caption sync, QC, style save, upload pack, A10 pack."""
import csv, importlib.util, json, os, re, shutil, subprocess, sys

PACK_FORMAT = "matchsticks-pack"
PACK_VERSION = 1
BASE_PACKAGES = [("PIL", "Pillow"), ("numpy", "numpy"), ("scipy", "scipy"),
                 ("requests", "requests"), ("edge_tts", "edge-tts"),
                 ("soundfile", "soundfile"), ("cv2", "opencv-python"),
                 ("skimage", "scikit-image")]
LOCAL_PACKAGES = [("faster_whisper", "faster-whisper"), ("kokoro", "kokoro"),
                  ("torch", "torch"), ("diffusers", "diffusers"),
                  ("transformers", "transformers")]


def doctor():
    rows = []
    ok_py = sys.version_info >= (3, 10)
    rows.append(("Python >= 3.10", ok_py, sys.version.split()[0],
                 "python.org se Python 3.10+ install karo"))
    for tool in ("ffmpeg", "ffprobe"):
        rows.append((tool, shutil.which(tool) is not None, shutil.which(tool) or "-",
                     "ffmpeg install karo (winget install Gyan.FFmpeg / brew install ffmpeg / apt install ffmpeg)"))
    for mod, pkg in BASE_PACKAGES:
        rows.append((f"package {pkg}", importlib.util.find_spec(mod) is not None, "",
                     "pip install -r requirements.txt"))
    for mod, pkg in LOCAL_PACKAGES:
        rows.append((f"optional local {pkg}", importlib.util.find_spec(mod) is not None, "",
                     "pip install -r requirements-local.txt (sirf local Whisper/Kokoro/GPU chahiye to)"))
    print("MATCHSTICKS DOCTOR")
    hard_fail = False
    for name, ok, detail, fix in rows:
        optional = name.startswith("optional")
        print(f"  {'OK     ' if ok else 'MISSING'} {name} {detail}".rstrip())
        if not ok:
            print(f"           fix: {fix}")
            if not optional:
                hard_fail = True
    print("RESULT:", "kuch zaroori cheez missing hai" if hard_fail else "sab zaroori cheez taiyaar hai")
    return 1 if hard_fail else 0


# ---------- scenes / captions ----------
def read_scenes(project_dir):
    """SCENES.tsv ya LINES.tsv se scene rows; na mile to SCRIPT.md ki lines."""
    for name in ("SCENES.tsv", "LINES.tsv"):
        path = os.path.join(project_dir, name)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                rows = list(csv.DictReader(f, delimiter="\t"))
            scenes = []
            for i, r in enumerate(rows):
                text = r.get("text") or r.get("line") or r.get("narration") or ""
                scenes.append({"text": text,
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
    """WORDS.tsv timing jaancho; report dict do. Whisper na ho to estimate flag."""
    words_path = os.path.join(project_dir, "WORDS.tsv")
    scenes = read_scenes(project_dir)
    report = {"words_file": os.path.exists(words_path), "scenes": len(scenes),
              "problems": [], "source": "whisper" if os.path.exists(words_path) else "scene-estimate"}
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
        report["problems"].append("WORDS.tsv nahi hai — caption scene timing par chalega; "
                                   "pakka sync ke liye ingest chalao (faster-whisper chahiye)")
    report["ok"] = not [p for p in report["problems"] if "WORDS.tsv nahi" not in p]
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
    """img/clean mein s01.. pattern; do-image motion ke liye s01b bhi chalega."""
    img_dir = os.path.join(project_dir, "img", "clean")
    files = sorted(os.listdir(img_dir)) if os.path.isdir(img_dir) else []
    images = [f for f in files if f.lower().endswith(IMG_EXT)]
    by_scene, problems = {}, []
    for f in images:
        m = re.match(r"s0*(\d+)(b?)\.", f, re.I)
        if not m:
            problems.append(f"naam samajh nahi aaya: {f} (s01.jpg type rakho)")
            continue
        by_scene.setdefault(int(m.group(1)), {})[m.group(2).lower() or "a"] = f
    missing = [i for i in range(1, scene_count + 1) if i not in by_scene]
    extra = [i for i in by_scene if i > scene_count]
    if missing:
        problems.append(f"scene image missing: {missing}")
    if extra:
        problems.append(f"extra scene image (scene hai hi nahi): {extra}")
    two_image = sorted(i for i, v in by_scene.items() if "b" in v)
    return {"images": len(images), "scenes_covered": len(by_scene),
            "missing": missing, "extra": extra, "two_image_scenes": two_image,
            "problems": problems, "ok": not problems}


def mock_images(project_dir, scenes, size=(960, 540)):
    """Offline placeholder images (demo/test ke liye, saaf label ke saath)."""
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


# ---------- quality check ----------
def quality_check(project_dir):
    scenes = read_scenes(project_dir)
    problems, warnings = [], []
    if not scenes:
        problems.append("koi scene nahi mila (SCENES.tsv/LINES.tsv/SCRIPT.md)")
    for i, sc in enumerate(scenes, 1):
        if not sc["text"].strip():
            problems.append(f"scene {i} khaali hai")
        if sc["end"] - sc["start"] > 8:
            warnings.append(f"scene {i} bahut lamba hai ({round(sc['end'] - sc['start'], 1)}s)")
    img = image_order_check(project_dir, len(scenes))
    problems += img["problems"]
    # kaala frame: image lagbhag poori kaali ho to pakdo
    try:
        from PIL import Image
        import numpy as np
        img_dir = os.path.join(project_dir, "img", "clean")
        for f in sorted(os.listdir(img_dir)) if os.path.isdir(img_dir) else []:
            if f.lower().endswith(IMG_EXT):
                arr = np.asarray(Image.open(os.path.join(img_dir, f)).convert("L"), dtype=float)
                if arr.mean() < 6:
                    problems.append(f"{f} lagbhag poori kaali hai (black frame risk)")
    except Exception as e:
        warnings.append(f"black-frame check nahi ho paya: {e}")
    cap = caption_sync_check(project_dir)
    warnings += cap["problems"]
    vo = os.path.join(project_dir, "VO.wav")
    if not os.path.exists(vo):
        warnings.append("VO.wav nahi hai — voice step baaki hai")
    return {"ok": not problems, "problems": problems, "warnings": warnings,
            "scenes": len(scenes), "images": img, "captions": cap}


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


def import_pack(pack_path, project_dir):
    """A10 pack (JSON) -> project files. Version mismatch par saaf error."""
    with open(pack_path, encoding="utf-8") as f:
        pack = json.load(f)
    if pack.get("format") != PACK_FORMAT:
        raise PackError(f"yeh Matchsticks pack nahi hai (format={pack.get('format')!r}, "
                        f"chahiye {PACK_FORMAT!r})")
    if pack.get("version") != PACK_VERSION:
        raise PackError(f"pack version {pack.get('version')} hai, Matchsticks version "
                        f"{PACK_VERSION} samajhta hai — A10 se naya pack banao")
    scenes = pack.get("scenes") or []
    if not scenes:
        raise PackError("pack mein scenes khaali hain")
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
            "tags": pack.get("tags", [])}
    with open(os.path.join(project_dir, "pack_meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
    return {"scenes": len(scenes), "title": meta["title"]}


def write_report(project_dir, extra=None):
    """Render ke baad wapas report — A10 ye file padh sakta hai."""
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
    return {"title": title, "srt": os.path.join(out, "captions.srt"),
            "upload_txt": os.path.join(out, "upload.txt"), "chapters": len(chapters)}
