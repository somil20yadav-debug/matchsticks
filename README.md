# Matchsticks 🎬

> **Created & developed by [Somil Yadav](https://github.com/somil20yadav-debug)**
> From script to documentary video, on your own computer — no paid API.

Matchsticks is a local Python video engine: it cuts a script into scene
beats, places images, adds voiceover, word-by-word caption timing,
scene-mood BGM/SFX, camera movement, and renders the final MP4 — a long
1080p video and a vertical Short, from the same project.

It is used in production for the
[ECHOES UNSEALED](https://www.youtube.com/@EchoesUnsealedOfficial) channel's videos
(~7 long masters and 16+ Short parts made so far; the honest catalog is
in [CATALOG.md](CATALOG.md)).

**Honest notes first:**
- Motion comes only from image + code — camera movement by default, a
  two-image (before/after) change where motion is needed. There are no
  video-clip scenes.
- The default path is local. Edge-TTS uses Microsoft's servers; for a
  fully offline path use Kokoro (local) or provide your own `VO.wav`.
- You can drop in your own images (`img/clean/s01.jpg`, `s01b.jpg` for
  two-image motion), or use the optional providers.

## Getting started

```bash
pip install -r requirements.txt
python matchsticks.py doctor        # what is present, what is missing, the fix
python matchsticks.py menu          # all commands in one place
```

FFmpeg is also required (`winget install Gyan.FFmpeg` / `brew install ffmpeg` /
`apt install ffmpeg`). Doctor will tell you.

### One-command video

```bash
python matchsticks.py make nalanda --topic "Nalanda University burning"
python matchsticks.py make nalanda --pack a10-pack.json   # an A10 pack
python matchsticks.py make examples/demo --pack examples/demo/pack.json --mock --draft
```

`make` runs the full pipeline — story → images → voice → captions →
audio → render → upload pack → report. If it fails midway, running it
again skips the steps already done (resume). `--dry-run` only shows the
plan. `--mock` is an offline demo: placeholder image/voice, not real
narration.

The captions step needs no manual work: it generates exact word timing
(`WORDS.tsv`) from `VO.wav` with faster-whisper when that is installed,
and the live caption word follows that timing in the render. Rendering
directly (`render`/`reel`) does the same check first, and regenerates
the timing if the voiceover changed. Scenes longer than 6 seconds are
auto-split into sub-scenes at render (same image, fresh camera move) so
one still never sits frozen; `qc` flags long scenes with the split it
will make.

### Optional local models

For local Whisper caption timing, Kokoro voice, or GPU image generation:

```bash
pip install -r requirements-local.txt
```

faster-whisper is optional to install (it downloads a model), but when
present its use is automatic and mandatory — there is no manual ingest
step to forget. Without it the engine still runs, but captions fall back
to scene-timing estimates and `doctor`, `captions`, `qc` and the render
report all warn loudly that sync can drift from the voice.

## Commands

| Command | What it does |
|---|---|
| `doctor` | setup check, what is missing + the fix |
| `make <slug>` | one-command full pipeline, with resume |
| `batch <slug>…` | queue, one after another |
| `story / generate / voice / ingest` | individual steps |
| `images <slug>` | image order check, reports missing images first |
| `sound <slug>` | scene-mood BGM + SFX + voice ducking → `mix.wav` |
| `captions <slug>` | caption sync report |
| `qc <slug>` | quality check — black frames, empty scenes, timing |
| `render <slug> [--preset long\|short] [--draft] [--fast]` | MP4 render |
| `reel <slug> --title "…"` | reel layout v2 (1080×1920): title top, blur-fit image middle, live caption bottom |
| `upload <slug>` | title/description/chapters/SRT pack |
| `report <slug>` | report file back for A10 |
| `style <slug> --font … --caption … --camera …` | lock your own style |

## Audio

BGM is generated from each scene's mood (horror/mystery/triumph/calm/tension),
SFX attach to the scene's words (rain, sword, door…), the music ducks
under the narration, there is a hook sound in the first 2 seconds, and
the final mix is normalized to YouTube loudness (~-14 LUFS, RMS approx).
The report lands in `audio_qc.json`. All BGM/SFX is generated in code —
no samples, nothing that can draw a copyright claim.

## With A10

ASHOKA-10 provides the topic/script/thumbnail ideas, Matchsticks makes
the video. Both also run standalone. They connect through a versioned
pack format (`matchsticks-pack` v1 — script, scene list, image prompts,
style): `make <slug> --pack pack.json`. A version mismatch gives a clear
error; a wrong video is never made silently. After rendering,
`matchsticks_report.json` comes back for A10 to read.
Example: [examples/demo/pack.json](examples/demo/pack.json).

## Tests

```bash
python -m unittest discover -s tests -v
```

## License

MIT — [LICENSE](LICENSE).

## Production fixes (v1.3.0)

Learned from the next production renders (caption drift, frozen
8–11s scenes, ~19 minutes for 18,659 frames):

- **Caption sync is automatic:** the pipeline and renderer generate
  `WORDS.tsv` word timing from `VO.wav` via faster-whisper with no
  manual step, regenerate it when the voiceover is newer, and light the
  live word from that exact timing. Scene-timing estimates are fallback
  only, with a loud `CAPTION SYNC FALLBACK` warning in `doctor`,
  `captions`, `qc` and the render report.
- **Reel layout v2:** `reel <slug> --title "…"` renders 1080×1920 with
  the hook title on top, the scene image filling the middle (contain-fit
  over a blurred background, nothing cropped), and live captions at the
  bottom.
- **Scene cap:** scenes over 6s are flagged by `qc` with a split
  suggestion and auto-split at render where safe (enough narration
  text), reusing the image with a fresh camera move per sub-scene; cut
  times snap to spoken-word starts when word timing exists.
- **Render speed:** scene images are no longer upscaled just to be
  downscaled again (one resample from the source — faster and sharper),
  upcoming zoom-step frames are prefetched on worker threads while the
  main thread feeds ffmpeg, captions composite only the bottom strip
  over cached frame bytes, and the crossfade no longer copies a frame
  it throws away. Same resolution, fps, encoder and LANCZOS quality.
  Measured interleaved A/B on the same 240-frame 1920×1080 render with
  production images (2 runs each, CPU-throttled test VM, so treat the
  ratio as the result, not the absolutes): v1.2.0 averaged 176 ms/frame,
  v1.3.0 averaged 99 ms/frame — about 1.8× faster. Projected (not
  measured) onto the 18,659-frame production render, ~19 minutes
  becomes roughly 11 minutes on comparable hardware.

## Production fixes (v1.2.0)

Learned from the first full 12-minute production render:

- **Captions:** Anton font, white words with the live spoken word in yellow
  (#FFD02A), phrase by phrase, **no black bar**.
- **Audio sync:** narration silence is no longer trimmed by default, and the
  renderer no longer uses ffmpeg `-shortest` — both were shifting sync and
  cutting the ending.
- **Transitions:** gentle camera moves (zoom range capped at 0.10) and a
  0.45s crossfade on every sub-scene cut, so shots melt instead of jumping.
- **Render speed:** scene images are resized once, the camera zoom is
  quantised to 0.25% steps with the base frame cached between steps, and
  caption overlays are cached. On the test machine (1920x1080, 24fps,
  deliberately noisy test images) long scenes went from ~120ms/frame to
  ~43ms/frame at default quality. `render <slug> --fast` trades a little
  sharpness (bilinear resize, 0.5% zoom steps, superfast encoder) for
  ~32ms/frame. Your machine and flatter illustration images will differ;
  the first production render's ~44 minutes for 17,386 frames projects to
  roughly 13 minutes at default quality on the same class of machine.
- **Thumbnail:** never cut from a video frame. `qc` and `upload` warn
  clearly when `exports/thumbnail.jpg` is missing and print the prompt to
  generate it separately (1280x720).
- **Pack import:** A10 packs import directly, including legacy A10
  schema-2.0 packs (`format: "long"`), which are translated on import.
