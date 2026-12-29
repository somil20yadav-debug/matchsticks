"""Manga reel settings: canvas constants, defaults, validation, flags.

One job: turn creator choices (CLI flags or style.json "manga") into a
checked settings dict. Layout is manga_layout, page art manga_pages,
audio manga_audio, frame helpers manga_render; manga_reel is the front
door that re-exports every name so old imports keep working.
"""
import json
import os
import re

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
            try:
                parts = [float(p) for p in item]
            except (TypeError, ValueError):
                raise ValueError(f"manga setting scene_focus[{scene}] must "
                                 f"be [cx, cy] or [cx, cy, zoom] numbers, "
                                 f"got {item!r}")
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
            try:
                seconds = float(item)
            except (TypeError, ValueError):
                raise ValueError(f"manga setting scene_hold[{scene}] must "
                                 f"be a number of seconds, got {item!r}")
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
        try:
            value = int(value)
        except (TypeError, ValueError):
            raise ValueError(f"manga setting {key} must be a whole "
                             f"number, got {value!r}")
        if value < 0 or (key != "gutter" and value == 0):
            raise ValueError(f"manga setting {key} must be positive, got {value}")
        return value
    if key in _DICT_KEYS:
        return _coerce_dict(key, value)
    if key == "hook_teaser_scene":
        return int(_scene_no(key, value))
    if key in _FLOAT_KEYS:
        try:
            value = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"manga setting {key} must be a number, "
                             f"got {value!r}")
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
            if not isinstance(saved, dict):
                raise ValueError('style.json "manga" must be an object of '
                                 f"settings, got {saved!r}")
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
        try:
            overrides["scene_focus"] = {
                part.split(":", 1)[0].strip():
                    [float(p) for p in part.split(":", 1)[1].split(",")]
                for part in focus.split(";") if part.strip()}
        except (ValueError, IndexError):
            raise ValueError('--focus must look like '
                             f'"11:0.5,0.4,0.8;15:0.5,0.35", got {focus!r}')
    hold = opt("--hold")
    if hold:
        try:
            overrides["scene_hold"] = {
                part.split(":", 1)[0].strip(): float(part.split(":", 1)[1])
                for part in hold.split(",") if part.strip()}
        except (ValueError, IndexError):
            raise ValueError(f'--hold must look like "11:1.5,15:2", '
                             f"got {hold!r}")
    shimmer = opt("--shimmer-at")
    try:
        shimmer_at = [int(x) for x in shimmer.split(",") if x.strip()] if shimmer else []
    except ValueError:
        raise ValueError(f'--shimmer-at must look like "3,7", got {shimmer!r}')
    extras = {
        "bgm": opt("--bgm"), "rain": opt("--rain"), "out": opt("--out"),
        "shimmer_at": shimmer_at,
    }
    return overrides, extras


def _hex(colour):
    colour = colour.lstrip("#")
    if len(colour) == 3:
        colour = "".join(c * 2 for c in colour)
    return tuple(int(colour[i:i + 2], 16) for i in (0, 2, 4))
