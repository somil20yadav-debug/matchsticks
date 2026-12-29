"""Manga reel audio: voice slots, ducked BGM, rain, whoosh, shimmer.

One job: build the quiet premium mix and the per-line timing slots the
render pops panels on. Timing rules come from manga_layout.
"""
import subprocess

import numpy as np

from manga_layout import line_pause
from manga_settings import SR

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
