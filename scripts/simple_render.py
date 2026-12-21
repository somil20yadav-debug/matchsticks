"""Lightweight renderer: image + code motion only (no video clips, ever).

Camera movement default (gentle slow zoom/pan), two-image scenes crossfade
in before/after states, a 0.45s crossfade melts every sub-scene cut, and
captions are Anton with the live spoken word in yellow and no black bar.

Speed (v1.2.0): the first production render took ~44 minutes for 17,386
frames because every frame re-resized the full source image with LANCZOS,
copied the whole frame for the transition, and redrew captions from
scratch. Now each scene image is resized once, frames are crop+resize of
that prepared image, captions are cached overlays, and only the last frame
of a scene is kept for the crossfade. The camera zoom is quantised to
0.25% steps and the base frame is cached between steps, so a 7.5s scene
resizes ~40 frames instead of 180 (the zoom jump per step is ~5px on a
1920px frame). Same output size/fps; ``quality="fast"`` additionally uses
bilinear resize, 0.5% zoom steps and a faster encoder preset, and is
opt-in because it trades a little sharpness for speed.
"""
import os, re, subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFont

PRESETS = {"long": (1920, 1080), "short": (1080, 1920)}
MAX_ZOOM = 1.12          # headroom the prepared image is scaled to, once
CROSSFADE_SECONDS = 0.45
LIVE_WORD_COLOUR = (255, 208, 42)   # #FFD02A, channel caption lock
CAPTION_WORDS_PER_CHUNK = 6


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
    """Resize a scene image ONCE to cover the frame at maximum zoom."""
    scale = max(w / img.width, h / img.height) * MAX_ZOOM
    return img.resize((max(w, int(img.width * scale)),
                       max(h, int(img.height * scale))), Image.LANCZOS)


def _frame_from(prepared, w, h, zoom, cx, resample):
    """Crop the zoom window out of the prepared image and scale to frame."""
    crop_w = min(prepared.width, int(w * MAX_ZOOM / zoom))
    crop_h = min(prepared.height, int(h * MAX_ZOOM / zoom))
    x = int(min(max(cx * prepared.width - crop_w / 2, 0), prepared.width - crop_w))
    y = int(min(max(prepared.height / 2 - crop_h / 2, 0), prepared.height - crop_h))
    return prepared.crop((x, y, x + crop_w, y + crop_h)).resize((w, h), resample)


def _cover(img, w, h, zoom, cx=0.5, cy=0.5):
    """Back-compatible helper: cover-crop an unprepared image."""
    return _frame_from(_prepare(img, w, h), w, h, zoom, cx, Image.LANCZOS)


def caption_overlay(caption, active, w, h, font):
    """Transparent caption strip: white words, live word yellow, no black bar.

    Cached by the caller per (caption, active word), so a scene draws each
    caption state once instead of once per frame.
    """
    words = caption.split()
    strip_h = font.size + int(h * 0.09)
    overlay = Image.new("RGBA", (w, strip_h), (0, 0, 0, 0))
    if not words:
        return overlay
    chunk_start = (active // CAPTION_WORDS_PER_CHUNK) * CAPTION_WORDS_PER_CHUNK
    chunk = words[chunk_start:chunk_start + CAPTION_WORDS_PER_CHUNK]
    d = ImageDraw.Draw(overlay)
    widths = [d.textlength(wd + " ", font=font) for wd in chunk]
    x = (w - sum(widths)) / 2
    y = int(h * 0.02)
    for j, wd in enumerate(chunk):
        colour = LIVE_WORD_COLOUR if chunk_start + j == active else (255, 255, 255)
        d.text((x, y), wd, font=font, fill=colour + (255,),
               stroke_width=3, stroke_fill=(0, 0, 0, 255))
        x += widths[j]
    return overlay


def render(project_dir, scenes, preset="long", draft=False, style=None,
           audio=None, quality="high", workers=None):
    style = style or {}
    w, h = PRESETS[preset]
    fps = 12 if draft else 24
    if draft:
        w, h = w // 2, h // 2
    resample = Image.BILINEAR if quality == "fast" else Image.LANCZOS
    encoder_preset = "superfast" if quality == "fast" else "veryfast"
    zoom_step = 0.005 if quality == "fast" else 0.0025
    workers = workers or 1  # serial + zoom-step cache beats threads here:
    # PIL resize holds the GIL, and the cache removes most resizes anyway.
    # ffmpeg/x264 still uses its own encoder threads.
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
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", encoder_preset, out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    font = _font(max(28, h // 18))
    fade_frames = max(1, int(fps * CROSSFADE_SECONDS))
    total_frames = 0
    prev_frame = None  # last frame of previous scene, for the crossfade

    for i, sc in enumerate(scenes, 1):
        dur = max(0.5, sc["end"] - sc["start"])
        frames = max(1, int(dur * fps))
        path_a = os.path.join(img_dir, f"s{i:02d}.jpg")
        if not os.path.exists(path_a):
            path_a = os.path.join(img_dir, f"s{i:02d}.png")
        img_a = Image.open(path_a).convert("RGB") if os.path.exists(path_a) \
            else Image.new("RGB", (w, h), (16, 16, 24))
        path_b = os.path.join(img_dir, f"s{i:02d}b.jpg")
        img_b = Image.open(path_b).convert("RGB") if os.path.exists(path_b) else None
        prepared_a = _prepare(img_a, w, h)
        prepared_b = _prepare(img_b, w, h) if img_b is not None else None
        camera = sc.get("camera") or style.get("camera", "slow-zoom-in")
        caption = re.sub(r"\[[^\]]+\]", "", sc["text"]).strip()
        words = caption.split()
        overlay_cache = {}

        base_cache = {}

        def base_frame(zoom, cx, blend):
            key = (round(zoom / zoom_step), round(cx / 0.005),
                   None if blend is None else round(blend / 0.05))
            cached = base_cache.get(key)
            if cached is not None:
                return cached
            frame = _frame_from(prepared_a, w, h, zoom, cx, resample)
            if prepared_b is not None and blend is not None:
                frame = Image.blend(
                    frame, _frame_from(prepared_b, w, h, zoom, cx, resample), blend)
            base_cache.clear()  # zoom moves one way: keep only the latest
            base_cache[key] = frame
            return frame

        last_frame = None
        for fr in range(frames):
            p = fr / max(1, frames - 1)
            zoom, cx = camera_params(camera, p)
            blend = min(1.0, (p - 0.45) / 0.4) if prepared_b is not None and p > 0.45 else None
            frame = base_frame(zoom, cx, blend).copy()
            if prev_frame is not None and fr < fade_frames:
                frame = Image.blend(prev_frame, frame, (fr + 1) / (fade_frames + 1))
            if words:
                active = min(len(words) - 1, int(p * len(words)))
                overlay = overlay_cache.get(active)
                if overlay is None:
                    overlay = caption_overlay(caption, active, w, h, font)
                    overlay_cache[active] = overlay
                frame.paste(overlay, (0, h - overlay.height), overlay)
            proc.stdin.write(frame.tobytes())
            last_frame = frame
            total_frames += 1
        prev_frame = last_frame  # only the scene's last frame is kept/copied
    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0 or not os.path.exists(out):
        raise RuntimeError(f"ffmpeg render fail (code {proc.returncode})")
    return {"path": out, "frames": total_frames, "fps": fps, "size": [w, h],
            "workers": workers, "quality": quality}
