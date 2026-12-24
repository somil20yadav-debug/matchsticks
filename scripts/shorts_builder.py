"""Full-Bleed 9:16 Viral Shorts & Reels Engine for StickmanHybrid.
Renders television & mobile-first vertical documentaries (1080x1920):
1. Smart Pan-and-Scan: Follows subject based on composition metadata (no blind center crop).
2. Dynamic Card Renderer: Big glowing typography cards for statistic scenes (zero black frames).
3. 5 Documentary Fonts: 'anton', 'bahnschrift', 'impact', 'segoe', 'consolas'.
4. 4 Caption Styles: 'minimal' (no shadows), 'pill' (dark badge), 'glow' (ambient blur), 'classic'.
5. Audio Sync: Exact slice of mix.wav with smooth fade-in/fade-out.

Usage:
    python scripts/shorts_builder.py <slug> [--start 0.0] [--duration 15.0] [--name short_hook] [--font anton] [--style minimal]
    python scripts/shorts_builder.py <slug> --mode reel --title "Hook title"

Reel layout v2 (--mode reel, 1080x1920): hook title on top, the scene
image filling the middle (contain-fit over a blurred, darkened cover
background, so nothing is cropped), live captions at the bottom.
"""

import csv, glob, json, math, os, re, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from scipy.io import wavfile

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(BASE_DIR, "scripts")
sys.path.append(SCRIPTS_DIR)

from caption_renderer import CaptionEngine, resolve_font
from project_resolver import resolve_project_dir

# --- Reel layout v2 zones (1080x1920): title / image / caption ---
REEL_W, REEL_H = 1080, 1920
REEL_TITLE_ZONE = (0, 0, REEL_W, 360)
REEL_IMAGE_ZONE = (0, 360, REEL_W, 1500)
REEL_CAPTION_ZONE = (0, 1500, REEL_W, REEL_H)
REEL_BG = (12, 12, 18)


def _wrap_text(draw, text, font, max_w):
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if draw.textlength(trial, font=font) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


# --- Black-mode reel header (23 Dec format lock) ---
# Blue username badge readable on a phone, big title taking most of the
# width, 16:9 scene whole in the middle, caption below. Sizes are for
# the 1080-wide canvas.
BADGE_SIZE = 48
BADGE_COLOUR = "#58a6ff"
TITLE_MAX_SIZE = 100
TITLE_MIN_SIZE = 44
TITLE_MAX_W = REEL_W - 80

# --- Reel format settings ---
# Every part of the reel format is a setting, not a fixed look: each
# creator formats reels their own way. The defaults below are the
# current locked format, so with no setting changed the output is
# exactly what it was before settings existed. Override per render
# with CLI flags (see REEL_FLAG_HELP) or per project in style.json:
#   {"reel": {"badge_text": "@you", "badge_colour": "#FF0000",
#             "motion_on": false}}
# CLI flags win over style.json, style.json wins over the defaults.
# A value of None means "keep the mode's built-in behaviour" (auto-fit
# title, per-mode caption size/colours/background).
DEFAULT_REEL_SETTINGS = {
    "badge_text": "@echoes.unsealed",
    "badge_size": BADGE_SIZE,
    "badge_colour": BADGE_COLOUR,
    "badge_on": True,
    "title_size": None,          # None = auto-fit (biggest that fits)
    "title_colour": "#FFFFFF",
    "title_on": True,
    "caption_size": None,        # None = mode default (58 black, 64 reel)
    "caption_colour": "#FFFFFF",
    "caption_active_colour": None,  # None = mode default yellow
    "motion_on": True,
    "motion_zoom": 0.07,         # zoom travel, fraction of fit size
    "motion_speed": 1.0,         # how fast the zoom completes
    "background_colour": None,   # None = black / reel dark background
}

_BOOL_KEYS = ("badge_on", "title_on", "motion_on")
_INT_KEYS = ("badge_size", "title_size", "caption_size")
_FLOAT_KEYS = ("motion_zoom", "motion_speed")
_COLOUR_KEYS = ("badge_colour", "title_colour", "caption_colour",
                "caption_active_colour", "background_colour")

REEL_FLAG_HELP = """Reel format settings (defaults = current locked format):
  --badge "@you"          badge text        --no-badge
  --badge-size 48         badge size px     --badge-colour "#58a6ff"
  --title-size 72         fixed title px (default: auto-fit)  --no-title
  --title-colour "#fff"   title colour
  --caption-size 58       caption size px   --caption-colour "#fff"
  --caption-active-colour "#FFD02A"         spoken-word colour
  --no-motion             static scene      --motion-zoom 0.07
  --motion-speed 1.0      zoom speed        --background "#000000"
  Or set them per project in style.json under "reel": {...}."""


def _coerce_setting(key, value):
    if value is None:
        return None
    if key in _BOOL_KEYS:
        if isinstance(value, str):
            return value.strip().lower() not in ("0", "false", "no", "off")
        return bool(value)
    if key in _INT_KEYS:
        value = int(value)
        if value <= 0:
            raise ValueError(f"reel setting {key} must be positive, got {value}")
        return value
    if key in _FLOAT_KEYS:
        value = float(value)
        if key == "motion_zoom" and not 0 <= value <= 0.5:
            raise ValueError("reel setting motion_zoom must be between 0 and 0.5")
        if key == "motion_speed" and value <= 0:
            raise ValueError("reel setting motion_speed must be positive")
        return value
    if key in _COLOUR_KEYS:
        value = str(value).strip()
        if not re.fullmatch(r"#[0-9a-fA-F]{3}([0-9a-fA-F]{3})?", value):
            raise ValueError(f"reel setting {key} must be a hex colour like #58a6ff, got {value!r}")
        return value
    return value


def resolve_reel_settings(overrides=None, project_dir=None):
    """Defaults <- project style.json "reel" <- explicit overrides."""
    settings = dict(DEFAULT_REEL_SETTINGS)
    explicit = set()
    if project_dir:
        path = os.path.join(project_dir, "style.json")
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    saved = json.load(f).get("reel") or {}
            except (ValueError, AttributeError):
                saved = {}
            for key, value in saved.items():
                if key in settings:
                    settings[key] = _coerce_setting(key, value)
                    explicit.add(key)
    for key, value in (overrides or {}).items():
        if key not in settings:
            raise ValueError(f"unknown reel setting: {key} "
                             f"(known: {', '.join(sorted(settings))})")
        if value is not None:
            settings[key] = _coerce_setting(key, value)
            explicit.add(key)
    settings["_explicit"] = explicit
    return settings


def parse_reel_flags(argv):
    """CLI flags -> settings overrides dict (shared by both CLIs)."""
    def opt(name):
        return argv[argv.index(name) + 1] if name in argv and argv.index(name) + 1 < len(argv) else None
    flags = {
        "badge_text": opt("--badge"), "badge_size": opt("--badge-size"),
        "badge_colour": opt("--badge-colour") or opt("--badge-color"),
        "title_size": opt("--title-size"),
        "title_colour": opt("--title-colour") or opt("--title-color"),
        "caption_size": opt("--caption-size"),
        "caption_colour": opt("--caption-colour") or opt("--caption-color"),
        "caption_active_colour": opt("--caption-active-colour") or opt("--caption-active-color"),
        "motion_zoom": opt("--motion-zoom"), "motion_speed": opt("--motion-speed"),
        "background_colour": opt("--background"),
    }
    overrides = {k: v for k, v in flags.items() if v is not None}
    if "--no-badge" in argv:
        overrides["badge_on"] = False
    if "--no-title" in argv:
        overrides["title_on"] = False
    if "--no-motion" in argv:
        overrides["motion_on"] = False
    return overrides


def _hex_rgb(colour):
    colour = colour.lstrip("#")
    if len(colour) == 3:
        colour = "".join(c * 2 for c in colour)
    return tuple(int(colour[i:i + 2], 16) for i in (0, 2, 4))


def fit_title(draw, text, font_name="anton", max_w=TITLE_MAX_W,
              max_size=TITLE_MAX_SIZE, min_size=TITLE_MIN_SIZE):
    """Largest title size that fits the width in at most two lines.

    Short titles render big (scroll-stopping); long titles wrap to two
    lines and shrink instead of clipping off the edges.
    Returns (font, lines, size).
    """
    text = text.upper()
    for size in range(max_size, min_size - 1, -4):
        font = resolve_font(font_name, size)
        lines = _wrap_text(draw, text, font, max_w)
        if len(lines) <= 2 and all(
                draw.textlength(line, font=font) <= max_w for line in lines):
            return font, lines, size
    font = resolve_font(font_name, min_size)
    return font, _wrap_text(draw, text, font, max_w)[:2], min_size


def draw_black_header(frame, badge_text, hook_title, vid_y, font="anton",
                      settings=None):
    """Badge + title in the black band above the scene. Returns the
    (badge_size, title_size) actually used, for QC/tests (0 = off).
    All look values come from reel settings; defaults reproduce the
    locked format exactly."""
    st = settings or resolve_reel_settings()
    draw = ImageDraw.Draw(frame)
    badge_str = badge_text or st["badge_text"]
    show_badge = bool(st["badge_on"] and badge_str)
    show_title = bool(st["title_on"] and hook_title)
    if show_title:
        if st["title_size"]:
            title_size = st["title_size"]
            font_title = resolve_font(font, title_size)
            lines = _wrap_text(draw, hook_title.upper(), font_title,
                               TITLE_MAX_W)[:3]
        else:
            font_title, lines, title_size = fit_title(draw, hook_title, font)
    else:
        font_title, lines, title_size = None, [], 0
    badge_size = st["badge_size"] if show_badge else 0
    line_h = int(title_size * 1.12) if show_title else 0
    header_h = (badge_size + 18 if show_badge else 0) + line_h * len(lines)
    # Sit the header just above the scene, like the format reference.
    y = max(40, vid_y - header_h - 36)
    if show_badge:
        font_badge = resolve_font("bahnschrift", badge_size)
        bw = draw.textlength(badge_str, font=font_badge)
        draw.text(((REEL_W - bw) / 2, y), badge_str, font=font_badge,
                  fill=st["badge_colour"])
        y += badge_size + 18
    for line in lines:
        tw = draw.textlength(line, font=font_title)
        draw.text(((REEL_W - tw) / 2, y), line, font=font_title,
                  fill=st["title_colour"])
        y += line_h
    return badge_size, title_size


def black_scene_box(base_img, prog, scene_index=0, W=REEL_W, H=REEL_H,
                    settings=None):
    """Scene size/position for black mode with gentle camera motion.

    The whole 16:9 scene stays uncropped: motion is a slow zoom between
    93% and 100% of the fit size (push on even scenes, pull on odd),
    never larger than the fit, so nothing is ever cut off.
    Returns (vid_w, vid_h, vid_x, vid_y).
    """
    bw, bh = base_img.size
    aspect = bh / max(bw, 1)
    vid_w, vid_h = W, int(W * aspect)
    if vid_h > H:
        vid_h, vid_w = H, int(H / aspect)
    st = settings or resolve_reel_settings()
    if not st["motion_on"]:
        zoom = 1.0
    else:
        p = min(max(prog * st["motion_speed"], 0.0), 1.0)
        ease = 0.5 - 0.5 * math.cos(p * math.pi)
        amount = st["motion_zoom"]
        zoom = (1.0 - amount + amount * ease if scene_index % 2 == 0
                else 1.0 - amount * ease)
    w, h = max(2, int(vid_w * zoom)), max(2, int(vid_h * zoom))
    return w, h, (W - w) // 2, (H - h) // 2


def reel_image_panel(base_img, zone=REEL_IMAGE_ZONE):
    """Image filling the middle zone: blurred cover background + the full
    image contain-fit on top (blur-fit, zero cropping of the artwork)."""
    zw, zh = zone[2] - zone[0], zone[3] - zone[1]
    scale = max(zw / base_img.width, zh / base_img.height)
    bg = base_img.resize((max(zw, int(base_img.width * scale)),
                          max(zh, int(base_img.height * scale))),
                         Image.Resampling.LANCZOS)
    x = (bg.width - zw) // 2
    y = (bg.height - zh) // 2
    bg = bg.crop((x, y, x + zw, y + zh)).filter(
        ImageFilter.GaussianBlur(radius=28))
    bg = Image.blend(bg, Image.new("RGB", (zw, zh), (0, 0, 0)), 0.35)
    fit = min(zw / base_img.width, zh / base_img.height)
    fg = base_img.resize((max(1, int(base_img.width * fit)),
                          max(1, int(base_img.height * fit))),
                         Image.Resampling.LANCZOS)
    bg.paste(fg, ((zw - fg.width) // 2, (zh - fg.height) // 2))
    return bg


def render_reel_frame(base_img, title="", caption_words=None, active=-1,
                      font="anton", panel=None, settings=None,
                      badge_text=None):
    """One 1080x1920 reel frame: title top, image middle, caption bottom.

    ``caption_words`` is the on-screen phrase; ``active`` indexes the live
    spoken word (yellow), -1 for none. ``panel`` lets the caller cache
    reel_image_panel() per scene image instead of blurring every frame.
    """
    st = settings or resolve_reel_settings()
    bg = _hex_rgb(st["background_colour"]) if st["background_colour"] else REEL_BG
    frame = Image.new("RGB", (REEL_W, REEL_H), bg)
    frame.paste(panel if panel is not None else reel_image_panel(base_img),
                (REEL_IMAGE_ZONE[0], REEL_IMAGE_ZONE[1]))
    draw = ImageDraw.Draw(frame)
    # Badge in reel mode only when a badge text was explicitly given
    # (the default reel layout has no badge; black mode always has one).
    if st["badge_on"] and badge_text:
        font_badge = resolve_font("bahnschrift", st["badge_size"])
        bw = draw.textlength(badge_text, font=font_badge)
        draw.text(((REEL_W - bw) / 2, 28), badge_text, font=font_badge,
                  fill=st["badge_colour"])
    if title and st["title_on"]:
        title_size = st["title_size"] or 72
        font_title = resolve_font(font, title_size)
        lines = _wrap_text(draw, title.upper(), font_title, REEL_W - 120)[:3]
        line_h = int(title_size * 84 / 72)
        y = REEL_TITLE_ZONE[1] + (REEL_TITLE_ZONE[3] - REEL_TITLE_ZONE[1]
                                  - line_h * len(lines)) // 2
        for line in lines:
            tw = draw.textlength(line, font=font_title)
            draw.text(((REEL_W - tw) / 2, y), line, font=font_title,
                      fill=st["title_colour"], stroke_width=2,
                      stroke_fill="#000000")
            y += line_h
    if caption_words:
        cap_size = st["caption_size"] or 64
        font_cap = resolve_font(font, cap_size)
        widths = [draw.textlength(wd + " ", font=font_cap)
                  for wd in caption_words]
        # Shrink-to-fit a long phrase instead of clipping the edges.
        total = sum(widths)
        if total > REEL_W - 80:
            font_cap = resolve_font(font, max(36, int(cap_size * (REEL_W - 80) / total)))
            widths = [draw.textlength(wd + " ", font=font_cap)
                      for wd in caption_words]
            total = sum(widths)
        x = (REEL_W - total) / 2
        y = REEL_CAPTION_ZONE[1] + (REEL_CAPTION_ZONE[3]
                                    - REEL_CAPTION_ZONE[1] - 80) // 2
        for j, wd in enumerate(caption_words):
            colour = ((st["caption_active_colour"] or "#FFD02A")
                      if j == active else st["caption_colour"])
            draw.text((x, y), wd, font=font_cap, fill=colour,
                      stroke_width=3, stroke_fill="#000000")
            x += widths[j]
    return frame


def slice_audio(mix_path, out_slice_path, start_t, duration_t):
    """Slices a section of mix.wav and applies audio fades."""
    fs, data = wavfile.read(mix_path)
    start_sample = int(start_t * fs)
    end_sample = min(start_sample + int(duration_t * fs), len(data))
    chunk = data[start_sample:end_sample].copy()

    fade_in_len = min(int(fs * 0.15), len(chunk))
    fade_out_len = min(int(fs * 0.4), len(chunk))

    if fade_in_len > 0:
        chunk[:fade_in_len] = (chunk[:fade_in_len] * np.linspace(0, 1, fade_in_len)[:, None] if chunk.ndim > 1 
                               else chunk[:fade_in_len] * np.linspace(0, 1, fade_in_len))
    if fade_out_len > 0:
        chunk[-fade_out_len:] = (chunk[-fade_out_len:] * np.linspace(1, 0, fade_out_len)[:, None] if chunk.ndim > 1 
                                 else chunk[-fade_out_len:] * np.linspace(1, 0, fade_out_len))

    wavfile.write(out_slice_path, fs, chunk)
    return out_slice_path


def load_shot_composition(project_dir):
    """Reads composition spacing from SHOTS.tsv for smart pan-and-scan."""
    shots_tsv = os.path.join(project_dir, "SHOTS.tsv")
    comp_map = {}
    if os.path.exists(shots_tsv):
        with open(shots_tsv, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f, delimiter="\t")
            for r in reader:
                sid = r.get("id", "").strip()
                comp_map[sid] = r.get("space", "center").lower().strip()
    return comp_map


def build_short_video(slug, start_t=0.0, duration=15.0, short_name="short_9x16", font="anton", style="minimal", mode="black", hook_title=None, badge_text=None, fps=30, reel_settings=None):
    project_dir = resolve_project_dir(slug)
    # Reel format settings: defaults <- style.json "reel" <- caller.
    settings = resolve_reel_settings(reel_settings, project_dir)
    if badge_text:
        settings["badge_text"] = badge_text
        settings["_explicit"].add("badge_text")
    if not os.path.exists(project_dir):
        sys.exit(f"[ERROR] Project '{slug}' not found.")

    mix_path = os.path.join(project_dir, "mix.wav")
    if not os.path.exists(mix_path):
        mix_path = os.path.join(project_dir, "VO.wav")
    if not os.path.exists(mix_path):
        sys.exit(f"[ERROR] No audio found in {project_dir}")

    edl_path = os.path.join(project_dir, "edl.json")
    words_path = os.path.join(project_dir, "WORDS.tsv")
    clean_img_dir = os.path.join(project_dir, "img", "clean")
    comp_map = load_shot_composition(project_dir)

    fs_check, data_check = wavfile.read(mix_path)
    total_audio_dur = len(data_check) / fs_check
    if duration is None or duration <= 0:
        duration = total_audio_dur - start_t
    elif duration == 15.0 and "--duration" not in sys.argv:
        duration = total_audio_dur - start_t

    end_t = start_t + duration
    print(f"=== Full-Bleed 9:16 Shorts Engine: Clipping '{slug}' ({start_t:.1f}s - {end_t:.1f}s) ===")
    print(f"    Font: '{font.upper()}' | Caption Style: '{style.upper()}'")

    # Auto-resolve hook_title & badge from metadata if not explicitly provided
    if not hook_title:
        for meta_file in ["METADATA.json", "metadata.json"]:
            mp = os.path.join(project_dir, meta_file)
            if os.path.exists(mp):
                try:
                    with open(mp, "r", encoding="utf-8") as mf:
                        mdata = json.load(mf)
                        hook_title = mdata.get("title") or mdata.get("hook_title") or mdata.get("topic")
                        if not badge_text:
                            badge_text = mdata.get("badge")
                        break
                except Exception:
                    pass

    # 1. Slice Audio
    temp_dir = os.path.join(project_dir, "temp_short")
    os.makedirs(temp_dir, exist_ok=True)
    short_audio_path = os.path.join(temp_dir, "short_audio.wav")
    slice_audio(mix_path, short_audio_path, start_t, duration)
    print(f"[OK] Sliced audio for {duration}s Short.")

    # 2. Match Scenes & Composition
    scenes = []
    last_valid_img = None
    scenes_tsv = os.path.join(project_dir, "SCENES.tsv")

    if os.path.exists(edl_path):
        with open(edl_path, "r", encoding="utf-8") as f:
            edl = json.load(f)
        for sc in edl.get("scenes", []):
            sc_t0 = sc.get("t0", 0.0)
            sc_t1 = sc.get("t1", 0.0)
            if sc_t1 >= start_t and sc_t0 <= end_t:
                img_rel = sc.get("img", "")
                is_card = (img_rel.lower() == "card" or not img_rel.startswith("img/"))
                img_path = None
                sid = str(sc.get("scene_idx", 0) + 1)
                space = comp_map.get(sid, "center")

                if not is_card:
                    base = os.path.splitext(os.path.basename(img_rel))[0]
                    cand_png = os.path.join(clean_img_dir, f"{base}.png")
                    cand_webp = os.path.join(project_dir, "img", f"{base}.webp")
                    cand_jpg = os.path.join(clean_img_dir, f"{base}.jpg")
                    if os.path.exists(cand_png):
                        img_path = cand_png
                    elif os.path.exists(cand_webp):
                        img_path = cand_webp
                    elif os.path.exists(cand_jpg):
                        img_path = cand_jpg
                    elif os.path.exists(os.path.join(project_dir, img_rel)):
                        img_path = os.path.join(project_dir, img_rel)
                    if img_path:
                        last_valid_img = img_path

                cam_move = ""
                if isinstance(sc.get("parallax_effect"), dict):
                    cam_move = sc["parallax_effect"].get("move", "")
                elif isinstance(sc.get("base_effect"), dict):
                    cam_move = sc["base_effect"].get("move", "")

                scenes.append({
                    "t0": sc_t0 - start_t,
                    "t1": sc_t1 - start_t,
                    "is_card": is_card,
                    "img_path": img_path or last_valid_img,
                    "space": space,
                    "cam_move": cam_move,
                    "text": sc.get("text", "")
                })

    elif os.path.exists(scenes_tsv):
        with open(scenes_tsv, "r", encoding="utf-8") as f:
            raw_rows = [r for r in csv.DictReader(f, delimiter="\t") if r.get("cue") is not None]
        for i, row in enumerate(raw_rows):
            try:
                sc_t0 = float(row.get("cue", 0.0))
            except ValueError:
                continue
            if i + 1 < len(raw_rows):
                try:
                    sc_t1 = float(raw_rows[i+1].get("cue", end_t))
                except ValueError:
                    sc_t1 = end_t
            else:
                sc_t1 = end_t

            if sc_t1 >= start_t and sc_t0 <= end_t:
                img_rel = row.get("img", "")
                is_card = (img_rel.lower() == "card" or not img_rel.startswith("img/"))
                img_path = None
                sid = str(i + 1)
                space = comp_map.get(sid, "center")

                if not is_card:
                    base = os.path.splitext(os.path.basename(img_rel))[0]
                    cand_png = os.path.join(clean_img_dir, f"{base}.png")
                    cand_webp = os.path.join(project_dir, "img", f"{base}.webp")
                    cand_jpg = os.path.join(clean_img_dir, f"{base}.jpg")
                    if os.path.exists(cand_png):
                        img_path = cand_png
                    elif os.path.exists(cand_webp):
                        img_path = cand_webp
                    elif os.path.exists(cand_jpg):
                        img_path = cand_jpg
                    elif os.path.exists(os.path.join(project_dir, img_rel)):
                        img_path = os.path.join(project_dir, img_rel)
                    if img_path:
                        last_valid_img = img_path

                scenes.append({
                    "t0": sc_t0 - start_t,
                    "t1": sc_t1 - start_t,
                    "is_card": is_card,
                    "img_path": img_path or last_valid_img,
                    "space": space,
                    "cam_move": row.get("extra", ""),
                    "text": row.get("text", "")
                })

    if not scenes or not any(s["img_path"] for s in scenes):
        all_stills = sorted(glob.glob(os.path.join(clean_img_dir, "s*.png")) + glob.glob(os.path.join(clean_img_dir, "s*.jpg")))
        fallback_p = all_stills[0] if all_stills else None
        scenes = [{"t0": 0.0, "t1": duration, "is_card": False, "img_path": fallback_p, "space": "center", "cam_move": "", "text": ""}]

    # 3. Setup Caption Engine
    caption_engine = CaptionEngine(words_path, font_name=font, style=style,
                                   font_size=settings["caption_size"] or 58,
                                   W=1080, H=1920,
                                   caption_colour=settings["caption_colour"],
                                   active_colour=settings["caption_active_colour"])
    font_card = resolve_font(font, 84)

    # 4. Render 9:16 Frames
    frames_dir = os.path.join(temp_dir, "frames_9x16")
    os.makedirs(frames_dir, exist_ok=True)

    W, H = 1080, 1920
    total_frames = int(duration * fps)
    print(f"Rendering {total_frames} vertical frames with Smart Pan-and-Scan & {style.upper()} captions...")

    img_cache = {}
    reel_panel_cache = {}
    timed_words = []
    if mode == "reel":
        try:
            import word_timing
            # Exact timing first: generate WORDS.tsv automatically if the
            # voiceover is there and faster-whisper is installed.
            report = word_timing.ensure_word_timing(project_dir)
            if report["warning"]:
                print(f"[captions] {report['warning']}")
            timed_words = word_timing.load_words(words_path)
        except Exception as e:
            print(f"[captions] word timing unavailable: {e}")

    for f_idx in range(total_frames):
        t = f_idx / fps
        active_sc = next((sc for sc in scenes if sc["t0"] <= t < sc["t1"]), scenes[-1])

        # Load background still
        base_img = None
        if active_sc and active_sc["img_path"] and os.path.exists(active_sc["img_path"]):
            p = active_sc["img_path"]
            if p not in img_cache:
                img_cache[p] = Image.open(p).convert("RGB")
            base_img = img_cache[p]
        elif last_valid_img and os.path.exists(last_valid_img):
            if last_valid_img not in img_cache:
                img_cache[last_valid_img] = Image.open(last_valid_img).convert("RGB")
            base_img = img_cache[last_valid_img]
        else:
            base_img = Image.new("RGB", (1920, 1080), (35, 25, 45))

        if mode == "reel":
            # Reel layout v2: title top, blur-fit image middle, caption
            # bottom. Caption words come from WORDS.tsv exact timing when
            # present; otherwise the scene text by progress (fallback).
            panel_key = active_sc.get("img_path") if active_sc else None
            if panel_key not in reel_panel_cache:
                reel_panel_cache[panel_key] = reel_image_panel(base_img)
            chunk_words, active_idx = [], -1
            if timed_words:
                gt = start_t + t
                idx = next((k for k, wd in enumerate(timed_words)
                            if wd["start"] <= gt <= wd["end"]), None)
                if idx is None:
                    idx = max((k for k, wd in enumerate(timed_words)
                               if wd["start"] <= gt), default=0)
                    chunk_start = (idx // 6) * 6
                    chunk_words = [wd["word"] for wd in
                                   timed_words[chunk_start:chunk_start + 6]]
                else:
                    chunk_start = (idx // 6) * 6
                    chunk_words = [wd["word"] for wd in
                                   timed_words[chunk_start:chunk_start + 6]]
                    active_idx = idx - chunk_start
            elif active_sc and active_sc.get("text"):
                words = active_sc["text"].replace("|", " ").split()
                sc_dur = max(active_sc["t1"] - active_sc["t0"], 0.1)
                prog = min(max((t - active_sc["t0"]) / sc_dur, 0.0), 1.0)
                idx = min(len(words) - 1, int(prog * len(words))) if words else 0
                chunk_start = (idx // 6) * 6
                chunk_words = words[chunk_start:chunk_start + 6]
                active_idx = idx - chunk_start
            frame = render_reel_frame(
                base_img, title=hook_title or "",
                caption_words=chunk_words, active=active_idx, font=font,
                panel=reel_panel_cache[panel_key], settings=settings,
                badge_text=(settings["badge_text"]
                            if "badge_text" in settings["_explicit"]
                            else None))
        elif mode == "black":
            # -------------------------------------------------------------
            # EXACT ASPECT RATIO PRESERVED ON BLACK BACKGROUND (Zero cropping / cutting)
            # -------------------------------------------------------------
            bg = (_hex_rgb(settings["background_colour"])
                  if settings["background_colour"] else (0, 0, 0))
            frame = Image.new("RGB", (W, H), bg)

            # Whole scene, never cropped, with a slow zoom (93%<->100%
            # of fit size) so the frame is never static.
            sc_dur = max(active_sc["t1"] - active_sc["t0"], 0.1)
            sc_prog = min(max((t - active_sc["t0"]) / sc_dur, 0.0), 1.0)
            scene_index = scenes.index(active_sc) if active_sc in scenes else 0
            vid_w, vid_h, vid_x, vid_y = black_scene_box(
                base_img, sc_prog, scene_index, W, H, settings=settings)

            # Scale exact frame untouched (Zero horizontal or vertical crop)
            scaled_frame = base_img.resize((vid_w, vid_h), Image.Resampling.LANCZOS)

            # If card scene (e.g. 80,000,000 TREES), render clean typography inside the frame box
            if active_sc.get("is_card") and active_sc.get("text"):
                dim = Image.new("RGBA", (vid_w, vid_h), (5, 8, 15, 175))
                scaled_frame = Image.alpha_composite(scaled_frame.convert("RGBA"), dim).convert("RGB")
                draw_card = ImageDraw.Draw(scaled_frame)

                raw_text = active_sc["text"].replace("|", "\n").strip()
                lines = [l.strip() for l in raw_text.splitlines() if l.strip()]

                font_num = resolve_font(font, 82)
                font_sub = resolve_font(font, 50)

                if len(lines) == 1:
                    card_text = lines[0].upper()
                    bb = font_num.getbbox(card_text)
                    lw = bb[2] - bb[0]
                    draw_card.text(((vid_w - lw) // 2, (vid_h - 90) // 2), card_text, font=font_num, fill="#FFD02A")
                elif len(lines) >= 2:
                    t1 = lines[0].upper()
                    t2 = " ".join(lines[1:]).upper()
                    bb1 = font_num.getbbox(t1)
                    bb2 = font_sub.getbbox(t2)
                    w1 = bb1[2] - bb1[0]
                    w2 = bb2[2] - bb2[0]
                    y_mid = (vid_h - 140) // 2
                    draw_card.text(((vid_w - w1) // 2, y_mid), t1, font=font_num, fill="#FFD02A")
                    draw_card.text(((vid_w - w2) // 2, y_mid + 85), t2, font=font_sub, fill="#FFFFFF")

            # Paste image into black canvas
            frame.paste(scaled_frame, (vid_x, vid_y))

            # Header from reel settings (defaults = locked format).
            show_header = ((settings["title_on"] and hook_title)
                           or (settings["badge_on"]
                               and "badge_text" in settings["_explicit"]))
            if show_header and vid_y > 60:
                draw_black_header(frame, settings["badge_text"], hook_title,
                                  vid_y, font, settings=settings)

            # Captions on pure black bottom canvas (Zero overlap with art)
            cap_y = min(H - 180, vid_y + vid_h + max((H - (vid_y + vid_h)) // 3, 20))
            frame = caption_engine.render_caption_on_image(frame, start_t + t, y_pos=cap_y)

        else:
            # -------------------------------------------------------------
            # FULL-BLEED SMART PAN-AND-SCAN (Cropped 9:16)
            # -------------------------------------------------------------
            sc_dur = max(active_sc["t1"] - active_sc["t0"], 0.1)
            sc_prog = min(max((t - active_sc["t0"]) / sc_dur, 0.0), 1.0)
            ease_prog = 0.5 - 0.5 * math.cos(sc_prog * math.pi)

            cam_move = active_sc.get("cam_move", "")
            space = active_sc.get("space", "center")

            if cam_move == "driftR":
                pan_center = 0.36 + ease_prog * 0.28
            elif cam_move == "driftL":
                pan_center = 0.64 - ease_prog * 0.28
            elif space == "left":
                pan_center = 0.68 + (ease_prog - 0.5) * 0.05
            elif space == "right":
                pan_center = 0.32 + (ease_prog - 0.5) * 0.05
            else:
                pan_center = 0.50 + math.sin(sc_prog * math.pi) * 0.04

            if cam_move == "push":
                scene_zoom = 1.0 + ease_prog * 0.05
            elif cam_move == "pull":
                scene_zoom = 1.05 - ease_prog * 0.05
            else:
                scene_zoom = 1.0 + ease_prog * 0.02

            scale = max(W / base_img.width, H / base_img.height) * scene_zoom
            nw, nh = int(base_img.width * scale), int(base_img.height * scale)
            scaled_bg = base_img.resize((nw, nh), Image.Resampling.LANCZOS)

            x0 = int((nw - W) * pan_center)
            x0 = max(0, min(x0, nw - W))
            y0 = max(0, min((nh - H) // 2, nh - H))
            frame = scaled_bg.crop((x0, y0, x0 + W, y0 + H))

            if active_sc.get("is_card") and active_sc.get("text"):
                raw_text = active_sc["text"].replace("|", "\n").strip()
                lines = [l.strip() for l in raw_text.splitlines() if l.strip()]
                card_box_w = int(W * 0.90)
                card_box_h = 220
                card_box_x = (W - card_box_w) // 2
                card_box_y = 220

                card_overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                co_draw = ImageDraw.Draw(card_overlay)
                co_draw.rounded_rectangle([(card_box_x, card_box_y), (card_box_x + card_box_w, card_box_y + card_box_h)],
                                          radius=18, fill=(10, 14, 24, 215), outline=(56, 139, 253, 220), width=2)
                co_draw.rectangle([(card_box_x + 30, card_box_y + 14), (card_box_x + 90, card_box_y + 18)], fill=(56, 139, 253, 240))
                frame = Image.alpha_composite(frame.convert("RGBA"), card_overlay).convert("RGB")
                draw = ImageDraw.Draw(frame)

                font_tag = resolve_font("bahnschrift", 22)
                draw.text((card_box_x + 30, card_box_y + 26), "// HISTORICAL RECORD ARCHIVE", font=font_tag, fill="#58a6ff")
                font_big = resolve_font(font, 68)
                font_sub = resolve_font(font, 44)
                if len(lines) == 1:
                    draw.text((card_box_x + 30, card_box_y + 80), lines[0].upper(), font=font_big, fill="#FFD02A")
                elif len(lines) >= 2:
                    draw.text((card_box_x + 30, card_box_y + 64), lines[0].upper(), font=font_big, fill="#FFD02A")
                    draw.text((card_box_x + 30, card_box_y + 146), " ".join(lines[1:]).upper(), font=font_sub, fill="#FFFFFF")

            frame = caption_engine.render_caption_on_image(frame, start_t + t, y_pos=1480)

        # Save Frame
        out_f_name = os.path.join(frames_dir, f"frame_{f_idx:05d}.jpg")
        frame.save(out_f_name, quality=92)

    # 5. FFmpeg Stitching to 9:16 MP4 (Saved to clean exports/ folder)
    exports_dir = os.path.join(project_dir, "exports")
    os.makedirs(exports_dir, exist_ok=True)
    out_mp4 = os.path.join(exports_dir, f"{short_name}.mp4")
    print(f"Stitching vertical MP4 with FFmpeg -> {out_mp4}...")

    ffmpeg_cmd = [
        "ffmpeg", "-y",
        "-framerate", str(fps),
        "-i", os.path.join(frames_dir, "frame_%05d.jpg"),
        "-i", short_audio_path,
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        out_mp4
    ]

    subprocess.run(ffmpeg_cmd, check=True)
    print(f"\n[SUCCESS] Smart Pan-and-Scan 9:16 Short rendered: {out_mp4}")
    print(f"          Font: {font} | Style: {style} | Duration: {duration}s\n")

    # Cleanup temp frames
    try:
        import shutil
        shutil.rmtree(temp_dir)
    except Exception:
        pass

    return out_mp4


def main():
    if len(sys.argv) < 2:
        print("Usage: python scripts/shorts_builder.py <slug> [--start 0.0] [--duration 15.0] [--name short_hook] [--font anton] [--style minimal] [--mode black|reel] [--title \"...\"]")
        print(REEL_FLAG_HELP)
        sys.exit(1)

    slug = sys.argv[1].lower()
    start_t = 0.0
    duration = 15.0
    clean_slug_name = slug.replace("\\", "_").replace("/", "_")
    name = f"{clean_slug_name}_short_9x16"
    font = "anton"
    style = "minimal"
    mode = "black"
    hook_title = None
    badge_text = None

    if "--start" in sys.argv:
        start_t = float(sys.argv[sys.argv.index("--start") + 1])
    if "--duration" in sys.argv:
        duration = float(sys.argv[sys.argv.index("--duration") + 1])
    if "--name" in sys.argv:
        name = sys.argv[sys.argv.index("--name") + 1]
    if "--font" in sys.argv:
        font = sys.argv[sys.argv.index("--font") + 1]
    if "--style" in sys.argv:
        style = sys.argv[sys.argv.index("--style") + 1]
    if "--mode" in sys.argv:
        mode = sys.argv[sys.argv.index("--mode") + 1]
    if "--title" in sys.argv:
        hook_title = sys.argv[sys.argv.index("--title") + 1]
    elif "--hook" in sys.argv:
        hook_title = sys.argv[sys.argv.index("--hook") + 1]
    if "--badge" in sys.argv:
        badge_text = sys.argv[sys.argv.index("--badge") + 1]

    out = build_short_video(slug, start_t=start_t, duration=duration, short_name=name, font=font, style=style, mode=mode, hook_title=hook_title, badge_text=badge_text, reel_settings=parse_reel_flags(sys.argv))
    try:
        subprocess.run(["cmd", "/c", "start", "", out])
    except Exception:
        pass


if __name__ == "__main__":
    main()
