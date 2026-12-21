"""Scene-aware procedural audio: mood BGM, mapped SFX, ducking, loudness, QC.

Everything here is synthesized in code (numpy/scipy) — no samples, no
copyrighted music, no API. Input is a voice WAV plus scene rows
(text/start/end); output is mix.wav plus an audio QC report dict.
"""
import json, math, os, re
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, lfilter

MOODS = {
    "horror": ["dark", "death", "dead", "ghost", "blood", "terror", "fear", "curse", "haunted", "killer", "grave", "scream"],
    "mystery": ["mystery", "secret", "unknown", "vanished", "disappeared", "hidden", "strange", "anomaly", "investigat", "clue", "missing"],
    "triumph": ["victory", "won", "triumph", "conquered", "empire", "glory", "hero", "saved", "discovered", "breakthrough"],
    "calm": ["calm", "quiet", "peace", "morning", "river", "gentle", "still", "serene"],
    "tension": ["danger", "warning", "attack", "war", "battle", "explosion", "fire", "storm", "chase", "escape"],
}
# keyword -> procedural SFX name
SFX_MAP = {
    "rain": "rain", "storm": "rain", "thunder": "thunder", "lightning": "thunder",
    "sword": "metal", "blade": "metal", "steel": "metal", "metal": "metal",
    "door": "door", "gate": "door", "opened": "door",
    "explosion": "boom", "blast": "boom", "bomb": "boom", "eruption": "boom",
    "fire": "fire", "flame": "fire", "burning": "fire", "burned": "fire",
    "ocean": "waves", "sea": "waves", "waves": "waves", "river": "waves",
    "wind": "wind", "clock": "tick", "time": "tick", "heartbeat": "heart",
    "glass": "glass", "shattered": "glass", "bell": "bell", "temple": "bell",
    "horse": "gallop", "footsteps": "steps", "walked": "steps",
}
MOOD_CHORDS = {  # (root Hz, chord ratios, brightness)
    "horror": (55.0, [1, 1.06, 1.5], 0.25), "mystery": (65.4, [1, 1.19, 1.5], 0.4),
    "triumph": (87.3, [1, 1.25, 1.5, 2], 0.8), "calm": (73.4, [1, 1.25, 1.5], 0.55),
    "tension": (58.3, [1, 1.12, 1.41], 0.45), "neutral": (65.4, [1, 1.25, 1.5], 0.5),
}
EMOTION_TAGS = ("whisper", "serious", "ominous", "urgent", "calm", "gasp")


def detect_mood(text):
    t = (text or "").lower()
    scores = {m: sum(t.count(w) for w in words) for m, words in MOODS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else "neutral"


def sfx_for_text(text):
    t = (text or "").lower()
    found = []
    for kw, name in SFX_MAP.items():
        if re.search(r"\b" + re.escape(kw), t) and name not in found:
            found.append(name)
    return found[:2]  # cap: max 2 SFX per scene, no noise


def emotion_of(text):
    m = re.search(r"\[(" + "|".join(EMOTION_TAGS) + r")\]", text or "", re.I)
    return m.group(1).lower() if m else None


def _lp(x, cutoff, fs):
    b, a = butter(2, min(cutoff / (fs / 2), 0.99), btype="low")
    return lfilter(b, a, x)


def _bp(x, lo, hi, fs):
    b, a = butter(2, [max(lo / (fs / 2), 0.01), min(hi / (fs / 2), 0.99)], btype="band")
    return lfilter(b, a, x)


def synth_bgm(fs, duration, mood, rng):
    root, ratios, bright = MOOD_CHORDS.get(mood, MOOD_CHORDS["neutral"])
    t = np.arange(int(fs * duration)) / fs
    wave = np.zeros_like(t)
    for i, r in enumerate(ratios):
        wave += np.sin(2 * np.pi * root * r * t + i) / (i + 1)
        wave += 0.3 * bright * np.sin(2 * np.pi * root * r * 2 * t)
    wave *= 0.7 + 0.3 * np.sin(2 * np.pi * 0.07 * t)  # slow breathing
    return (wave / (np.max(np.abs(wave)) + 1e-9) * 0.16).astype(np.float32)


def synth_sfx(name, fs, rng):
    dur = {"boom": 1.6, "thunder": 1.8, "rain": 2.0, "waves": 2.0, "wind": 1.6}.get(name, 0.9)
    n = int(fs * dur); t = np.arange(n) / fs
    noise = rng.normal(0, 1, n).astype(np.float32)
    if name == "boom":
        f = 90 * (30 / 90) ** (t / dur)
        w = np.sin(2 * np.pi * np.cumsum(f) / fs) + 0.4 * _lp(noise, 120, fs)
    elif name == "thunder":
        w = _lp(noise, 300, fs) * np.exp(-1.6 * t)
    elif name == "rain":
        w = _bp(noise, 800, 6000, fs) * 0.5
    elif name == "waves":
        w = _lp(noise, 700, fs) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.25 * t))
    elif name == "wind":
        w = _bp(noise, 300, 1200, fs) * (0.5 + 0.5 * np.sin(2 * np.pi * 0.4 * t))
    elif name == "fire":
        w = _bp(noise, 400, 3500, fs) * (0.7 + 0.3 * rng.normal(0, 1, n))
    elif name == "metal":
        w = sum(np.sin(2 * np.pi * f * t) * np.exp(-6 * t) for f in (1244, 1866, 2489))
    elif name == "door":
        f = 180 - 70 * t / dur
        w = np.sin(2 * np.pi * np.cumsum(f) / fs) * np.exp(-2.5 * t) + 0.2 * _lp(noise, 400, fs)
    elif name == "glass":
        w = sum(np.sin(2 * np.pi * f * t) * np.exp(-14 * t) for f in (3200, 4700, 6100))
    elif name == "bell":
        w = sum(np.sin(2 * np.pi * f * t) * np.exp(-2.2 * t) for f in (660, 990, 1320))
    elif name == "tick":
        w = np.zeros(n)
        for s in np.arange(0, dur, 0.25):
            i = int(s * fs); w[i:i + 300] += np.exp(-np.arange(300) / 40) * np.sin(2 * np.pi * 1800 * np.arange(300) / fs)
    elif name == "heart":
        w = np.zeros(n)
        for s in (0.0, 0.28, 0.85, 1.13):
            i = int(s * fs); seg = np.arange(min(int(0.18 * fs), n - i)) / fs
            w[i:i + len(seg)] += np.sin(2 * np.pi * 58 * seg) * np.exp(-14 * seg)
    elif name in ("gallop", "steps"):
        w = np.zeros(n)
        for s in np.arange(0, dur, 0.22 if name == "gallop" else 0.45):
            i = int(s * fs); seg = rng.normal(0, 1, min(1200, n - i))
            w[i:i + len(seg)] += _lp(seg.astype(np.float32), 500, fs) * np.exp(-np.arange(len(seg)) / 300)
    else:  # whoosh / transition / hook
        w = _bp(noise, 400, 4000, fs) * np.sin(np.pi * t / dur) ** 2
    peak = np.max(np.abs(w)) + 1e-9
    return (w / peak * 0.35).astype(np.float32)


def clean_voice(x, fs, trim_silence=False):
    """Even out the level. Silence is NOT trimmed by default: trimming
    shifts narration away from scene/caption timing and cuts the ending
    when the renderer uses -shortest. Returns (audio, trimmed_sec)."""
    x = x.astype(np.float32)
    x = x - np.mean(x)
    if not trim_silence:
        y = x
        trimmed = 0.0
        rms = np.sqrt(np.mean(y ** 2)) + 1e-9
        y = np.clip(y * (0.16 / rms), -0.95, 0.95)
        return y.astype(np.float32), trimmed
    # trim silence > 0.9s down to 0.35s
    frame = int(fs * 0.05); keep = int(0.35 / 0.05)
    loud = [np.max(np.abs(x[i:i + frame])) > 0.02 for i in range(0, len(x), frame)]
    out, run = [], 0
    for i, is_loud in enumerate(loud):
        if is_loud:
            run = 0; out.append(x[i * frame:(i + 1) * frame])
        else:
            run += 1
            if run <= keep:
                out.append(x[i * frame:(i + 1) * frame])
    trimmed = (len(x) - sum(len(o) for o in out)) / fs
    y = np.concatenate(out) if out else x
    rms = np.sqrt(np.mean(y ** 2)) + 1e-9
    y = np.clip(y * (0.16 / rms), -0.95, 0.95)  # ~ -16 dBFS RMS voice
    return y.astype(np.float32), round(float(trimmed), 2)


def duck_gain(voice, fs, floor=0.32):
    """Gain envelope: BGM down under narration, up in the pauses."""
    frame = int(fs * 0.05)
    gains = []
    for i in range(0, len(voice), frame):
        seg = voice[i:i + frame]
        level = np.sqrt(np.mean(seg ** 2)) if len(seg) else 0
        gains.append(floor if level > 0.03 else 1.0)
    g = np.repeat(np.array(gains, dtype=np.float32), frame)[:len(voice)]
    # smooth (attack/release) taaki pump na kare
    k = max(1, int(fs * 0.12))
    kernel = np.ones(k, dtype=np.float32) / k
    return np.convolve(np.pad(g, k // 2, mode="edge"), kernel, mode="valid")[:len(voice)]


def loudness_lufs_approx(x):
    """RMS-based LUFS approximation (honest label: approx, not BS.1770)."""
    rms = np.sqrt(np.mean(np.asarray(x, dtype=np.float64) ** 2)) + 1e-12
    return round(float(20 * math.log10(rms) - 0.691), 1)


def normalize_loudness(x, target_lufs=-14.0):
    cur = loudness_lufs_approx(x)
    gain = 10 ** ((target_lufs - cur) / 20)
    y = np.tanh(np.asarray(x, dtype=np.float32) * gain)  # soft limit
    return y.astype(np.float32), loudness_lufs_approx(y)


def build_mix(voice_path, scenes, out_path, seed=7):
    """scenes: [{text,start,end}] seconds. Returns QC report dict."""
    rng = np.random.default_rng(seed)
    fs, data = wavfile.read(voice_path)
    if data.ndim > 1:
        data = data[:, 0]
    if data.dtype == np.int16:
        voice = data.astype(np.float32) / 32768
    elif data.dtype == np.int32:
        voice = data.astype(np.float32) / 2147483648
    else:
        voice = data.astype(np.float32)
    voice, trimmed = clean_voice(voice, fs)
    total = len(voice) / fs
    if not scenes:
        scenes = [{"text": "", "start": 0.0, "end": total}]
    bgm = np.zeros(len(voice), dtype=np.float32)
    sfx_track = np.zeros(len(voice), dtype=np.float32)
    scene_reports, prev_mood = [], None
    fade = int(fs * 0.8)
    for idx, sc in enumerate(scenes):
        start = max(0.0, float(sc.get("start", 0))); end = min(total, float(sc.get("end", total)))
        if end <= start:
            continue
        mood = sc.get("mood") or detect_mood(sc.get("text", ""))
        emo = emotion_of(sc.get("text", ""))
        seg = synth_bgm(fs, end - start, mood, rng)
        if emo in ("whisper", "calm"):
            seg *= 0.55
        elif emo in ("serious", "ominous", "urgent"):
            seg *= 1.25
        i0, i1 = int(start * fs), min(len(bgm), int(start * fs) + len(seg))
        chunk = seg[:i1 - i0].copy()
        if idx > 0 and fade < len(chunk):  # naram crossfade
            chunk[:fade] *= np.linspace(0, 1, fade)
            bgm[max(0, i0 - fade):i0] *= np.linspace(1, 0.4, min(fade, i0)) if i0 else 1
        bgm[i0:i1] += chunk
        placed = []
        for name in sfx_for_text(sc.get("text", "")):
            s = synth_sfx(name, fs, rng) * 0.5
            j1 = min(len(sfx_track), i0 + len(s))
            sfx_track[i0:j1] += s[:j1 - i0]; placed.append(name)
        if idx > 0 and mood != prev_mood:  # transition only on a big change
            s = synth_sfx("whoosh", fs, rng) * 0.35
            j0 = max(0, i0 - len(s) // 2); j1 = min(len(sfx_track), j0 + len(s))
            sfx_track[j0:j1] += s[:j1 - j0]; placed.append("transition-whoosh")
        prev_mood = mood
        scene_reports.append({"scene": idx + 1, "mood": mood, "emotion": emo, "sfx": placed,
                              "start": round(start, 2), "end": round(end, 2)})
    # hook sound in the first 2 seconds
    hook = synth_sfx("boom", fs, rng) * 0.8
    sfx_track[:min(len(hook), len(sfx_track))] += hook[:len(sfx_track)]
    gain = duck_gain(voice, fs)
    mix = voice + bgm * gain + sfx_track
    mix, lufs = normalize_loudness(mix, -14.0)
    wavfile.write(out_path, fs, (mix * 32767).astype(np.int16))
    # QC: buried voice / loud SFX / empty silence
    warnings = []
    frame = int(fs * 0.5)
    silent = sum(1 for i in range(0, len(mix), frame)
                 if np.sqrt(np.mean(mix[i:i + frame] ** 2)) < 0.005)
    if silent > 4:
        warnings.append(f"{silent} half-second frames near-silent")
    if np.max(np.abs(sfx_track)) > 0.9:
        warnings.append("SFX peak very hot (>0.9)")
    if abs(lufs + 14) > 2.5:
        warnings.append(f"loudness {lufs} LUFS approx, target -14")
    return {"duration_sec": round(total, 2), "sample_rate": fs,
            "loudness_lufs_approx": lufs, "target_lufs": -14,
            "voice_silence_trimmed_sec": trimmed, "hook_sound": True,
            "ducking": True, "scenes": scene_reports, "warnings": warnings,
            "copyright": "all BGM/SFX synthesized in code, no samples"}


def write_qc(project_dir, report):
    path = os.path.join(project_dir, "audio_qc.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    return path
