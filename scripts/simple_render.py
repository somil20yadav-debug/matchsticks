"""Lightweight renderer: image + code motion only (no video clips, ever).

Camera movement default (gentle slow zoom/pan), two-image scenes crossfade
in before/after states, a 0.45s crossfade melts every sub-scene cut, and
captions are Anton with the live spoken word in yellow and no black bar.

Caption sync (v1.3.0): rendering first auto-generates WORDS.tsv from
VO.wav via faster-whisper (see word_timing.py) when it is installed, and
the live word then follows that exact timing. Scene-timing estimates are
only a fallback for when faster-whisper is unavailable, and that fallback
is announced loudly in the render report and on stdout.

Long scenes (v1.3.0): scenes over the 6s cap are auto-split into
sub-scenes (scene_timing.py) reusing the same image with a fresh camera
move, so one still never sits frozen for 8-11s.

Speed (v1.3.0, same output size/fps/encoder): profiled on a 240-frame
1920x1080 render, LANCZOS base-frame resizes were ~70% of wall time.
Now (1) scene images are never upscaled just to be downscaled again --
one resample from the source, which is also sharper; (2) upcoming
zoom-step base frames are prefetched on worker threads while the main
thread writes/encodes, so resize overlaps the ffmpeg pipe instead of
blocking it; (3) captions composite only the bottom strip (cropped to
the text bbox) over cached base-frame bytes instead of copying and
re-encoding the whole frame; (4) the crossfade no longer copies a frame
it then throws away. ``quality="fast"`` additionally uses bilinear
resize, 0.5% zoom steps and a faster encoder preset, and is opt-in
because it trades a little sharpness for speed.
"""
import bisect
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import retention
import scene_timing
import word_timing

PRESETS = {"long": (1920, 1080), "short": (1080, 1920)}
MAX_ZOOM = 1.12          # headroom the prepared image is scaled to, once
CROSSFADE_SECONDS = 0.45
LIVE_WORD_COLOUR = (255, 208, 42)   # #FFD02A, channel caption lock
CAPTION_WORDS_PER_CHUNK = 5  # retention research: 2-5 word chunks


def _font_path():
    here = os.path.dirname(os.path.abspath(__file__))
    for p in (os.path.join(here, "fonts", "Anton-Regular.ttf"),
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "C:/Windows/Fonts/arialbd.ttf"):
        if os.path.exists(p):
            return p
    return None


def _font(size):
    path = _font_path()
    return ImageFont.truetype(path, size) if path else ImageFont.load_default()


def camera_params(camera, p):
    """Gentle camera: small zoom range so sub-scene cuts never jump."""
    if "zoom-out" in camera:
        return 1.10 - 0.10 * p, 0.5
    if "pan" in camera:
        return 1.08, 0.42 + 0.16 * p
    return 1.0 + 0.10 * p, 0.5  # slow-zoom-in default


def _prepare(img, w, h):
    """Scale a scene image ONCE so it covers the frame at maximum zoom.

    Never upscales beyond covering the frame: a 1920x1080 source for a
    1920x1080 frame stays untouched, and each zoom step resamples once
    from the source instead of upscaling then downscaling (faster and
    sharper). Larger sources are downscaled to frame*MAX_ZOOM as before.
    """
    cover = max(w / img.width, h / img.height)
    scale = min(cover * MAX_ZOOM, max(cover, 1.0))
    if abs(scale - 1.0) < 1e-9:
        return img
    return img.resize((max(w, int(img.width * scale)),
                       max(h, int(img.height * scale))), Image.LANCZOS)


def _frame_from(prepared, w, h, zoom, cx, resample):
    """Crop the zoom window out of the prepared image and scale to frame.

    At zoom=1 the whole prepared field of view is shown; at MAX_ZOOM the
    central 1/MAX_ZOOM of it. The crop is adjusted to the frame aspect.
    """
    crop_w = prepared.width / zoom
    crop_h = prepared.height / zoom
    if crop_w / crop_h > w / h:
        crop_w = crop_h * w / h
    else:
        crop_h = crop_w * h / w
    crop_w = min(prepared.width, max(1, int(crop_w)))
    crop_h = min(prepared.height, max(1, int(crop_h)))
    x = int(min(max(cx * prepared.width - crop_w / 2, 0),
                prepared.width - crop_w))
    y = int(min(max(prepared.height / 2 - crop_h / 2, 0),
                prepared.height - crop_h))
    cropped = prepared.crop((x, y, x + crop_w, y + crop_h))
    if cropped.size == (w, h):
        return cropped
    return cropped.resize((w, h), resample)


def _cover(img, w, h, zoom, cx=0.5, cy=0.5):
    """Back-compatible helper: cover-crop an unprepared image."""
    return _frame_from(_prepare(img, w, h), w, h, zoom, cx, Image.LANCZOS)


def caption_overlay(caption, active, w, h, font, chunk_start=None):
    """Transparent caption strip: white words, live word yellow, no black bar.

    ``active`` is the index of the spoken word, or -1 when no word is
    being spoken at this instant (gap between words); ``chunk_start``
    then selects which phrase stays on screen. Cached by the caller per
    (caption, active, chunk), so a scene draws each state once.
    """
    words = caption.split()
    strip_h = font.size + int(h * 0.09)
    overlay = Image.new("RGBA", (w, strip_h), (0, 0, 0, 0))
    if not words:
        return overlay
    if chunk_start is None:
        chunk_start = (max(active, 0) // CAPTION_WORDS_PER_CHUNK) \
            * CAPTION_WORDS_PER_CHUNK
    chunk = words[chunk_start:chunk_start + CAPTION_WORDS_PER_CHUNK]
    d = ImageDraw.Draw(overlay)
    widths = [d.textlength(wd + " ", font=font) for wd in chunk]
    x = (w - sum(widths)) / 2
    y = int(h * 0.02)
    for j, wd in enumerate(chunk):
        colour = LIVE_WORD_COLOUR if chunk_start + j == active \
            else (255, 255, 255)
        d.text((x, y), wd, font=font, fill=colour + (255,),
               stroke_width=3, stroke_fill=(0, 0, 0, 255))
        x += widths[j]
    return overlay


def _caption_state(scene_words, caption, t_global, progress):
    """(caption_text, active_index, chunk_start) for one frame.

    With exact word timings the active word is the one actually being
    spoken at ``t_global`` (-1 in a gap, phrase held on screen); without
    them it is the scene-progress estimate (fallback only).
    """
    if scene_words:
        starts = [w["start"] for w in scene_words]
        idx = bisect.bisect_right(starts, t_global) - 1
        if idx < 0:
            return caption, -1, 0
        active = idx if t_global <= scene_words[idx]["end"] else -1
        chunk = (idx // CAPTION_WORDS_PER_CHUNK) * CAPTION_WORDS_PER_CHUNK
        return caption, active, chunk
    words = caption.split()
    if not words:
        return caption, -1, 0
    active = min(len(words) - 1, int(progress * len(words)))
    return caption, active, None


def render(project_dir, scenes, preset="long", draft=False, style=None,
           audio=None, quality="high", workers=None,
           auto_word_timing=True, word_model_factory=None,
           auto_split=True, scene_cap=None):
    style = style or {}
    if scene_cap is None:
        # Retention setting by format (reel 4s, long 8s research caps),
        # never looser than the renderer's own 6s split cap; an explicit
        # scene_cap from the caller always wins.
        settings = retention.resolve_retention_settings(
            project_dir=project_dir)
        scene_cap = min(retention.scene_max_hold(preset, settings),
                        scene_timing.MAX_SCENE_SECONDS)
    w, h = PRESETS[preset]
    fps = 12 if draft else 24
    if draft:
        w, h = w // 2, h // 2
    resample = Image.BILINEAR if quality == "fast" else Image.LANCZOS
    encoder_preset = "superfast" if quality == "fast" else "veryfast"
    zoom_step = 0.005 if quality == "fast" else 0.0025
    if workers is None:
        workers = min(3, os.cpu_count() or 1)

    # --- exact caption timing, generated automatically, no manual step ---
    timing_report = None
    if auto_word_timing:
        timing_report = word_timing.ensure_word_timing(
            project_dir, model_factory=word_model_factory)
        if timing_report["warning"]:
            print(f"[captions] {timing_report['warning']}")
    timed_words = word_timing.load_words(
        os.path.join(project_dir, word_timing.WORDS_FILE))
    caption_source = "whisper-words" if timed_words else "scene-estimate"
    caption_warning = None
    if not timed_words:
        caption_warning = (timing_report or {}).get("warning") \
            or word_timing.FALLBACK_WARNING
        if not auto_word_timing:
            print(f"[captions] {caption_warning}")

    scenes_in = len(scenes)
    splits = 0
    if auto_split:
        scenes, splits = scene_timing.split_scenes(
            scenes, cap=scene_cap, word_timings=timed_words or None)

    img_dir = os.path.join(project_dir, "img", "clean")
    exports = os.path.join(project_dir, "exports")
    os.makedirs(exports, exist_ok=True)
    name = os.path.basename(os.path.abspath(project_dir))
    out = os.path.join(exports, f"{name}_{preset}{'_draft' if draft else ''}.mp4")
    audio = audio or os.path.join(project_dir, "mix.wav")
    cmd = ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{w}x{h}", "-r", str(fps), "-i", "-"]
    if os.path.exists(audio):
        # No -shortest: it cut the narration ending when audio ran long.
        cmd += ["-i", audio, "-c:a", "aac"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset",
            encoder_preset, out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, bufsize=1024 * 1024)
    font = _font(max(28, h // 18))
    fade_frames = max(1, int(fps * CROSSFADE_SECONDS))
    total_frames = 0
    prev_frame = None  # last composited frame of previous scene (crossfade)
    overlay_cache = {}  # (caption, active, chunk) -> (cropped, ox, oy, strip_h)
    fallback_scenes = 0

    pool = ThreadPoolExecutor(max_workers=workers) if workers > 1 else None
    try:
        for i, sc in enumerate(scenes, 1):
            dur = max(0.5, sc["end"] - sc["start"])
            frames = max(1, int(dur * fps))
            img_idx = sc.get("image_index", i)
            path_a = os.path.join(img_dir, f"s{img_idx:02d}.jpg")
            if not os.path.exists(path_a):
                path_a = os.path.join(img_dir, f"s{img_idx:02d}.png")
            img_a = Image.open(path_a).convert("RGB") \
                if os.path.exists(path_a) \
                else Image.new("RGB", (w, h), (16, 16, 24))
            path_b = os.path.join(img_dir, f"s{img_idx:02d}b.jpg")
            img_b = Image.open(path_b).convert("RGB") \
                if os.path.exists(path_b) else None
            prepared_a = _prepare(img_a, w, h)
            prepared_b = _prepare(img_b, w, h) if img_b is not None else None
            camera = sc.get("camera") or style.get("camera", "slow-zoom-in")

            scene_words = [wd for wd in timed_words
                           if sc["start"] <= wd["start"] < sc["end"]]
            if timed_words and not scene_words:
                fallback_scenes += 1
            if scene_words:
                caption = " ".join(wd["word"] for wd in scene_words)
            else:
                caption = re.sub(r"\[[^\]]+\]", "", sc["text"]).strip()

            # Unique base-frame steps for this scene, in first-use order.
            frame_keys, key_params = [], {}
            for fr in range(frames):
                p = fr / max(1, frames - 1)
                zoom, cx = camera_params(camera, p)
                blend = min(1.0, (p - 0.45) / 0.4) \
                    if prepared_b is not None and p > 0.45 else None
                key = (round(zoom / zoom_step), round(cx / 0.005),
                       None if blend is None else round(blend / 0.05))
                frame_keys.append(key)
                key_params.setdefault(key, (zoom, cx, blend))
            unique_keys = list(key_params)
            key_pos = {k: n for n, k in enumerate(unique_keys)}

            def make_base(key, prepared_a=prepared_a,
                          prepared_b=prepared_b, key_params=key_params):
                zoom, cx, blend = key_params[key]
                frame = _frame_from(prepared_a, w, h, zoom, cx, resample)
                if prepared_b is not None and blend is not None:
                    frame = Image.blend(
                        frame,
                        _frame_from(prepared_b, w, h, zoom, cx, resample),
                        blend)
                return frame, frame.tobytes()

            futures, submitted = {}, 0
            window = max(2, workers * 2)

            def get_base(key, key_pos=key_pos, unique_keys=unique_keys,
                         futures=futures, make_base=make_base):
                nonlocal submitted
                if pool is not None:
                    upto = min(len(unique_keys), key_pos[key] + window)
                    while submitted < upto:
                        k = unique_keys[submitted]
                        futures[k] = pool.submit(make_base, k)
                        submitted += 1
                    return futures.pop(key).result()
                return make_base(key)

            base_cache = {}
            last_base, last_overlay, last_frame = None, None, None
            for fr in range(frames):
                key = frame_keys[fr]
                if key not in base_cache:
                    base_cache.clear()  # zoom moves one way: keep latest
                    base_cache[key] = get_base(key)
                base, base_bytes = base_cache[key]
                p = fr / max(1, frames - 1)
                t_global = sc["start"] + fr / fps
                text, active, chunk = _caption_state(
                    scene_words, caption, t_global, p)
                overlay = None
                if text.split():
                    okey = (text, active, chunk)
                    if okey not in overlay_cache:
                        full = caption_overlay(text, active, w, h, font,
                                               chunk_start=chunk)
                        bbox = full.getbbox()
                        overlay_cache[okey] = (
                            full.crop(bbox), bbox[0], bbox[1], full.height) \
                            if bbox else None
                    overlay = overlay_cache[okey]
                if prev_frame is not None and fr < fade_frames:
                    frame = Image.blend(prev_frame, base,
                                        (fr + 1) / (fade_frames + 1))
                    if overlay:
                        cropped, ox, oy, strip_h = overlay
                        frame.paste(cropped, (ox, h - strip_h + oy), cropped)
                    proc.stdin.write(frame.tobytes())
                    last_frame = frame
                elif overlay:
                    cropped, ox, oy, strip_h = overlay
                    y0 = h - strip_h
                    strip = base.crop((0, y0, w, h))
                    strip.paste(cropped, (ox, oy), cropped)
                    proc.stdin.write(memoryview(base_bytes)[:y0 * w * 3])
                    proc.stdin.write(strip.tobytes())
                    last_frame = None
                else:
                    proc.stdin.write(base_bytes)
                    last_frame = None
                last_base, last_overlay = base, overlay
                total_frames += 1
            # Composite the scene's last frame once, for the next crossfade.
            if last_frame is not None:
                prev_frame = last_frame
            elif last_overlay:
                cropped, ox, oy, strip_h = last_overlay
                prev_frame = last_base.copy()
                prev_frame.paste(cropped, (ox, h - strip_h + oy), cropped)
            else:
                prev_frame = last_base
    finally:
        if pool is not None:
            pool.shutdown(wait=True)
    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0 or not os.path.exists(out):
        raise RuntimeError(f"ffmpeg render fail (code {proc.returncode})")
    if timed_words and fallback_scenes:
        caption_source = "mixed"
        caption_warning = (f"{fallback_scenes} scene(s) had no timed words "
                           f"and used the scene-timing estimate")
    return {"path": out, "frames": total_frames, "fps": fps, "size": [w, h],
            "workers": workers, "quality": quality,
            "scenes_in": scenes_in, "scenes_rendered": len(scenes),
            "auto_split_subscenes": splits,
            "caption_source": caption_source,
            "caption_warning": caption_warning,
            "word_timing": timing_report}
