"""Reel format settings: layout zones, defaults, validation, flags.

One job: turn creator choices (CLI flags or style.json "reel") into a
checked settings dict. Drawing one frame is reel_frame; matching
project scenes is shorts_scenes; shorts_builder is the front door
that re-exports every name so old imports keep working.
"""
import json
import os
import re

# --- Reel layout v2 zones (1080x1920): title / image / caption ---
REEL_W, REEL_H = 1080, 1920
REEL_TITLE_ZONE = (0, 0, REEL_W, 360)
REEL_IMAGE_ZONE = (0, 360, REEL_W, 1500)
REEL_CAPTION_ZONE = (0, 1500, REEL_W, REEL_H)
REEL_BG = (12, 12, 18)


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
        try:
            value = int(value)
        except (TypeError, ValueError):
            raise ValueError(f"reel setting {key} must be a whole "
                             f"number, got {value!r}")
        if value <= 0:
            raise ValueError(f"reel setting {key} must be positive, got {value}")
        return value
    if key in _FLOAT_KEYS:
        try:
            value = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"reel setting {key} must be a number, "
                             f"got {value!r}")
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
            if not isinstance(saved, dict):
                raise ValueError('style.json "reel" must be an object of '
                                 f"settings, got {saved!r}")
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
