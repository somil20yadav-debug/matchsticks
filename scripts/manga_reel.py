"""Manga reel mode: vertical comic pages, one panel popping large at a time.

There is no preset format. The builder gives you the manga-page
mechanics; the look is yours to set (flags or style.json "manga").
The mechanics:

- 1080x1920 reel, manga pages are also portrait 1080x1920 on cream paper.
- Panels are rectangles only -- wide (full width) and tall (half-width
  pairs). Square panels are never generated: they were the part that kept
  getting clipped at the frame edge.
- Series title + part label sit in a black header band on the first page
  only; the last page can carry a TO BE CONTINUED band.
- During the reel the active panel pops large over a darkened page, the
  rest of the page stays dim behind it, and a live caption runs along the
  bottom with the spoken word highlighted.
- Audio is premium but quiet: your own licensed BGM ducked under the
  voice, optional light rain, soft whoosh/shimmer only. No boom-doom.
  Matchsticks ships no music files; bring your own licensed track and
  credit it wherever the licence requires (see docs/MANGA-REEL.md).

Project folder layout (see docs/MANGA-REEL.md):

    my-story/
      frames/scene-01.webp ... scene-NN.webp   (jpg/png also fine)
      lines.txt                                character|line per scene
      lines/line01.mp3 ... lineNN.mp3          one voice file per line
                                               (reel/lines.txt + reel/lines/
                                               are also recognised)

CLI: python matchsticks.py manga <slug-or-folder> --title "THREAD" --part 4
"""
import glob
import os
import subprocess
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

# Split by job (Day 3): settings / layout / pages / audio / render.
# This module is the front door: it re-exports every name the old
# single file had, so `import manga_reel` and all commands work as before.
from manga_audio import _add, _decode, _envelope, _lowpass, _rms_db, _scale_to, _voice_segment, build_mix
from manga_layout import _DANGLING, _PATTERNS, _ROW_WEIGHT, _group_sizes, line_pause, panel_caption, parse_lines, plan_pages, word_timings
from manga_pages import _draw_panel_caption, _fill, _font, compose_pages
from manga_render import _GRADIENT, _ease, _make_bg, _panel_scale, _panel_sprite, _teaser_seconds, _title_visible
from manga_settings import (
    ANTON, BLACK, BOLD, CENTER_Y, COL_W, CREAM, DEFAULT_MANGA_SETTINGS, FPS,
    GUTTER, H, MANGA_FLAG_HELP, MARGIN, MAX_PANEL_H, MAX_PANEL_W, PAGE_W, RED,
    SCRIPTS_DIR, SR, W, WHITE, _BOLD_CANDIDATES, _BOOL_KEYS, _COLOUR_KEYS,
    _DICT_KEYS, _FLOAT_KEYS, _INT_KEYS, _coerce, _coerce_dict, _hex,
    _scene_no, parse_manga_flags, resolve_manga_settings,
)


def find_project_assets(project_dir):
    """Locate scenes, lines.txt and voice files in the recognised layouts."""
    scene_files = []
    for folder in ("frames", "scenes", "img/clean", "img", "."):
        found = sorted(
            f for ext in ("webp", "jpg", "jpeg", "png")
            for f in glob.glob(os.path.join(project_dir, folder, f"scene-*.{ext}")))
        if found:
            scene_files = found
            break
    lines_path = next((p for p in (os.path.join(project_dir, "lines.txt"),
                                   os.path.join(project_dir, "reel", "lines.txt"))
                       if os.path.exists(p)), None)
    voice_files = []
    for folder in ("lines", "reel/lines", "voice"):
        found = sorted(
            f for ext in ("mp3", "wav", "m4a", "ogg")
            for f in glob.glob(os.path.join(project_dir, folder, f"line*.{ext}")))
        if found:
            voice_files = found
            break
    return scene_files, lines_path, voice_files


def build_manga_reel(project_dir, settings=None, bgm=None, rain=None,
                     shimmer_at=(), out=None):
    """Render one manga reel. Returns a report dict with the output path,
    duration, page/scene counts and the timing slots used."""
    project_dir = os.path.abspath(project_dir)
    settings = resolve_manga_settings(settings, project_dir)
    scene_files, lines_path, voice_files = find_project_assets(project_dir)
    if not scene_files:
        raise FileNotFoundError(
            f"no scene images (frames/scene-01.webp ...) in {project_dir}")
    if not lines_path:
        raise FileNotFoundError(f"no lines.txt in {project_dir}")
    with open(lines_path, encoding="utf-8") as f:
        lines = parse_lines(f.read())
    n = min(len(scene_files), len(lines), len(voice_files) or len(lines))
    if len(voice_files) < len(lines):
        raise FileNotFoundError(
            f"need one voice file per line: {len(lines)} lines, "
            f"{len(voice_files)} files in lines/ (line01.mp3 ...)")
    if n != len(lines):
        print(f"[manga] using first {n} scenes "
              f"({len(scene_files)} images, {len(lines)} lines)")
    lines, scene_files, voice_files = lines[:n], scene_files[:n], voice_files[:n]

    title = (settings["title"] or os.path.basename(project_dir)).upper()
    part = settings["part"]
    part_label = None
    if part is not None:
        part_label = str(part).upper()
        if not part_label.startswith("PART"):
            part_label = f"PART {part_label}"

    plan = plan_pages(n, to_be_continued=settings["to_be_continued"],
                      margin=settings["margin"], gutter=settings["gutter"],
                      header_on=settings["header_on"])
    scene_images = [Image.open(f).convert("RGB") for f in scene_files]
    pages = compose_pages(scene_images, lines, plan, title, part_label,
                          panel_captions=settings["panel_captions_on"],
                          to_be_continued=settings["to_be_continued"],
                          settings=settings)
    mix, slots, duration = build_mix(voice_files, lines, settings,
                                     bgm=bgm, rain=rain, shimmer_at=shimmer_at)
    teaser_s = _teaser_seconds(settings, n)
    if teaser_s:
        # Hook first: the chosen strong frame flashes before scene one;
        # voice, captions and pops all shift by the teaser length.
        pad = np.zeros((int(teaser_s * SR), 2), dtype=np.float32)
        mix = np.concatenate([pad, mix])
        slots = [(s + teaser_s, e + teaser_s) for s, e in slots]
        duration += teaser_s

    out = out or os.path.join(project_dir, "exports",
                              f"{os.path.basename(project_dir)}_manga_9x16.mp4")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    mix_path = os.path.join(os.path.dirname(os.path.abspath(out)), ".manga_mix.wav")
    with wave.open(mix_path, "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(SR)
        wav.writeframes((np.clip(mix, -0.98, 0.98) * 32767).astype(np.int16).tobytes())

    scene_page = {s: p for p, page in enumerate(plan) for s, _ in page}
    sprites = {s: _panel_sprite(pages[scene_page[s]], box)
               for page in plan for s, box in page}
    backgrounds = [_make_bg(p) for p in pages]
    pop_t = [teaser_s] + [slots[i][0] - 0.12 for i in range(1, n)]
    chunks = []
    for i, (_, spoken) in enumerate(lines):
        words = word_timings(spoken, slots[i][0], slots[i][1])
        for k in range(0, len(words), 6):
            chunk = words[k:k + 6]
            if chunk:
                chunks.append((chunk[0][1], chunk))
    f_title = _font(ANTON, 78)
    f_cap = _font(ANTON, settings["caption_size"])
    cap_colour = _hex(settings["caption_colour"])
    cap_active = _hex(settings["caption_active_colour"])
    sprite_cache = {}

    def draw_caption(frame, t):
        current = None
        for start, chunk in chunks:
            if t >= start - 0.05:
                current = chunk
        if not current or t > current[-1][2] + 0.7:
            return
        draw = ImageDraw.Draw(frame)
        rows, row, row_w = [], [], 0
        for word in current:
            ww = draw.textlength(word[0].upper(), font=f_cap) + 18
            if row_w + ww > 960 and row:
                rows.append(row)
                row, row_w = [], 0
            row.append(word)
            row_w += ww
        if row:
            rows.append(row)
        y = 1646 + (30 if len(rows) == 1 else 0)
        for row in rows:
            total = sum(draw.textlength(w[0].upper(), font=f_cap) + 18 for w in row) - 18
            x = (W - total) / 2
            for word, w_start, w_end in row:
                text = word.upper()
                active = w_start - 0.03 <= t <= w_end + 0.05
                draw.text((x, y), text, font=f_cap,
                          fill=cap_active if active else cap_colour,
                          stroke_width=2, stroke_fill=(0, 0, 0))
                x += draw.textlength(text, font=f_cap) + 18
            y += 84

    accent = _hex(settings["accent_colour"])

    def make_frame(t):
        if teaser_s and t < teaser_s:
            # Hook flash: the strong frame pops large with a fast push-in,
            # then a white blink hands over to scene one.
            scene = settings["hook_teaser_scene"] - 1
            frame = backgrounds[scene_page[scene]].copy()
            sprite = sprites[scene]
            scale = 0.92 + 0.13 * _ease(t / teaser_s)
            pw = min(int(sprite.width * scale), W - 100)
            ph = min(int(sprite.height * scale), 1400)
            big = sprite.resize((pw, ph), Image.LANCZOS)
            frame.paste(big, ((W - pw) // 2, CENTER_Y - ph // 2))
            if t > teaser_s - 0.12:
                a = (t - (teaser_s - 0.12)) / 0.12
                frame = Image.blend(frame, Image.new("RGB", (W, H),
                                                     (255, 255, 255)), a * 0.85)
            return frame
        scene = 0
        for i in range(n):
            if t >= pop_t[i] - 0.02:
                scene = i
        page_no = scene_page[scene]
        frame = backgrounds[page_no].copy()
        first_scene = plan[page_no][0][0]
        if page_no > 0 and t < pop_t[first_scene] + 0.35:
            a = max(0.0, min(1.0, (t - pop_t[first_scene] + 0.05) / 0.35))
            frame = Image.blend(backgrounds[page_no - 1], backgrounds[page_no], _ease(a))
        if t < 0.30:
            frame = Image.blend(Image.new("RGB", (W, H), (0, 0, 0)), frame, _ease(t / 0.30))
        sprite = sprites[scene]
        scale = _panel_scale((t - pop_t[scene]) * settings["pop_speed"],
                             slots[scene][1] - pop_t[scene])
        pw, ph = int(sprite.width * scale), int(sprite.height * scale)
        pw, ph = min(pw, W - 100), min(ph, 1400)   # never touches the edge
        key = (scene, pw, ph)
        big = sprite_cache.get(key)
        if big is None:
            if len(sprite_cache) > 400:
                sprite_cache.clear()
            big = sprite.resize((pw, ph), Image.LANCZOS)
            sprite_cache[key] = big
        x, y = (W - pw) // 2, CENTER_Y - ph // 2
        shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rectangle([x + 10, y + 16, x + pw + 10, y + ph + 16],
                                         fill=(0, 0, 0, 190))
        frame = Image.alpha_composite(
            frame.convert("RGBA"), shadow.filter(ImageFilter.GaussianBlur(10))).convert("RGB")
        age = t - pop_t[scene]
        if 0 <= age < 0.12:
            big = Image.blend(frame.crop((x, y, x + pw, y + ph)), big, _ease(age / 0.12))
        frame.paste(big, (x, y))
        final_hold = t > slots[-1][1] + 0.25
        if final_hold and settings["to_be_continued"] and len(pages) > 1:
            a = min(1.0, (t - slots[-1][1] - 0.25) / 0.45)
            frame = Image.blend(frame, pages[-1], _ease(a))
        if not final_hold:
            draw = ImageDraw.Draw(frame)
            if _title_visible(settings, page_no):
                tw = draw.textlength(title, font=f_title)
                draw.text(((W - tw) / 2, 34), title, font=f_title,
                          fill=(255, 255, 255),
                          stroke_width=2, stroke_fill=(0, 0, 0))
                draw.line([((W - tw) / 2, 132), ((W + tw) / 2, 132)],
                          fill=accent, width=5)
            if settings["caption_on"]:
                draw.line([(140, 1612), (W - 140, 1612)], fill=accent, width=4)
                draw_caption(frame, t)
        return frame

    cover_path = os.path.splitext(out)[0] + "_cover.jpg"
    make_frame(min(1.2, duration / 2)).save(cover_path, quality=90)

    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", mix_path,
         "-c:v", "libx264", "-preset", settings["preset"], "-crf", str(settings["crf"]),
         "-profile:v", "high", "-level", "4.2",
         "-maxrate", str(settings["maxrate"]), "-bufsize", "40M",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", settings["audio_bitrate"],
         "-shortest", out], stdin=subprocess.PIPE)
    try:
        for frame_no in range(int(duration * FPS)):
            proc.stdin.write(make_frame(frame_no / FPS).tobytes())
    finally:
        proc.stdin.close()
        proc.wait()
    os.remove(mix_path)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed with code {proc.returncode}")
    return {"out": out, "cover": cover_path, "duration": round(duration, 2),
            "scenes": n, "pages": len(pages), "slots": slots,
            "hook_teaser_scene": settings["hook_teaser_scene"] if teaser_s else None,
            "hook_teaser_seconds": teaser_s,
            "scene_hold": settings["scene_hold"],
            "premium_audio": bool(bgm or rain)}
