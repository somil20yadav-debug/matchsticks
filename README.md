# Matchsticks 🎬

**From script to documentary video, on your own computer — no paid API.**
Created & developed by [Somil Yadav](https://github.com/somil20yadav-debug).

![Version](https://img.shields.io/badge/version-1.3.0-blue)
![Tests](https://img.shields.io/badge/tests-93%20passing-brightgreen)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Licence](https://img.shields.io/badge/licence-MIT-green)

## Install in one line

**Linux / macOS:**

```bash
curl -fsSL https://raw.githubusercontent.com/somil20yadav-debug/matchsticks/main/install.sh | bash
```

**Windows (PowerShell):**

```powershell
irm https://raw.githubusercontent.com/somil20yadav-debug/matchsticks/main/install.ps1 | iex
```

That clones the repo, creates a local `.venv`, installs the base
requirements into it, and runs the doctor check. Nothing is installed
globally. Needs Git, Python 3.10+, and FFmpeg for rendering
(`winget install Gyan.FFmpeg` / `brew install ffmpeg` / `apt install ffmpeg`
— doctor tells you if it is missing). **To update later, run the same
line again** — it pulls the latest code and reinstalls. Prefer not to
pipe a script? Clone the repo and run `./install.sh` (or `install.bat`
on Windows) instead; `install.sh --dry-run` shows every step first.

![Matchsticks commands: every command on one screen](assets/demo.svg)

*Real output of `python matchsticks.py commands` (advanced).*

![A real frame from a Matchsticks production render, with live word-by-word captions](assets/demo-frame.svg)

*An actual frame from a production render for
[ECHOES UNSEALED](https://www.youtube.com/@EchoesUnsealedOfficial) —
scene image, camera move, and the live caption word lit in yellow.*

## Quick start — the menu

One command installs it (above). After that you write no commands:
open the menu and choose by number.

```bash
cd matchsticks
.venv/bin/python matchsticks.py
```

```text
MATCHSTICKS - choose by number, no commands to write.
What do you want to make?
1. Shorts video
2. Long video
3. Manga reel
> 1
Which project should I use?
1. examples/demo
...
Choose a format:
1. Black stage - badge and big title on top, full scene in the middle, live caption below
2. Clean reel - title on top, blur-fit scene in the middle, live caption below, no badge
3. Bold caption - black stage with bigger captions and a stronger camera move
4. Custom - I choose every part myself
> 1
How many seconds? (0 = the full video)
> 37
```

One question at a time, in English: what to make (Shorts / Long /
Manga), then the formats inside that choice, then how long (seconds
for Shorts and Manga, minutes for Long — you decide), then colour,
title and hook. No format is fixed for you: every format is a
starting point, and Custom changes any part of it. The menu fills in
the same settings the advanced flags below use, and renders for real.

On Windows use `.venv\Scripts\python.exe matchsticks.py` instead.
`python matchsticks.py doctor` checks your setup; the offline demo
render is `python matchsticks.py make examples/demo --pack
examples/demo/pack.json --mock --draft` (placeholder image/voice, not
real narration).

Matchsticks is a local Python video engine: it cuts a script into scene
beats, places images, adds voiceover, word-by-word caption timing,
scene-mood BGM/SFX, camera movement, and renders the final MP4 — a long
1080p video and a vertical Short, from the same project. Its companion
[Ashoka-10 (A10)](https://github.com/somil20yadav-debug/ashoka-10-engine)
provides the topics, scripts and production packs.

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

## Getting started (manual install)

```bash
git clone https://github.com/somil20yadav-debug/matchsticks.git
cd matchsticks
pip install -r requirements.txt
python matchsticks.py doctor        # what is present, what is missing, the fix
python matchsticks.py               # the menu: choose by number
python matchsticks.py commands      # advanced: every command, one screen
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

faster-whisper is optional to install (the default `small` model is a
~484 MB download on first use), but when present its use is automatic
and mandatory — there is no manual ingest
step to forget. Without it the engine still runs, but captions fall back
to scene-timing estimates and `doctor`, `captions`, `qc` and the render
report all warn loudly that sync can drift from the voice.

## Commands (advanced)

The menu above is the normal way in. These commands and flags are
for advanced use and scripts; the menu sets the same settings.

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
| `manga <slug> --title "…" [--part 4]` | manga reel (1080×1920): cream comic pages, wide+tall rectangle panels (never square), one panel pops large at a time, live caption bottom — see [docs/MANGA-REEL.md](docs/MANGA-REEL.md) |
| `card title --text "…" [--subtitle "…"] [--vertical]` | optional HyperFrames title/hero/post-credit card (5–10s) |
| `card counter --label YEAR --from 1 --to 15` | optional HyperFrames corner counter (year/money/day) |
| `upload <slug>` | title/description/chapters/SRT pack |
| `report <slug>` | report file back for A10 |
| `style <slug> --font … --caption … --camera …` | lock your own style |

## Reel format settings — make it yours (advanced flags)

The reel look is not one fixed format. Badge, title, captions, motion
and background are all settings; the defaults are the format shown in
the demo above, so with nothing changed the output is exactly that.
Change any of it per render with flags, or per project in `style.json`
under `"reel"` (flags win over `style.json`):

| Setting | Flag | `style.json` key | Default |
|---|---|---|---|
| Badge text | `--badge "@you"` | `badge_text` | `@echoes.unsealed` |
| Badge size / colour / off | `--badge-size 48` `--badge-colour "#58a6ff"` `--no-badge` | `badge_size` `badge_colour` `badge_on` | 48px, blue, on |
| Title size | `--title-size 72` | `title_size` | auto-fit (biggest that fits) |
| Title colour / off | `--title-colour "#ffffff"` `--no-title` | `title_colour` `title_on` | white, on |
| Caption size | `--caption-size 58` | `caption_size` | 58 (black) / 64 (reel) |
| Caption colours | `--caption-colour "#ffffff"` `--caption-active-colour "#FFD02A"` | `caption_colour` `caption_active_colour` | white, live word yellow |
| Motion | `--no-motion` `--motion-zoom 0.07` `--motion-speed 1.0` | `motion_on` `motion_zoom` `motion_speed` | gentle zoom, never crops |
| Background | `--background "#000000"` | `background_colour` | black / dark reel background |

```bash
# Your own badge, no title, static scene, dark blue background
python matchsticks.py reel my-video --title "Hook" --badge "@you" \
    --badge-colour "#FFD02A" --no-title --no-motion --background "#0a1128"

# Same look every time: put it in the project's style.json
# {"reel": {"badge_text": "@you", "badge_colour": "#FFD02A",
#           "motion_on": false, "background_colour": "#0a1128"}}
python matchsticks.py reel my-video --title "Hook" --mode black
```

## Manga reel mode

Comic-page reels: portrait cream pages mixing wide and tall rectangle
panels (never square — squares clip at the frame edge), the title band on
the first page only, one panel popping large at a time over the dimmed
page, live caption along the bottom, and quiet premium audio: your own
licensed BGM ducked under the voice, optional light rain, soft whoosh
only. Matchsticks ships no music — bring your own track and credit it
wherever its licence requires.

```bash
# my-story/ holds frames/scene-01.webp…, lines.txt, lines/line01.mp3…
python matchsticks.py manga my-story --title "THREAD" --part 4 \
    --bgm heartbreaking.mp3 --rain rain.ogg --shimmer-at 3,7
```

Like the reel format, every part of the manga format is a setting —
page colour, margin/gutter, panel border, header and end band on/off and
text, caption colours/size, accent line colour, title on every frame or
first page only, per-scene crop focus/zoom and panel caption text,
reaction holds, an optional hook teaser flash, pop speed,
BGM/rain/whoosh levels, encode quality — changeable per render with
flags or per project in `style.json` under `"manga"`. There is no preset
format — you set your own; the built-in values are only neutral starting
points. Full guide and setting list:
[docs/MANGA-REEL.md](docs/MANGA-REEL.md).

## Audio

BGM is generated from each scene's mood (horror/mystery/triumph/calm/tension),
SFX attach to the scene's words (rain, sword, door…), the music ducks
under the narration, there is a hook sound in the first 2 seconds, and
the final mix is normalized to YouTube loudness (~-14 LUFS, RMS approx).
The report lands in `audio_qc.json`. All BGM/SFX is generated in code —
no samples, nothing that can draw a copyright claim.

## Optional: HyperFrames cards

Short animated cards — title, hero-name reveal, post-credit, reel hook,
corner counter (year/money/day) — can be rendered with
[HyperFrames](https://hyperframes.heygen.com), **HeyGen's open-source
framework (Apache License 2.0)**. It is their work, not Matchsticks';
Matchsticks only writes the composition HTML and calls their CLI.
Local render is free: no account, API key, or watermark.

```bash
python matchsticks.py card title --text "FIVE EMBERS" --subtitle "Part 1 — Ohmi" --kicker "Echoes Unsealed"
python matchsticks.py card counter --label YEAR --from 1 --to 15 --caption "15 SAAL. EK HI CELL."
python matchsticks.py card title --text "…" --html-only   # write the HTML, render later
```

![A real HyperFrames title card rendered by the card command](assets/hyperframes-title-card.svg)

*Actual frame from `card title` above (5s, 1920×1080).*

Honest limits: this is **optional** — without Node.js, Matchsticks
renders full videos exactly as before, and `doctor` reports the card
row as missing without failing. Rendering a card needs Node.js 22.19+,
npx, and FFmpeg; the first render downloads the pinned CLI
(`hyperframes@0.10.60`) via npx, so it needs network once. It is slow
(frame-by-frame in a browser): measured here, a 5-second 1920×1080
title card took ~45 seconds, and a 6-second vertical counter card
took far longer on the same small VM. That is why cards are capped at 10 seconds — never
render a full video this way; the normal `render`/`reel` path exists
for that. The composition folder is saved next to the MP4
(`title-card-hyperframes/index.html`) and is plain HTML/CSS you can
edit and re-render.

## With A10

ASHOKA-10 provides the topic/script/thumbnail ideas, Matchsticks makes
the video. Both also run standalone. They connect through a versioned
pack format (`matchsticks-pack` v1 — script, scene list, image prompts,
style): `make <slug> --pack pack.json`. A version mismatch gives a clear
error; a wrong video is never made silently. After rendering,
`matchsticks_report.json` comes back for A10 to read.
Example: [examples/demo/pack.json](examples/demo/pack.json).

## How it works

[ARCHITECTURE.md](ARCHITECTURE.md) is the map: how a video flows
through the code, which file owns what, where a new setting or menu
choice belongs, and where to look first when something breaks.

## Retention settings — research defaults, your format

Measured retention research (Manus, 29 Dec 2026) ships as defaults you can change per project in `style.json` under `"retention"`: a 0-3s hook contract (proposition by 0.5s, first words by 1.0s, pattern break by 1.5s; under 60% viewed-vs-swiped rarely performs), a 30s long-video intro window with no brand animation, caption chunks of 2-5 words on lines up to 38 characters, scene hold caps (reel 4s, long 8s, manga 6s), an end-hook hold with a required next-episode ID for series, one A/B comment prompt (pinned at upload, on screen at most 2.5s), and thumbnail defaults (at least 1280x720, subject about a third of the frame, 8:1 contrast). QC warns when the first line is a greeting instead of the hook.

Caption sync: the proven recipe runs by default — faster-whisper `small` (CPU int8, ~484 MB model download once), `language="hi"`, the TTS script passed as the spelling prompt, and the heard word times mapped scene by scene onto the script's Roman words in `WORDS.tsv`, so captions show the script text lighting up on the voice. Per project in `style.json` under `"whisper"` you can change it: `{"enabled": true, "model": "small", "language": "hi", "align": false}` (`language: ""` auto-detects; turning `enabled` off or any transcription failure falls back to scene timing with a loud `CAPTION SYNC` warning, never silently). WhisperX forced alignment (`align`) is optional and off by default — it downloads aligner models, so it only runs when explicitly requested, and only permissive-licence aligners are used (`ai4bharat/indicwav2vec-hindi` Apache-2.0, `WAV2VEC2_ASR_BASE_960H` MIT); CC-BY-NC defaults and pyannote diarization are never used. Romanised Hinglish alignment quality is reported honestly as `fallback`.

## Tests — 102 passing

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
