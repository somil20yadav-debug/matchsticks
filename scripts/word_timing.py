"""Automatic word-level caption timing from the voiceover (faster-whisper).

This is the single place that turns VO.wav into WORDS.tsv. The pipeline and
the renderer both call :func:`ensure_word_timing`, so exact live-word
captions need no manual step: when faster-whisper is installed the timing
file is generated (or regenerated when the voiceover is newer) before any
frame is drawn.

The default recipe is the one proven in Video Factory production:
faster-whisper ``small`` on CPU/int8, ``language="hi"``, the TTS script
passed as ``initial_prompt`` so names spell right, then the heard word
times mapped scene by scene onto the script's own (Roman) words, so
captions show the script text lighting up on the voice's timing even
though Whisper hears Hindi in Devanagari.

faster-whisper stays an *optional* dependency (requirements-local.txt): it
pulls in a model download (~484 MB for ``small``, once), so the base
install stays light. But when it is available the auto-step is mandatory,
and when it is not, callers must warn loudly and only then fall back to
scene-timing estimates.

Per-project settings live in style.json under ``"whisper"``:
``{"enabled": true, "model": "small", "language": "hi", "align": false}``.
``language: ""`` means auto-detect. ``align`` is the optional WhisperX
forced-alignment step (permissive aligners only, off by default).
"""
import csv
import importlib.util
import inspect
import json
import os
import re

WORDS_FILE = "WORDS.tsv"
VOICE_FILE = "VO.wav"
INSTALL_HINT = ("pip install faster-whisper  "
                "(or: pip install -r requirements-local.txt)")
FALLBACK_WARNING = (
    "CAPTION SYNC FALLBACK: no exact word timing, so live captions will "
    "follow scene timing and can drift from the voice. Install "
    "faster-whisper for exact sync: " + INSTALL_HINT)

DEFAULT_WHISPER_SETTINGS = {
    "enabled": True,
    "model": "small",     # proven Video Factory default (CPU int8)
    "language": "hi",     # Hindi/Hinglish narration; "" = auto-detect
    "align": False,       # WhisperX forced alignment: opt-in download
}
# Whisper prompts cap out around 224 tokens; the opening of the script is
# enough to fix names/spelling. shortcut: prompt is the script head, not
# per-scene slices; upgrade to scene slices if long-form names drift.
PROMPT_MAX_CHARS = 800


class WordTimingUnavailable(RuntimeError):
    """faster-whisper (or the voiceover) is missing; timing cannot be made."""


def resolve_whisper_settings(overrides=None, project_dir=None):
    """Defaults <- project style.json "whisper" <- explicit overrides.

    Bad settings are a clear ValueError naming the key, never a silent
    fallback: a typo'd model name must not quietly change caption sync.
    """
    settings = dict(DEFAULT_WHISPER_SETTINGS)
    if project_dir:
        path = os.path.join(project_dir, "style.json")
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    saved = json.load(f).get("whisper") or {}
            except (ValueError, AttributeError):
                saved = {}
            if not isinstance(saved, dict):
                raise ValueError('style.json "whisper" must be an object '
                                 f"of settings, got {saved!r}")
            for key, value in saved.items():
                settings[key] = _check_setting(key, value)
    for key, value in (overrides or {}).items():
        if value is not None:
            settings[key] = _check_setting(key, value)
    return settings


def _check_setting(key, value):
    if key not in DEFAULT_WHISPER_SETTINGS:
        raise ValueError(f"unknown whisper setting: {key} (known: "
                         f"{', '.join(sorted(DEFAULT_WHISPER_SETTINGS))})")
    if key in ("enabled", "align") and not isinstance(value, bool):
        raise ValueError(f"whisper setting {key} must be true or false, "
                         f"got {value!r}")
    if key == "model" and not (isinstance(value, str) and value.strip()):
        raise ValueError(f"whisper setting model must be a model name "
                         f"like 'small', got {value!r}")
    if key == "language" and not isinstance(value, str):
        raise ValueError(f"whisper setting language must be a code like "
                         f"'hi' (or '' for auto-detect), got {value!r}")
    return value.strip() if isinstance(value, str) else value


def faster_whisper_available():
    return importlib.util.find_spec("faster_whisper") is not None


def _default_model_factory(model="small"):
    if not faster_whisper_available():
        raise WordTimingUnavailable(
            "faster-whisper is not installed, so exact word timing cannot "
            "be generated. Install it with: " + INSTALL_HINT)
    from faster_whisper import WhisperModel
    # First use downloads the model (~484 MB for small) to the HF cache.
    # Cap threads: more threads than cores only thrash on small machines.
    return WhisperModel(model, device="cpu", compute_type="int8",
                        cpu_threads=min(4, os.cpu_count() or 1))


def _call_factory(model_factory, model):
    """Injected factories may take the model name or nothing (old mocks)."""
    try:
        params = inspect.signature(model_factory).parameters
    except (TypeError, ValueError):
        params = {}
    takes_arg = any(p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD,
                               p.VAR_POSITIONAL)
                    for p in params.values())
    return model_factory(model) if takes_arg else model_factory()


def _decode_audio(wav_path):
    """16 kHz mono float32 samples via ffmpeg (the Video Factory route).

    Passing a file path makes faster-whisper decode through PyAV, whose
    version skew breaks it in the wild (av.open metadata_errors); an
    array bypasses that entirely. Falls back to the path when ffmpeg
    or numpy is unavailable.
    """
    try:
        import subprocess

        import numpy as np
        raw = subprocess.check_output(
            ["ffmpeg", "-v", "error", "-i", wav_path,
             "-ar", "16000", "-ac", "1", "-f", "f32le", "-"],
            stderr=subprocess.DEVNULL)
        audio = np.frombuffer(raw, dtype=np.float32)
        return audio if len(audio) else wav_path
    except Exception:
        return wav_path


def transcribe_words(wav_path, model_factory=None, language="hi",
                     initial_prompt=None, model="small"):
    """Run faster-whisper on *wav_path*; return [{line,i,start,end,word}].

    ``model_factory`` is injectable so tests can mock the model; in
    production it builds a real faster-whisper ``WhisperModel``.
    ``language`` ("hi" for Hindi/Hinglish, ""/None for auto-detect) and
    ``initial_prompt`` (the script, so names spell right) follow the
    proven Video Factory recipe.
    """
    if not os.path.exists(wav_path):
        raise WordTimingUnavailable(f"voiceover not found: {wav_path}")
    model_obj = _call_factory(model_factory or _default_model_factory, model)
    kwargs = {"word_timestamps": True, "vad_filter": True}
    if language:
        kwargs["language"] = language
    if initial_prompt:
        kwargs["initial_prompt"] = initial_prompt[:PROMPT_MAX_CHARS]
    # Only pass options the model actually accepts (old mocks, old builds).
    try:
        params = inspect.signature(model_obj.transcribe).parameters
        if not any(p.kind == p.VAR_KEYWORD for p in params.values()):
            kwargs = {k: v for k, v in kwargs.items() if k in params}
    except (TypeError, ValueError):
        pass
    segments, _info = model_obj.transcribe(_decode_audio(wav_path), **kwargs)
    words = []
    for seg in segments:
        for w in (getattr(seg, "words", None) or []):
            text = (w.word or "").strip()
            # Drop hallucinated filler: bare combining marks ("ौ" over
            # BGM/pauses) and zero-duration prompt echoes at the end.
            if not any(c.isalnum() for c in text) or \
                    float(w.end) <= float(w.start):
                continue
            words.append({"line": str(getattr(seg, "id", 0)),
                          "i": str(len(words)),
                          "start": f"{float(w.start):.3f}",
                          "end": f"{float(w.end):.3f}",
                          "word": text})
    return words


def read_script_lines(project_dir):
    """Narration lines for prompt + Roman mapping: [{text, words}].

    Scene text from SCENES.tsv/LINES.tsv (the same text the voice was
    synthesized from), else SCRIPT.md lines. Speaker labels ("Ladki:")
    and emotion tags ("[whisper]") are not spoken caption words.
    """
    lines = []
    for name in ("SCENES.tsv", "LINES.tsv"):
        path = os.path.join(project_dir, name)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                for r in csv.DictReader(f, delimiter="\t"):
                    text = r.get("text") or r.get("line") or \
                        r.get("narration") or ""
                    if text.strip():
                        lines.append(text)
            if lines:
                break
    if not lines:
        path = os.path.join(project_dir, "SCRIPT.md")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                lines = [l.strip() for l in f
                         if l.strip() and not l.startswith("#")]
    out = []
    for text in lines:
        text = re.sub(r"\[[^\]]+\]", "", text)
        text = re.sub(r"^\s*[A-Z][\w]{0,19}:\s*", "", text) \
            if re.match(r"^\s*[A-Z][\w]{0,19}:\s+\S", text) else text
        words = text.split()
        if words:
            out.append({"text": " ".join(words), "words": words})
    return out


def map_script_words(heard, lines):
    """Put script (Roman) words on heard word times, scene by scene.

    Heard words are dealt to scenes in proportion to each scene's script
    word count; inside a scene, equal counts zip 1:1 and unequal counts
    interpolate across the scene's heard span, so starts stay monotonic
    and the last word ends when the voice does. ``line`` is the 1-based
    scene number and ``i`` the word index in it (render cue format).
    """
    script_total = sum(len(l["words"]) for l in lines)
    if not heard or not script_total:
        return heard
    out, dealt = [], 0
    for line_no, line in enumerate(lines, 1):
        count = len(line["words"])
        upto = round((dealt + count) * len(heard) / script_total)
        span = heard[round(dealt * len(heard) / script_total):upto] \
            or [heard[min(len(heard) - 1,
                          round(dealt * len(heard) / script_total))]]
        dealt += count
        starts = [float(w["start"]) for w in span]
        last_end = float(span[-1]["end"])
        for j, word in enumerate(line["words"]):
            if len(span) == count:
                start, end = starts[j], float(span[j]["end"])
            elif count == 1:
                start, end = starts[0], last_end
            elif len(span) == 1:
                step = (last_end - starts[0]) / count
                start, end = starts[0] + j * step, starts[0] + (j + 1) * step
            else:
                pos = j * (len(span) - 1) / (count - 1)
                lo = int(pos)
                hi = min(lo + 1, len(span) - 1)
                start = starts[lo] + (starts[hi] - starts[lo]) * (pos - lo)
                end = last_end if j == count - 1 else None
            out.append({"line": str(line_no), "i": str(j),
                        "start": start, "end": end, "word": word})
    # Fill interpolated ends from the next start; keep times increasing.
    for k, w in enumerate(out):
        nxt = out[k + 1]["start"] if k + 1 < len(out) else None
        if w["end"] is None:
            w["end"] = nxt if nxt is not None else w["start"] + 0.2
        if nxt is not None and w["end"] > nxt and \
                abs(w["end"] - float(heard[-1]["end"])) > 1e-9:
            w["end"] = max(nxt, w["start"] + 0.01)
        w["end"] = max(w["end"], w["start"] + 0.01)
        w["start"] = f"{w['start']:.3f}"
        w["end"] = f"{w['end']:.3f}"
    return out


# WhisperX forced alignment (retention research: word precision/recall
# 84.1/60.3 vs Whisper's own 78.9/52.1). OPTIONAL and off by default:
# it downloads models, so nothing here runs until align is turned on in
# settings (or align=True is passed). Only permissive-licence aligners
# are allowed - WhisperX's default non-English aligners include
# CC-BY-NC models, and pyannote diarization is gated; neither is used.
ALIGN_MODELS = {
    "hi": "ai4bharat/indicwav2vec-hindi",   # Apache-2.0
    "en": "WAV2VEC2_ASR_BASE_960H",          # MIT (torchaudio bundle)
}


def whisperx_available():
    return importlib.util.find_spec("whisperx") is not None


def align_words_whisperx(wav_path, words, language="hi", aligner=None):
    """Refine word times by forced alignment; return (words, quality).

    ``aligner`` is injectable for tests: aligner(wav, words, model_name)
    -> words. In production it lazy-imports whisperx, which downloads
    the aligner model on first use - that download is the caller's
    explicit choice, never a surprise. Romanised Hinglish has no
    published aligner benchmark, so quality is reported honestly as
    "fallback" unless the language is Hindi (Devanagari) or English.
    """
    model_name = ALIGN_MODELS.get((language or "").lower())
    if model_name is None:
        return words, "fallback"
    if aligner is None:
        if not whisperx_available():
            raise WordTimingUnavailable(
                "whisperx is not installed, so forced alignment cannot "
                "run. Install it only if you accept the model download: "
                "pip install whisperx")
        aligner = _whisperx_aligner
    aligned = aligner(wav_path, words, model_name)
    return aligned, "forced-alignment"


def _whisperx_aligner(wav_path, words, model_name):
    import whisperx  # lazy: heavy, optional, downloads on first use
    audio = whisperx.load_audio(wav_path)
    model, metadata = whisperx.load_align_model(
        language_code="hi" if "indic" in model_name else "en",
        device="cpu", model_name=model_name)
    segments = [{"start": float(words[0]["start"]),
                 "end": float(words[-1]["end"]),
                 "text": " ".join(w["word"] for w in words)}] if words else []
    result = whisperx.align(segments, model, metadata, audio,
                            device="cpu", return_char_alignments=False)
    out = []
    for seg in result.get("segments", []):
        for w in seg.get("words", []):
            if "start" in w and "end" in w:
                out.append({"line": "0", "i": str(len(out)),
                            "start": f"{float(w['start']):.3f}",
                            "end": f"{float(w['end']):.3f}",
                            "word": w["word"].strip()})
    return out or words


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


def ensure_word_timing(project_dir, model_factory=None, force=False,
                       language=None, initial_prompt=None, align=None,
                       aligner=None, model=None, enabled=None):
    """Make sure WORDS.tsv exists and matches the current VO.wav.

    Settings come from style.json "whisper" (enabled/model/language/
    align); explicit arguments override them. The script (scene text)
    is the default prompt and its Roman words are mapped onto the heard
    times. Returns a report dict. Never raises for a missing optional
    dependency or a failed transcription: the report says
    ``source="scene-estimate"`` with a loud ``warning`` so the caller
    can surface it and fall back. Bad settings raise ValueError.
    """
    settings = resolve_whisper_settings(
        {"model": model, "language": language, "align": align,
         "enabled": enabled}, project_dir=project_dir)
    words_path = os.path.join(project_dir, WORDS_FILE)
    vo_path = os.path.join(project_dir, VOICE_FILE)
    base = {"model": settings["model"], "language": settings["language"]}
    if not force and words_are_fresh(project_dir):
        return {"source": "whisper-words", "words_file": words_path,
                "words": len(load_words(words_path)), "generated": False,
                "warning": None, **base}
    if not settings["enabled"]:
        return {"source": "scene-estimate", "words_file": None, "words": 0,
                "generated": False, **base,
                "warning": "CAPTION SYNC OFF: whisper is disabled in "
                           "settings (style.json \"whisper\": "
                           "{\"enabled\": false}), so captions will follow "
                           "scene timing and can drift from the voice."}
    if not os.path.exists(vo_path):
        return {"source": "scene-estimate", "words_file": None, "words": 0,
                "generated": False, **base,
                "warning": "CAPTION SYNC FALLBACK: no VO.wav yet, so word "
                           "timing cannot be generated; captions will "
                           "follow scene timing."}
    lines = read_script_lines(project_dir)
    prompt = initial_prompt if initial_prompt is not None else \
        " ".join(l["text"] for l in lines) or None
    try:
        heard = transcribe_words(vo_path, model_factory=model_factory,
                                language=settings["language"],
                                initial_prompt=prompt,
                                model=settings["model"])
    except WordTimingUnavailable as e:
        return {"source": "scene-estimate", "words_file": None, "words": 0,
                "generated": False, **base,
                "warning": f"{FALLBACK_WARNING} ({e})"}
    except Exception as e:  # model download/runtime failure: say it plainly
        return {"source": "scene-estimate", "words_file": None, "words": 0,
                "generated": False, **base,
                "warning": "CAPTION SYNC FALLBACK: faster-whisper "
                           f"({settings['model']}) failed: "
                           f"{type(e).__name__}: {e}; captions will follow "
                           "scene timing and can drift from the voice."}
    if not heard:
        return {"source": "scene-estimate", "words_file": None, "words": 0,
                "generated": False, **base,
                "warning": "CAPTION SYNC FALLBACK: faster-whisper heard no "
                           "words in VO.wav (silent or placeholder audio?); "
                           "captions will follow scene timing."}
    warning = None
    timing_quality = "whisper-timestamps"
    if settings["align"]:
        # Explicit opt-in only: WhisperX downloads its aligner model.
        try:
            heard, timing_quality = align_words_whisperx(
                vo_path, heard, language=settings["language"] or "hi",
                aligner=aligner)
        except WordTimingUnavailable as e:
            timing_quality = "fallback"
            warning = f"forced alignment skipped: {e}"
    words = map_script_words(heard, lines) if lines else heard
    script_words = sum(len(l["words"]) for l in lines)
    if script_words and abs(script_words - len(heard)) > \
            max(3, 0.25 * script_words):
        mismatch = (f"caption sync note: script has {script_words} words "
                    f"but whisper heard {len(heard)}; Roman words were "
                    "mapped by proportion, check the voice matches the "
                    "script")
        warning = f"{warning}; {mismatch}" if warning else mismatch
    write_words_tsv(words, words_path)
    return {"source": "whisper-words", "words_file": words_path,
            "words": len(words), "generated": True, "warning": warning,
            "timing_quality": timing_quality, "heard_words": len(heard),
            "script_words": script_words, "mapped": bool(lines), **base}
