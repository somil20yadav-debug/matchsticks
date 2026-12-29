"""Retention settings from measured research, applied at render time.

Source: Manus retention research, 29 Dec 2026 (YouTube/Instagram official
benchmarks, Galloway 5,400 Shorts, 1of10 titles, vidIQ thumbnails,
WhisperX paper). One job: turn creator choices (style.json "retention"
or overrides) into a checked settings dict, plus the small validators
the renderer and QC actually call. Every value is a default the creator
can change; no format is locked.
"""
import json
import os
import re

DEFAULT_RETENTION_SETTINGS = {
    # 0-3s hook contract (Shorts/Reels): proposition, first words, break.
    "hook_proposition_by_seconds": 0.5,
    "hook_first_words_by_seconds": 1.0,
    "hook_pattern_break_by_seconds": 1.5,
    "hook_warning_floor_viewed_pct": 60,
    # Long intro: payoff/stakes/teaser/launch inside 30s, no brand card.
    "intro_window_seconds": 30,
    "brand_animation_seconds": 0,
    # Captions: 2-5 word chunks, one short line, highlight long enough.
    "caption_chunk_min_words": 2,
    "caption_chunk_max_words": 5,
    "caption_line_max_chars": 38,
    "caption_min_highlight_ms": 90,
    # Scene hold caps by format (visual must change before these).
    "scene_max_hold_reel_seconds": 4.0,
    "scene_max_hold_long_seconds": 8.0,
    "scene_max_hold_manga_seconds": 6.0,
    # End hook + series identity.
    "end_hook_hold_seconds": 2.0,
    "next_episode_id": None,
    # Comment prompt: one A/B question, on screen at most 2.5s.
    "comment_prompt": None,
    "comment_prompt_seconds": 2.5,
    # Thumbnail defaults (generated separately, never a video frame).
    "thumbnail_width": 1280,
    "thumbnail_height": 720,
    "thumbnail_subject_fraction": 0.33,
    "thumbnail_contrast_ratio_min": 8,
}

_NUM_KEYS = {k for k, v in DEFAULT_RETENTION_SETTINGS.items()
             if isinstance(v, (int, float))}
_GREETINGS = ("hello", "hi guys", "hey guys", "welcome", "namaste",
              "subscribe", "channel")


def resolve_retention_settings(overrides=None, project_dir=None):
    """Defaults <- project style.json "retention" <- explicit overrides."""
    settings = dict(DEFAULT_RETENTION_SETTINGS)
    if project_dir:
        path = os.path.join(project_dir, "style.json")
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    saved = json.load(f).get("retention") or {}
            except (ValueError, AttributeError):
                saved = {}
            if not isinstance(saved, dict):
                raise ValueError('style.json "retention" must be an object '
                                 f"of settings, got {saved!r}")
            for key, value in saved.items():
                if key in settings:
                    settings[key] = _coerce(key, value)
    for key, value in (overrides or {}).items():
        if key not in settings:
            raise ValueError(f"unknown retention setting: {key} "
                             f"(known: {', '.join(sorted(settings))})")
        if value is not None:
            settings[key] = _coerce(key, value)
    _validate(settings)
    return settings


def _coerce(key, value):
    if key in _NUM_KEYS:
        try:
            value = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"retention setting {key} must be a number, "
                             f"got {value!r}")
        if value < 0:
            raise ValueError(f"retention setting {key} must not be "
                             f"negative, got {value}")
        return int(value) if float(value).is_integer() and \
            isinstance(DEFAULT_RETENTION_SETTINGS[key], int) else value
    return value


def _validate(s):
    if s["caption_chunk_min_words"] > s["caption_chunk_max_words"]:
        raise ValueError("retention setting caption_chunk_min_words must "
                         "not exceed caption_chunk_max_words")
    if s["comment_prompt_seconds"] > 2.5:
        raise ValueError("retention setting comment_prompt_seconds must "
                         "be at most 2.5 (research cap for on-screen "
                         "comment prompts)")
    if not 0 < s["thumbnail_subject_fraction"] < 1:
        raise ValueError("retention setting thumbnail_subject_fraction "
                         "must be between 0 and 1")
    if s["comment_prompt"]:
        validate_comment_prompt(s["comment_prompt"])


def scene_max_hold(fmt, settings=None):
    """Max seconds one visual may hold, by format (research defaults)."""
    s = settings or DEFAULT_RETENTION_SETTINGS
    fmt = str(fmt or "long").lower()
    if fmt.startswith(("short", "reel")):
        return s["scene_max_hold_reel_seconds"]
    if fmt.startswith("manga"):
        return s["scene_max_hold_manga_seconds"]
    return s["scene_max_hold_long_seconds"]


def chunk_words(words, settings=None):
    """Group timed words into caption chunks: 2-5 words, <=38 chars.

    ``words`` are dicts with at least ``word``; sentence/clause ends close
    a chunk early once the minimum is met. Returns lists of word dicts.
    """
    s = settings or DEFAULT_RETENTION_SETTINGS
    chunks, cur = [], []
    for w in words:
        cur.append(w)
        text = " ".join(x["word"] for x in cur)
        ends = w["word"].endswith((".", "?", "!"))
        clause = w["word"].endswith((",", ";", ":"))
        if len(cur) >= s["caption_chunk_max_words"] or ends or \
                (len(cur) >= s["caption_chunk_min_words"] and
                 (clause or len(text) >= s["caption_line_max_chars"])):
            chunks.append(cur)
            cur = []
    if cur:
        # A one-word tail reads as a stutter; merge it into the last chunk.
        if len(cur) < s["caption_chunk_min_words"] and chunks:
            chunks[-1].extend(cur)
        else:
            chunks.append(cur)
    return chunks


def validate_hook_opening(first_line, frame0_is_title_card=False,
                          settings=None):
    """Reject openings the research says die: title card, greeting, CTA."""
    s = settings or DEFAULT_RETENTION_SETTINGS
    problems = []
    if frame0_is_title_card:
        problems.append("frame 0 is a logo/title card; the hook contract "
                        "needs a visual event already in progress")
    line = (first_line or "").strip().lower()
    if any(line.startswith(g) for g in _GREETINGS):
        problems.append("first line is a greeting/CTA; first spoken words "
                        f"by {s['hook_first_words_by_seconds']}s must be "
                        "the hook itself")
    if not line:
        problems.append("no first line; the hook needs spoken words by "
                        f"{s['hook_first_words_by_seconds']}s")
    return problems


def validate_comment_prompt(prompt):
    """One A/B story question; never targets real people or groups."""
    text = str(prompt or "").strip()
    if not text:
        raise ValueError("comment_prompt must not be empty")
    if re.search(r"\b(comment below|subscribe)\b", text.lower()):
        raise ValueError("comment_prompt: bare 'comment below/subscribe' "
                         "measured no effect; ask an A/B story question")
    return text


def series_render_check(settings):
    """Series renders must name the next episode (end-hook contract)."""
    s = settings or DEFAULT_RETENTION_SETTINGS
    if not s.get("next_episode_id"):
        return ("next_episode_id is not set; the end hook must point at "
                "the exact next episode, not a vague 'Part 2 soon'")
    return None
