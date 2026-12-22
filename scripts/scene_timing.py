"""Scene duration cap and safe auto-splitting into sub-scenes.

Production long videos had 8-11s scenes sitting on one still image; the
picture felt frozen long before the narration moved on. Scenes are capped
at ``MAX_SCENE_SECONDS``: QC flags anything longer with a concrete split
suggestion, and the renderer auto-splits where it is safe (enough words to
give every sub-scene real text), reusing the scene's image with a fresh
camera move per sub-scene so the shot visibly changes.
"""
import math
import re

MAX_SCENE_SECONDS = 6.0
_CAMERA_CYCLE = ("slow-zoom-in", "slow-zoom-out", "pan", "slow-zoom-in")


def _clean(text):
    return re.sub(r"\[[^\]]+\]", "", text or "").strip()


def _split_text(text, parts):
    """Split narration into *parts* chunks at sentence/clause boundaries.

    Returns None when there are not enough words to split safely (every
    chunk needs at least two words, otherwise captions would stutter).
    """
    words = _clean(text).split()
    if len(words) < parts * 2:
        return None
    # Balanced chunks: a punctuation cut near the ideal point wins, but
    # never at the cost of one chunk carrying twice the words (its
    # sub-scene would break the duration cap again).
    punct = {i + 1 for i, w in enumerate(words[:-1])
             if w.endswith((".", "?", "!", ",", ";", ":"))}
    chunks, start = [], 0
    for k in range(1, parts):
        ideal = len(words) * k / parts
        lo, hi = start + 2, len(words) - 2 * (parts - k)
        cut = min(range(lo, hi + 1),
                  key=lambda c: abs(c - ideal) - (1.5 if c in punct else 0))
        chunks.append(" ".join(words[start:cut]))
        start = cut
    chunks.append(" ".join(words[start:]))
    return chunks if all(len(c.split()) >= 2 for c in chunks) else None


def split_scene(scene, index, cap=MAX_SCENE_SECONDS, word_timings=None):
    """Split one scene into sub-scenes of at most *cap* seconds.

    ``index`` is the 1-based scene number; sub-scenes keep it as
    ``image_index`` so they reuse the same sNN image. When exact
    ``word_timings`` (from WORDS.tsv) cover the scene, cut times snap to
    real spoken-word starts instead of word-count proportions.
    Returns [scene] unchanged when already under the cap or unsafe to split.
    """
    start, end = float(scene["start"]), float(scene["end"])
    duration = end - start
    if duration <= cap:
        return [dict(scene, image_index=scene.get("image_index", index))]
    parts = math.ceil(duration / cap)
    chunks = _split_text(scene.get("text", ""), parts)
    if chunks is None:
        return [dict(scene, image_index=scene.get("image_index", index))]
    # Cut times: proportional to chunk word counts, snapped to word starts.
    total_words = sum(len(c.split()) for c in chunks)
    in_window = [w for w in (word_timings or [])
                 if start <= w["start"] < end]
    cuts, done = [], 0
    headroom = max(0.0, cap - duration / parts)  # slack before cap breaks
    for k, chunk in enumerate(chunks[:-1], 1):
        done += len(chunk.split())
        cut = start + duration * done / total_words
        if in_window:
            cut = min(in_window, key=lambda w: abs(w["start"] - cut))["start"]
        ideal = start + duration * k / parts
        cut = min(max(cut, ideal - headroom * 0.8, start + 0.5),
                  ideal + headroom * 0.8, end - 0.5)
        cuts.append(cut)
    bounds = [start] + cuts + [end]
    out = []
    for k, chunk in enumerate(chunks):
        sub = dict(scene)
        sub.update({"text": chunk, "start": round(bounds[k], 3),
                    "end": round(bounds[k + 1], 3),
                    "image_index": scene.get("image_index", index),
                    "subscene": (k + 1, parts),
                    "camera": _CAMERA_CYCLE[k % len(_CAMERA_CYCLE)]
                    if k else scene.get("camera", "slow-zoom-in")})
        out.append(sub)
    return out


def split_scenes(scenes, cap=MAX_SCENE_SECONDS, word_timings=None):
    """Auto-split every over-cap scene; returns (scenes, split_count)."""
    out, splits = [], 0
    for i, scene in enumerate(scenes, 1):
        pieces = split_scene(scene, i, cap=cap, word_timings=word_timings)
        splits += len(pieces) - 1
        out.extend(pieces)
    return out, splits


def split_suggestion(scene, index, cap=MAX_SCENE_SECONDS):
    """Human QC line for an over-cap scene, or None when under the cap."""
    duration = float(scene["end"]) - float(scene["start"])
    if duration <= cap:
        return None
    parts = math.ceil(duration / cap)
    chunks = _split_text(scene.get("text", ""), parts)
    if chunks is None:
        return (f"scene {index} is {duration:.1f}s (cap {cap:.0f}s) and has "
                f"too little text to auto-split safely — add a second "
                f"image (s{index:02d}b.jpg) or split the narration by hand")
    preview = " | ".join(c[:42] + ("…" if len(c) > 42 else "")
                          for c in chunks)
    return (f"scene {index} is {duration:.1f}s (cap {cap:.0f}s) — "
            f"auto-split into {parts} sub-scenes at render: {preview}")
