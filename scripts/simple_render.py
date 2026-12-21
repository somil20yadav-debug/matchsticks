"""Lightweight renderer: image + code motion only (no video clips, ever).

Camera movement default (slow zoom/pan), two-image scenes crossfade
in before/after states, captions burned with PIL, ffmpeg encodes.
Presets: long 1920x1080, short 1080x1920; draft = smaller + faster.
"""
import os, re, subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFont

PRESETS = {"long": (1920, 1080), "short": (1080, 1920)}


def _font(size):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "C:/Windows/Fonts/arialbd.ttf"):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def _cover(img, w, h, zoom, cx=0.5, cy=0.5):
    scale = max(w / img.width, h / img.height) * zoom
    nw, nh = int(img.width * scale), int(img.height * scale)
    img = img.resize((nw, nh), Image.LANCZOS)
    x = int(min(max(cx * nw - w / 2, 0), nw - w))
    y = int(min(max(cy * nh - h / 2, 0), nh - h))
    return img.crop((x, y, x + w, y + h))


def render(project_dir, scenes, preset="long", draft=False, style=None, audio=None):
    style = style or {}
    w, h = PRESETS[preset]
    fps = 12 if draft else 24
    if draft:
        w, h = w // 2, h // 2
    img_dir = os.path.join(project_dir, "img", "clean")
    exports = os.path.join(project_dir, "exports")
    os.makedirs(exports, exist_ok=True)
    name = os.path.basename(os.path.abspath(project_dir))
    out = os.path.join(exports, f"{name}_{preset}{'_draft' if draft else ''}.mp4")
    audio = audio or os.path.join(project_dir, "mix.wav")
    cmd = ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{w}x{h}", "-r", str(fps), "-i", "-"]
    if os.path.exists(audio):
        cmd += ["-i", audio, "-c:a", "aac", "-shortest"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast", out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    accent = style.get("accent", "#f5c542")
    font = _font(max(28, h // 22))
    total_frames = 0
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
        camera = sc.get("camera") or style.get("camera", "slow-zoom-in")
        caption = re.sub(r"\[[^\]]+\]", "", sc["text"]).strip()
        for fr in range(frames):
            p = fr / max(1, frames - 1)
            if "zoom-out" in camera:
                zoom, cx = 1.18 - 0.18 * p, 0.5
            elif "pan" in camera:
                zoom, cx = 1.12, 0.35 + 0.3 * p
            else:  # slow-zoom-in default
                zoom, cx = 1.0 + 0.18 * p, 0.5
            frame = _cover(img_a, w, h, zoom, cx)
            if img_b is not None and p > 0.45:  # two-image change over ~2s
                blend = min(1.0, (p - 0.45) / 0.4)
                frame = Image.blend(frame, _cover(img_b, w, h, zoom, cx), blend)
            d = ImageDraw.Draw(frame, "RGBA")
            d.rectangle([0, h - h // 6, w, h], fill=(0, 0, 0, 150))
            words, lines, line = caption.split(), [], ""
            for word in words:
                if d.textlength(line + " " + word, font=font) > w * 0.88 and line:
                    lines.append(line); line = word
                else:
                    line = (line + " " + word).strip()
            if line:
                lines.append(line)
            y = h - h // 6 + 14
            for ln in lines[:2]:
                tw = d.textlength(ln, font=font)
                d.text(((w - tw) / 2, y), ln, font=font, fill=(255, 255, 255),
                       stroke_width=2, stroke_fill=(0, 0, 0))
                y += font.size + 6
            d.rectangle([0, h - 6, int(w * p), h], fill=accent)
            proc.stdin.write(np.asarray(frame, dtype=np.uint8).tobytes())
            total_frames += 1
    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0 or not os.path.exists(out):
        raise RuntimeError(f"ffmpeg render fail (code {proc.returncode})")
    return {"path": out, "frames": total_frames, "fps": fps, "size": [w, h]}
