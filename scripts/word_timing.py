"""Automatic word-level caption timing from the voiceover (faster-whisper).

This is the single place that turns VO.wav into WORDS.tsv. The pipeline and
the renderer both call :func:`ensure_word_timing`, so exact live-word
captions need no manual step: when faster-whisper is installed the timing
file is generated (or regenerated when the voiceover is newer) before any
frame is drawn.

faster-whisper stays an *optional* dependency (requirements-local.txt): it
pulls in a model download, so the base install stays light. But when it is
available the auto-step is mandatory, and when it is not, callers must warn
loudly and only then fall back to scene-timing estimates.
"""
import csv
import importlib.util
import os

WORDS_FILE = "WORDS.tsv"
VOICE_FILE = "VO.wav"
INSTALL_HINT = ("pip install faster-whisper  "
                "(or: pip install -r requirements-local.txt)")
FALLBACK_WARNING = (
    "CAPTION SYNC FALLBACK: no exact word timing, so live captions will "
    "follow scene timing and can drift from the voice. Install "
    "faster-whisper for exact sync: " + INSTALL_HINT)


class WordTimingUnavailable(RuntimeError):
    """faster-whisper (or the voiceover) is missing; timing cannot be made."""


def faster_whisper_available():
    return importlib.util.find_spec("faster_whisper") is not None


def _default_model_factory():
    if not faster_whisper_available():
        raise WordTimingUnavailable(
            "faster-whisper is not installed, so exact word timing cannot "
            "be generated. Install it with: " + INSTALL_HINT)
    from faster_whisper import WhisperModel
    return WhisperModel("base", device="cpu", compute_type="int8")


def transcribe_words(wav_path, model_factory=None):
    """Run faster-whisper on *wav_path*; return [{line,i,start,end,word}].

    ``model_factory`` is injectable so tests can mock the model; in
    production it builds a real faster-whisper ``WhisperModel``.
    """
    if not os.path.exists(wav_path):
        raise WordTimingUnavailable(f"voiceover not found: {wav_path}")
    model = (model_factory or _default_model_factory)()
    segments, _info = model.transcribe(wav_path, word_timestamps=True)
    words = []
    for seg in segments:
        for w in (getattr(seg, "words", None) or []):
            text = (w.word or "").strip()
            if not text:
                continue
            words.append({"line": str(getattr(seg, "id", 0)),
                          "i": str(len(words)),
                          "start": f"{float(w.start):.3f}",
                          "end": f"{float(w.end):.3f}",
                          "word": text})
    return words


def write_words_tsv(words, out_path):
    """Write WORDS.tsv atomically (a crash never leaves a half file)."""
    tmp = out_path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=["line", "i", "start", "end", "word"], delimiter="\t")
        writer.writeheader()
        writer.writerows(words)
    os.replace(tmp, out_path)
    return out_path


def load_words(words_path):
    """Read WORDS.tsv -> [{word,start,end}] sorted by start (floats)."""
    if not os.path.exists(words_path):
        return []
    words = []
    with open(words_path, encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            try:
                words.append({"word": (r.get("word") or "").strip(),
                              "start": float(r.get("start", 0)),
                              "end": float(r.get("end", 0))})
            except (TypeError, ValueError):
                continue
    return sorted((w for w in words if w["word"]), key=lambda w: w["start"])


def words_are_fresh(project_dir):
    """True when WORDS.tsv exists, is non-empty, and is newer than VO.wav."""
    words_path = os.path.join(project_dir, WORDS_FILE)
    vo_path = os.path.join(project_dir, VOICE_FILE)
    if not os.path.exists(words_path) or os.path.getsize(words_path) == 0:
        return False
    if os.path.exists(vo_path) and \
            os.path.getmtime(vo_path) > os.path.getmtime(words_path):
        return False  # voiceover changed after timing was made: stale
    return bool(load_words(words_path))


def ensure_word_timing(project_dir, model_factory=None, force=False):
    """Make sure WORDS.tsv exists and matches the current VO.wav.

    Returns a report dict. Never raises for a missing optional dependency:
    the report says ``source="scene-estimate"`` with a loud ``warning`` so
    the caller can surface it and fall back. Raises only via
    :func:`transcribe_words` callers that ask for it directly.
    """
    words_path = os.path.join(project_dir, WORDS_FILE)
    vo_path = os.path.join(project_dir, VOICE_FILE)
    if not force and words_are_fresh(project_dir):
        return {"source": "whisper-words", "words_file": words_path,
                "words": len(load_words(words_path)), "generated": False,
                "warning": None}
    if not os.path.exists(vo_path):
        return {"source": "scene-estimate", "words_file": None, "words": 0,
                "generated": False,
                "warning": "CAPTION SYNC FALLBACK: no VO.wav yet, so word "
                           "timing cannot be generated; captions will "
                           "follow scene timing."}
    try:
        words = transcribe_words(vo_path, model_factory=model_factory)
    except WordTimingUnavailable as e:
        return {"source": "scene-estimate", "words_file": None, "words": 0,
                "generated": False,
                "warning": f"{FALLBACK_WARNING} ({e})"}
    if not words:
        return {"source": "scene-estimate", "words_file": None, "words": 0,
                "generated": False,
                "warning": "CAPTION SYNC FALLBACK: faster-whisper heard no "
                           "words in VO.wav (silent or placeholder audio?); "
                           "captions will follow scene timing."}
    write_words_tsv(words, words_path)
    return {"source": "whisper-words", "words_file": words_path,
            "words": len(words), "generated": True, "warning": None}
