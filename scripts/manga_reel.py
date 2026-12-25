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
import json
import os
import re
import subprocess
import textwrap
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

W, H, FPS, SR = 1080, 1920, 30, 44100
MARGIN = 36
GUTTER = 22
PAGE_W = W - 2 * MARGIN                 # 1008, wide panel width
COL_W = (PAGE_W - GUTTER) // 2          # 493, tall panel width
CREAM = (243, 239, 230)
BLACK = (8, 8, 8)
WHITE = (250, 248, 242)
RED = (200, 20, 30)
MAX_PANEL_W, MAX_PANEL_H, CENTER_Y = 910, 1240, 880

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
ANTON = os.path.join(SCRIPTS_DIR, "fonts", "Anton-Regular.ttf")
_BOLD_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    ANTON,
]
BOLD = next((p for p in _BOLD_CANDIDATES if os.path.exists(p)), ANTON)

# No preset format: these are only neutral starting values so the code
# can run before you set anything. Every value can be changed per render
# with CLI flags or per project in style.json under "manga".
# Every part of the format is a setting, and no creator's format is
# preset. Set yours per render (CLI flags) or per project
# (style.json "manga"). Flags win.
DEFAULT_MANGA_SETTINGS = {
    "title": None,               # None = project folder name, uppercased
    "part": None,                # part label, e.g. 4 or "PART 4"; None = hide
    "header_on": True,           # black title band on the first page
    "page_colour": "#F3EFE6",    # cream paper
    "margin": 36,
    "gutter": 22,
    "panel_border": 6,           # panel outline width, px
    "panel_border_colour": "#080808",
    "panel_captions_on": True,   # small white box inside each panel
    "to_be_continued": True,
    "to_be_continued_text": "TO BE CONTINUED",
    "caption_on": True,
    "caption_size": 64,
    "caption_colour": "#FFFFFF",
    "caption_active_colour": "#FFD02A",
    "accent_colour": "#C8141E",  # accent lines under title/caption/header
    "title_every_frame": True,   # False = title only while first page shows
    "scene_focus": {},           # {scene_no: [cx, cy]} or [cx, cy, zoom]
    "scene_captions": {},        # {scene_no: "your panel caption text"}
    "scene_hold": {},            # {scene_no: extra seconds the panel holds}
    "hook_teaser_scene": None,   # scene_no flashed first; None = no teaser
    "hook_teaser_seconds": 1.2,  # teaser length, only if a scene is set
    "pop_speed": 1.0,            # panel pop/zoom speed multiplier
    "crf": 15,
    "preset": "slow",
    "maxrate": "20M",
    "audio_bitrate": "256k",
    "voice_tempo": 1.08,
    "pause": 0.18,               # base gap between lines, seconds
    "bgm_gain_db": -24.5,        # BGM level before ducking
    "bgm_duck_db": 8.5,          # how far BGM drops under the voice
    "rain_gain_db": -40.0,       # rain is a whisper, never loud
    "whoosh_on": True,
    "whoosh_gain_db": -31.0,
    "shimmer_gain_db": -33.0,
}
_BOOL_KEYS = ("header_on", "panel_captions_on", "to_be_continued",
              "caption_on", "whoosh_on", "title_every_frame")
_INT_KEYS = ("margin", "gutter", "panel_border", "caption_size", "crf")
_FLOAT_KEYS = ("pop_speed", "voice_tempo", "pause", "bgm_gain_db",
               "bgm_duck_db", "rain_gain_db", "whoosh_gain_db",
               "shimmer_gain_db", "hook_teaser_seconds")
_COLOUR_KEYS = ("page_colour", "panel_border_colour", "caption_colour",
                "caption_active_colour", "accent_colour")
_DICT_KEYS = ("scene_focus", "scene_captions", "scene_hold")


def _scene_no(key, raw):
    try:
        scene = int(raw)
    except (TypeError, ValueError):
        raise ValueError(f"manga setting {key}: scene number must be a "
                         f"whole number, got {raw!r}")
    if scene < 1:
        raise ValueError(f"manga setting {key}: scene numbers start at 1, "
                         f"got {scene}")
    return str(scene)


def _coerce_dict(key, value):
    if not isinstance(value, dict):
        raise ValueError(f"manga setting {key} must be an object keyed by "
                         f"scene number, got {value!r}")
    out = {}
    for raw_scene, item in value.items():
        scene = _scene_no(key, raw_scene)
        if key == "scene_focus":
            parts = [float(p) for p in item]
            if len(parts) not in (2, 3):
                raise ValueError(f"manga setting scene_focus[{scene}] must "
                                 f"be [cx, cy] or [cx, cy, zoom], got {item!r}")
            if not all(0.0 <= p <= 1.0 for p in parts[:2]):
                raise ValueError(f"manga setting scene_focus[{scene}]: cx and "
                                 f"cy must be between 0 and 1, got {item!r}")
            if len(parts) == 3 and not 0.2 <= parts[2] <= 3.0:
                raise ValueError(f"manga setting scene_focus[{scene}]: zoom "
                                 f"must be between 0.2 and 3, got {parts[2]}")
            out[scene] = parts
        elif key == "scene_hold":
            seconds = float(item)
            if seconds < 0:
                raise ValueError(f"manga setting scene_hold[{scene}] must be "
                                 f"0 or more seconds, got {seconds}")
            out[scene] = seconds
        else:                                   # scene_captions
            out[scene] = str(item)
    return out


def _coerce(key, value):
    if value is None:
        return None
    if key in _BOOL_KEYS:
        if isinstance(value, str):
            return value.strip().lower() not in ("0", "false", "no", "off")
        return bool(value)
    if key in _INT_KEYS:
        value = int(value)
        if value < 0 or (key != "gutter" and value == 0):
            raise ValueError(f"manga setting {key} must be positive, got {value}")
        return value
    if key in _DICT_KEYS:
        return _coerce_dict(key, value)
    if key == "hook_teaser_scene":
        return int(_scene_no(key, value))
    if key in _FLOAT_KEYS:
        value = float(value)
        if key == "pop_speed" and value <= 0:
            raise ValueError("manga setting pop_speed must be positive")
        if key == "bgm_duck_db" and value < 0:
            raise ValueError("manga setting bgm_duck_db must be 0 or more")
        if key == "hook_teaser_seconds" and value <= 0:
            raise ValueError("manga setting hook_teaser_seconds must be positive")
        return value
    if key in _COLOUR_KEYS:
        value = str(value).strip()
        if not re.fullmatch(r"#[0-9a-fA-F]{3}([0-9a-fA-F]{3})?", value):
            raise ValueError(f"manga setting {key} must be a hex colour, got {value!r}")
        return value
    return value


def resolve_manga_settings(overrides=None, project_dir=None):
    """Defaults <- project style.json "manga" <- explicit overrides."""
    settings = dict(DEFAULT_MANGA_SETTINGS)
    if project_dir:
        path = os.path.join(project_dir, "style.json")
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    saved = json.load(f).get("manga") or {}
            except (ValueError, AttributeError):
                saved = {}
            for key, value in saved.items():
                if key in settings:
                    settings[key] = _coerce(key, value)
    for key, value in (overrides or {}).items():
        if key not in settings:
            raise ValueError(f"unknown manga setting: {key} "
                             f"(known: {', '.join(sorted(settings))})")
        if value is not None:
            settings[key] = _coerce(key, value)
    return settings


MANGA_FLAG_HELP = """Manga reel settings (no preset format - set your own;
per render with flags, or per project in style.json under "manga"):
  --title "THREAD"        series title      --part 4    part label
  --no-header             hide first-page title band
  --page-colour "#F3EFE6" paper colour      --margin 36   --gutter 22
  --panel-border 6        outline px        --panel-border-colour "#080808"
  --no-panel-captions     hide in-panel caption boxes
  --no-tbc                hide end band     --tbc-text "TO BE CONTINUED"
  --no-caption            --caption-size 64
  --caption-colour "#FFFFFF"  --caption-active-colour "#FFD02A"
  --accent-colour "#D4AF37"   accent line colour (title/caption/header)
  --title-first-page-only     title only while the first page shows
  --focus "11:0.5,0.4,0.8;15:0.5,0.35"  per-scene crop focus cx,cy[,zoom]
  --hold "11:1.5,15:2"       extra seconds a reaction panel holds
  --hook-teaser-scene 11      flash that scene first (hook), off if unset
  --hook-teaser-seconds 1.2   teaser length
  --pop-speed 1.0         panel pop/zoom speed
  --bgm track.mp3         your licensed BGM (ducked under voice)
  --bgm-volume -24.5      BGM level dB      --bgm-duck 8.5   duck depth dB
  --rain rain.ogg         light rain bed    --rain-volume -40
  --whoosh-volume -31     --no-whoosh       --shimmer-at 3,7
  --shimmer-volume -33    --pause 0.18      gap between lines (seconds)
  --crf 15  --maxrate 20M  --audio-bitrate 256k  --out reel.mp4"""
def parse_manga_flags(argv):
    """CLI flags -> (settings overrides, extras dict)."""
    def opt(name, *aliases):
        for flag in (name,) + aliases:
            if flag in argv and argv.index(flag) + 1 < len(argv):
                return argv[argv.index(flag) + 1]
        return None
    overrides = {
        "title": opt("--title"), "part": opt("--part"),
        "page_colour": opt("--page-colour", "--page-color"),
        "margin": opt("--margin"), "gutter": opt("--gutter"),
        "panel_border": opt("--panel-border"),
        "panel_border_colour": opt("--panel-border-colour", "--panel-border-color"),
        "to_be_continued_text": opt("--tbc-text"),
        "caption_size": opt("--caption-size"),
        "caption_colour": opt("--caption-colour", "--caption-color"),
        "caption_active_colour": opt("--caption-active-colour",
                                     "--caption-active-color"),
        "accent_colour": opt("--accent-colour", "--accent-color"),
        "hook_teaser_scene": opt("--hook-teaser-scene", "--hook-flash-scene"),
        "hook_teaser_seconds": opt("--hook-teaser-seconds",
                                   "--hook-flash-seconds"),
        "pop_speed": opt("--pop-speed"),
        "bgm_gain_db": opt("--bgm-volume"), "bgm_duck_db": opt("--bgm-duck"),
        "rain_gain_db": opt("--rain-volume"),
        "whoosh_gain_db": opt("--whoosh-volume"),
        "shimmer_gain_db": opt("--shimmer-volume"),
        "pause": opt("--pause"), "crf": opt("--crf"),
        "maxrate": opt("--maxrate"), "audio_bitrate": opt("--audio-bitrate"),
    }
    for flag, key in (("--no-header", "header_on"),
                      ("--no-caption", "caption_on"),
                      ("--no-panel-captions", "panel_captions_on"),
                      ("--no-tbc", "to_be_continued"),
                      ("--no-whoosh", "whoosh_on")):
        if flag in argv:
            overrides[key] = False
    if "--title-first-page-only" in argv:
        overrides["title_every_frame"] = False
    if "--title-every-frame" in argv:
        overrides["title_every_frame"] = True
    focus = opt("--focus")
    if focus:
        overrides["scene_focus"] = {
            part.split(":", 1)[0].strip():
                [float(p) for p in part.split(":", 1)[1].split(",")]
            for part in focus.split(";") if part.strip()}
    hold = opt("--hold")
    if hold:
        overrides["scene_hold"] = {
            part.split(":", 1)[0].strip(): float(part.split(":", 1)[1])
            for part in hold.split(",") if part.strip()}
    shimmer = opt("--shimmer-at")
    extras = {
        "bgm": opt("--bgm"), "rain": opt("--rain"), "out": opt("--out"),
        "shimmer_at": [int(x) for x in shimmer.split(",") if x.strip()] if shimmer else [],
    }
    return overrides, extras


# ---------------------------------------------------------------- lines ---

def parse_lines(text):
    """lines.txt -> [(character, line), ...]. Blank lines and # comments
    are skipped; a line without '|' is treated as narration."""
    out = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "|" in line:
            who, spoken = line.split("|", 1)
            out.append((who.strip() or "narrator", spoken.strip()))
        else:
            out.append(("narrator", line))
    return out


_DANGLING = {"you", "the", "a", "an", "and", "but", "or", "to", "of",
             "is", "it", "i", "he", "she", "we", "they", "my", "your"}


def panel_caption(spoken, max_chars=30):
    """Short in-panel caption: whole sentences only, never a cut fragment.

    "You are not weak, boy. You are early." captions as
    "YOU ARE NOT WEAK, BOY." -- the first complete sentence -- never
    "...BOY. YOU." with the next sentence sliced off mid-thought. A first
    sentence longer than the box is cut at a clause/word boundary, drops
    dangling short words, and ends with an ellipsis so the cut is honest.
    """
    text = spoken.replace("...", " ").replace("—", " ").strip(' "')
    text = re.sub(r"\s+", " ", text).strip()
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    picked = ""
    for sentence in sentences:
        candidate = f"{picked} {sentence}".strip()
        if len(candidate) <= max_chars:
            picked = candidate
        else:
            break
    if picked:
        return picked.upper()
    first = sentences[0] if sentences else text
    cut = first[:max_chars].rsplit(" ", 1)[0].rstrip(",;:")
    words = cut.split()
    while len(words) > 2 and words[-1].lower().strip(",;:") in _DANGLING:
        words.pop()
    return " ".join(words).upper().rstrip(",;:") + "…"


def word_timings(spoken, start, end):
    """Split a line's slot across its words, weighted by word length.
    Returns [(word, word_start, word_end), ...] with punctuation trimmed
    for display."""
    words = spoken.replace("...", " ").split()
    if not words:
        return []
    weights = [len(w) + 2 for w in words]
    total = sum(weights)
    out, cur = [], start
    for word, weight in zip(words, weights):
        dur = (end - start) * weight / total
        out.append((word.strip(",.!"), cur, cur + dur))
        cur += dur
    return out


def line_pause(spoken, base=0.18):
    """Emotional lines breathe longer: ellipses and questions hold."""
    if "..." in spoken:
        return max(base, 0.7)
    if spoken.rstrip().endswith(("?", "!")):
        return max(base, 0.45)
    return base


# --------------------------------------------------------------- layout ---

def _group_sizes(n):
    """Scenes per page: first page 2 (under the header), then 3s with the
    remainder folded in so no page is left with a single orphan panel
    unless the whole story is one scene."""
    if n <= 2:
        return [n]
    sizes, rest = [2], n - 2
    while rest >= 3:
        sizes.append(3)
        rest -= 3
    if rest == 2:
        sizes.append(2)
    elif rest == 1:
        sizes[-1] += 1          # 2->3 on page one, 3->4 later
    return sizes


# Row patterns per group size, cycled so consecutive pages do not repeat.
# "wide" = one full-width panel, "tall" = a pair of half-width panels.
_PATTERNS = {
    1: [["wide"]],
    2: [["wide", "wide"], ["tall"]],
    3: [["wide", "tall"], ["tall", "wide"]],
    4: [["wide", "tall", "wide"]],
}
_ROW_WEIGHT = {"wide": 0.85, "tall": 1.65}


def plan_pages(n_scenes, to_be_continued=True, margin=MARGIN,
               gutter=GUTTER, header_on=True):
    """Auto layout -> list of pages; each page is a list of
    (scene_index_0based, (x, y, w, h)). No square panels, ever: wide
    panels are 1008 wide and at most ~880 tall, tall panels are 493 wide
    and at least ~700 tall, all inside the 36px margin."""
    if n_scenes < 1:
        raise ValueError("manga reel needs at least one scene")
    page_w = W - 2 * margin
    col_w = (page_w - gutter) // 2
    sizes = _group_sizes(n_scenes)
    pages, scene = [], 0
    for page_no, size in enumerate(sizes):
        patterns = _PATTERNS[size]
        # First page always opens with wide panels under the header.
        rows = patterns[0] if page_no == 0 else patterns[page_no % len(patterns)]
        top = 248 if (page_no == 0 and header_on) else margin
        bottom = H - margin
        if to_be_continued and page_no == len(sizes) - 1 and len(sizes) > 1:
            bottom -= 446 + gutter      # TO BE CONTINUED band
        avail = bottom - top - gutter * (len(rows) - 1)
        weights = [_ROW_WEIGHT[r] for r in rows]
        if size == 2 and rows == ["wide", "wide"]:
            weights = [1.03, 1.0]       # first panel a touch taller
        heights = [int(avail * w / sum(weights)) for w in weights]
        heights[-1] += avail - sum(heights)
        if rows == ["wide", "wide"] and 0.9 < page_w / heights[0] < 1.1:
            # Two stacked wide panels on a tall page would come out
            # square-ish; make the first clearly tall, second clearly wide.
            heights[0] = int(page_w / 0.9) + 1
            heights[1] = avail - heights[0]
        page, y = [], top
        for row, height in zip(rows, heights):
            if row == "wide":
                page.append((scene, (margin, y, page_w, height)))
                scene += 1
            else:
                page.append((scene, (margin, y, col_w, height)))
                page.append((scene + 1, (margin + col_w + gutter, y, col_w, height)))
                scene += 2
            y += height + gutter
        pages.append(page)
    for page in pages:
        for _, (x, y, w, h) in page:
            assert w != h and not 0.9 < w / h < 1.1, f"square-ish panel {(x, y, w, h)}"
            assert x >= margin and y >= margin
            assert x + w <= W - margin and y + h <= H - margin
    return pages


# ------------------------------------------------------------- page art ---

def _font(path, size):
    return ImageFont.truetype(path, size)


def _fill(img, w, h, cx=0.5, cy=0.45, zoom=1.0):
    """Crop fill around a focus point (cx, cy as 0..1 of the scene).

    zoom=1 covers the panel. zoom>1 crops tighter around the focus.
    zoom<1 pulls back so a head that filled the frame fits again: the
    scene shrinks over a blurred, darkened copy of itself, so the panel
    stays full with no hard letterbox bars.
    """
    scale = max(w / img.width, h / img.height)
    nw, nh = int(img.width * scale + 0.5), int(img.height * scale + 0.5)
    resized = img.resize((nw, nh), Image.LANCZOS)
    x = int(min(max(cx * nw - w / 2, 0), nw - w))
    y = int(min(max(cy * nh - h / 2, 0), nh - h))
    filled = resized.crop((x, y, x + w, y + h))
    if zoom == 1.0:
        return filled
    if zoom > 1.0:
        cw, ch = max(1, int(w / zoom)), max(1, int(h / zoom))
        fx = int(min(max(cx * nw - cw / 2, 0), nw - cw))
        fy = int(min(max(cy * nh - ch / 2, 0), nh - ch))
        return resized.crop((fx, fy, fx + cw, fy + ch)).resize((w, h),
                                                                 Image.LANCZOS)
    # Pull back gradually: zoom=1 is the fill crop, zoom=0 would fit the
    # whole scene inside the panel. In between, the scene shrinks toward
    # fit size over a blurred backdrop, cropped around the focus point
    # wherever it still overflows -- no distortion, no tiny strip.
    backdrop = ImageEnhance.Brightness(filled).enhance(0.55).filter(
        ImageFilter.GaussianBlur(18))
    fit_scale = min(w / img.width, h / img.height)
    pull_scale = fit_scale + (scale - fit_scale) * zoom
    sw, sh = max(1, int(img.width * pull_scale)), max(1, int(img.height * pull_scale))
    scaled = img.resize((sw, sh), Image.LANCZOS)
    if sw >= w and sh >= h:
        fx = int(min(max(cx * sw - w / 2, 0), sw - w))
        fy = int(min(max(cy * sh - h / 2, 0), sh - h))
        return scaled.crop((fx, fy, fx + w, fy + h))
    px = int(min(max(cx * w - sw / 2, 0), max(0, w - sw)))
    py = int(min(max(cy * h - sh / 2, 0), max(0, h - sh)))
    if sw > w or sh > h:               # overflow on one side: crop that side
        fx = int(min(max(cx * sw - w / 2, 0), max(0, sw - w)))
        fy = int(min(max(cy * sh - h / 2, 0), max(0, sh - h)))
        scaled = scaled.crop((fx, fy, fx + min(sw, w), fy + min(sh, h)))
        px, py = (w - scaled.width) // 2, (h - scaled.height) // 2
    backdrop.paste(scaled, (px, py))
    return backdrop


def _draw_panel_caption(page, box, text):
    x, y, w, h = box
    size = 37 if w > COL_W else 33
    wrap = 24 if w > COL_W else 15
    font = _font(BOLD, size)
    draw = ImageDraw.Draw(page)
    lines = textwrap.wrap(text, width=wrap)[:3]
    tw = max(draw.textlength(l, font=font) for l in lines)
    lh = int(size * 1.24)
    bh = len(lines) * lh + 24
    bx, by = x + 22, y + 22
    draw.rectangle([bx, by, bx + tw + 44, by + bh], fill=WHITE, outline=BLACK, width=4)
    for i, line in enumerate(lines):
        draw.text((bx + 22, by + 12 + i * lh), line, font=font, fill=BLACK)


def compose_pages(scene_images, lines, plan, title, part_label,
                  panel_captions=True, to_be_continued=True, settings=None):
    settings = resolve_manga_settings(settings)
    margin, gutter = settings["margin"], settings["gutter"]
    page_w = W - 2 * margin
    """Render the cream manga pages exactly on the planned panel boxes,
    so the pop animation crops the same boxes the reader sees."""
    pages = []
    for page_no, page_plan in enumerate(plan):
        page = Image.new("RGB", (W, H), _hex(settings["page_colour"]))
        draw = ImageDraw.Draw(page)
        if page_no == 0 and settings["header_on"]:
            draw.rectangle([margin, 36, margin + page_w, 226], fill=BLACK)
            draw.text((margin + 38, 78), title, font=_font(BOLD, 92), fill=WHITE)
            draw.rectangle([margin + 42, 188, margin + 430, 196],
                           fill=_hex(settings["accent_colour"]))
            if part_label:
                font = _font(BOLD, 56)
                draw.text((margin + page_w - 38 - draw.textlength(part_label, font=font), 98),
                          part_label, font=font, fill=WHITE)
        for scene_idx, box in page_plan:
            x, y, w, h = box
            focus = settings["scene_focus"].get(str(scene_idx + 1))
            if focus:
                cx, cy = focus[0], focus[1]
                zoom = focus[2] if len(focus) > 2 else 1.0
                page.paste(_fill(scene_images[scene_idx], w, h, cx, cy, zoom),
                           (x, y))
            else:
                page.paste(_fill(scene_images[scene_idx], w, h), (x, y))
            if settings["panel_border"] > 0:
                ImageDraw.Draw(page).rectangle(
                    [x, y, x + w - 1, y + h - 1],
                    outline=_hex(settings["panel_border_colour"]),
                    width=settings["panel_border"])
            if panel_captions:
                own = settings["scene_captions"].get(str(scene_idx + 1))
                _draw_panel_caption(
                    page, box,
                    own.upper() if own else panel_caption(lines[scene_idx][1]))
        if to_be_continued and page_no == len(plan) - 1 and len(plan) > 1:
            draw = ImageDraw.Draw(page)
            band_y = H - margin - 446
            draw.rectangle([margin, band_y, margin + page_w, H - margin], fill=BLACK)
            text, font = settings["to_be_continued_text"], _font(BOLD, 64)
            draw.text(((W - draw.textlength(text, font=font)) / 2, band_y + 132),
                      text, font=font, fill=WHITE)
            draw.rectangle([(W - 420) / 2, band_y + 226, (W + 420) / 2, band_y + 234],
                           fill=_hex(settings["accent_colour"]))
        pages.append(page)
    return pages


# ---------------------------------------------------------------- audio ---

def _decode(path, af=None, ss=None, t=None, channels=2):
    cmd = ["ffmpeg", "-v", "error"]
    if ss is not None:
        cmd += ["-ss", str(ss)]
    if t is not None:
        cmd += ["-t", str(t)]
    cmd += ["-i", path]
    if af:
        cmd += ["-af", af]
    cmd += ["-ar", str(SR), "-ac", str(channels), "-f", "s16le", "-"]
    raw = subprocess.check_output(cmd)
    audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return audio.reshape(-1, channels) if channels == 2 else audio


def _rms_db(a):
    return 20 * np.log10(np.sqrt(np.mean(a.astype(np.float64) ** 2)) + 1e-12)


def _scale_to(a, db):
    return a * (10 ** ((db - _rms_db(a)) / 20))


def _lowpass(a, k):
    if k <= 1:
        return a
    kernel = np.ones(k, dtype=np.float32) / k
    return np.stack([np.convolve(a[:, c], kernel, mode="same") for c in range(2)], axis=1)


def _add(dst, sig, start_s, gain=1.0):
    s = int(start_s * SR)
    if s >= len(dst) or s + len(sig) <= 0:
        return
    lo, hi = max(0, -s), min(len(sig), len(dst) - s)
    dst[s + lo:s + hi] += sig[lo:hi] * gain


def _envelope(n, attack=0.01, release=0.05):
    env = np.ones(n, dtype=np.float32)
    a, r = min(n, int(attack * SR)), min(n, int(release * SR))
    if a > 0:
        env[:a] = np.linspace(0, 1, a)
    if r > 0:
        env[-r:] *= np.linspace(1, 0, r)
    return env[:, None]


def _voice_segment(path, tempo, premium):
    af = ("silenceremove=start_periods=1:start_threshold=-42dB:start_silence=0.03,"
          "areverse,silenceremove=start_periods=1:start_threshold=-42dB:start_silence=0.05,"
          f"areverse,atempo={tempo}")
    if premium:
        af += (",highpass=f=72"
               ",equalizer=f=260:width_type=o:width=1:g=-2"
               ",equalizer=f=3400:width_type=o:width=1:g=2.5"
               ",acompressor=threshold=-18dB:ratio=3:attack=5:release=130:makeup=2")
    return _decode(path, af=af)


def build_mix(voice_files, lines, settings, bgm=None, rain=None, shimmer_at=()):
    """Voice slots first (timing comes from the voice), then the quiet
    premium bed: ducked BGM, whisper rain, soft whoosh/shimmer.
    Returns (stereo float mix, slots, duration)."""
    premium = bool(bgm or rain)
    segments, slots, t = [], [], 0.25
    for path, (_, spoken) in zip(voice_files, lines):
        seg = _voice_segment(path, settings["voice_tempo"], premium)
        if premium:
            seg = _scale_to(seg, -19.0)
        seg = seg * _envelope(len(seg), 0.008, 0.04)
        segments.append(seg)
        slots.append((t, t + len(seg) / SR))
        hold = settings.get("scene_hold", {}).get(str(len(slots)), 0.0)
        t += len(seg) / SR + line_pause(spoken, settings["pause"]) + hold
    duration = t + 1.15                     # TO BE CONTINUED hold
    n = int(duration * SR)
    mix = np.zeros((n, 2), dtype=np.float32)
    voice_bus = np.zeros((n, 2), dtype=np.float32)
    for seg, (start, _) in zip(segments, slots):
        _add(voice_bus, seg, start)
        if premium:                          # gentle room echo
            wet = _lowpass(seg, 18)
            _add(voice_bus, wet, start + 0.09, 0.10)
            _add(voice_bus, wet, start + 0.19, 0.055)

    # Voice-presence envelope for ducking: fast attack, slow release.
    pres = np.zeros(n, dtype=np.float32)
    env = np.abs(voice_bus).max(axis=1)
    cur, step = 0.0, 256
    for s in range(0, n, step):
        chunk = env[s:s + step]
        target = 1.0 if len(chunk) and chunk.max() > 0.02 else 0.0
        cur += (target - cur) * (0.55 if target > cur else 0.05)
        pres[s:s + step] = cur

    if bgm:
        bed = _decode(bgm, t=duration)[:n]
        if len(bed) < n:                     # loop short tracks
            bed = np.tile(bed, (int(np.ceil(n / max(1, len(bed)))), 1))[:n]
        bed = _scale_to(bed, settings["bgm_gain_db"])
        tail = np.clip((np.arange(n) / SR - (duration - 1.6)) / 1.1, 0, 1)
        duck = 1 - 10 ** (-settings["bgm_duck_db"] / 20)
        gain = (1 - duck * pres)             # default ~-8.5dB under voice
        gain = gain * (1 - tail) + 1.4 * tail
        mix += bed * gain[:, None] * _envelope(n, 0.9, 3.0)

    if rain:
        raw = _decode(rain)
        loop_len, xf = len(raw), int(1.2 * SR)
        bed, pos = np.zeros((n, 2), dtype=np.float32), 0
        while pos < n:
            end = min(n, pos + loop_len)
            chunk = raw[:end - pos].copy()
            if pos > 0:
                k = min(xf, len(chunk))
                w = np.linspace(0, 1, k)[:, None]
                bed[pos:pos + k] = bed[pos:pos + k] * (1 - w) + chunk[:k] * w
                if len(chunk) > k:
                    bed[pos + k:end] += chunk[k:]
            else:
                bed[pos:end] += chunk
            pos += loop_len - xf
        bed = _scale_to(_lowpass(bed, 10), settings["rain_gain_db"])
        bed[:, 1] = np.roll(bed[:, 1], int(0.012 * SR))
        mix += bed * _envelope(n, 1.5, 2.5)

    rng = np.random.default_rng(7)
    if settings["whoosh_on"]:
        for start, _ in slots:               # soft page whoosh on each pop
            dur = 0.30
            noise = rng.standard_normal((int(dur * SR), 2)).astype(np.float32)
            sig = _lowpass(noise, 24) * 0.7 + _lowpass(noise, 6) * 0.3
            tt = np.arange(len(sig)) / SR
            sig *= (np.sin(np.pi * np.clip(tt / dur, 0, 1)) ** 1.5)[:, None]
            _add(mix, _scale_to(sig, settings["whoosh_gain_db"]),
                 max(0.0, start - 0.14))
    for scene_no in shimmer_at:              # optional thread-style shimmer
        if 1 <= scene_no <= len(slots):
            dur = 1.6
            tt = np.arange(int(dur * SR)) / SR
            sig = np.zeros((len(tt), 2), dtype=np.float32)
            for freq, gain in [(1567.98, 1.0), (2093.0, 0.55), (2637.0, 0.30)]:
                sig[:, 0] += gain * np.sin(2 * np.pi * freq * tt) * np.exp(-tt * 2.6)
                sig[:, 1] += gain * np.sin(2 * np.pi * freq * 1.003 * tt) * np.exp(-tt * 2.6)
            _add(mix, _scale_to(sig, settings["shimmer_gain_db"]),
                 slots[scene_no - 1][0] - 0.05)

    mix += voice_bus
    mix = np.tanh(mix * 1.05) / np.tanh(1.05)   # soft master, no clipping
    peak = float(np.abs(mix).max()) or 1.0
    if peak > 0.89:
        mix *= 0.89 / peak
    return mix, slots, duration


# --------------------------------------------------------------- render ---

def _ease(x):
    return 1 - (1 - x) ** 3


def _hex(colour):
    colour = colour.lstrip("#")
    if len(colour) == 3:
        colour = "".join(c * 2 for c in colour)
    return tuple(int(colour[i:i + 2], 16) for i in (0, 2, 4))


_GRADIENT = None


def _make_bg(page_img):
    global _GRADIENT
    if _GRADIENT is None:
        grad = Image.new("L", (1, H), 0)
        for y in range(H):
            if y < 155:
                a = 255
            elif y < 280:
                a = int(255 * (1 - (y - 155) / 125))
            elif y > 1560:
                a = int(255 * min(1, (y - 1560) / 120))
            else:
                a = 0
            grad.putpixel((0, y), a)
        _GRADIENT = grad.resize((W, H))
    bg = ImageEnhance.Brightness(page_img).enhance(0.24).filter(ImageFilter.GaussianBlur(5))
    return Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), bg, _GRADIENT)


def _panel_sprite(page_img, box):
    x, y, w, h = box
    crop = page_img.crop((x, y, x + w, y + h))
    scale = min(MAX_PANEL_W / crop.width, MAX_PANEL_H / crop.height)
    crop = crop.resize((int(crop.width * scale), int(crop.height * scale)), Image.LANCZOS)
    bordered = Image.new("RGB", (crop.width + 16, crop.height + 16), (245, 240, 230))
    bordered.paste(crop, (8, 8))
    return bordered


def _panel_scale(age, line_span):
    if age < 0.22:
        return 0.86 + 0.17 * _ease(max(0, age) / 0.22)
    if age < 0.42:
        return 1.03 - 0.03 * _ease((age - 0.22) / 0.20)
    return 1.0 + 0.025 * min(1.0, (age - 0.42) / max(0.4, line_span))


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


def _title_visible(settings, page_no):
    """Title over the reel: every frame, or only while page one shows."""
    return bool(settings["title_every_frame"]) or page_no == 0


def _teaser_seconds(settings, n_scenes):
    """Hook teaser length; 0 unless the creator picked a teaser scene."""
    scene = settings.get("hook_teaser_scene")
    if not scene or not 1 <= scene <= n_scenes:
        return 0.0
    return float(settings["hook_teaser_seconds"])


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
