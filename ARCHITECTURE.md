# Matchsticks architecture

One file, one job. This map says how a video flows through the code,
which file owns what, where a new thing belongs, and where to look
first when something breaks.

## The flow

```text
python matchsticks.py            (menu: choose by number, no commands)
python matchsticks.py <command>  (advanced flags, same engines)
        |
        v
matchsticks.py        front door: menu / command dispatch, error line
scripts/wizard.py     the menu questions -> a plan dict -> render_plan()
        |
        +-- Shorts --> scripts/shorts_builder.py   build_short_video()
        +-- Manga  --> scripts/manga_reel.py       build_manga_reel()
        +-- Long   --> scripts/pipeline.py         make() / batch()
        |                   |
        |                   v
        |              scripts/simple_render.py    image + code motion -> mp4
        +-- card   --> scripts/hyperframes_cards.py (optional, needs Node)
```

Every engine reads a **project folder** (found by
`scripts/project_resolver.py`: a slug in `long_videos/` or `shorts/`,
or a direct path) and writes the finished video into its `exports/`.
Motion comes only from image + code camera — never video-clip scenes.
FFmpeg does the final encode everywhere.

Settings follow one pattern in both vertical engines: **defaults <-
project `style.json` section <- CLI flags / menu choices**, validated
in one place, and a wrong value fails with an error that names the
setting. No format is preset for the creator; defaults only make the
code run before anything is chosen.

## File map

### Front door

| File | One job |
|---|---|
| `matchsticks.py` | Menu/command dispatch; turns any engine error into one `[ERROR] ...` line, exit 1 |
| `scripts/wizard.py` | Choose-by-number menu: questions, format presets, Custom choices, then renders the plan |
| `scripts/project_resolver.py` | Slug or path -> project folder |
| `scripts/project_tools.py` | Doctor (setup check), image order, caption sync, QC, style save, upload pack, A10 pack import |
| `install.sh` / `install.ps1` / `install.bat` | One-command install/update into a local `.venv` |

### Shorts / reel engine (1080x1920)

| File | One job |
|---|---|
| `scripts/shorts_builder.py` | Front door + render loop: `build_short_video()`, CLI `main()`. Re-exports every old name |
| `scripts/reel_settings.py` | Layout zones, defaults, validation, `--flag` parsing (`style.json` `"reel"`) |
| `scripts/reel_frame.py` | Draw one frame: badge/title header, scene box with gentle zoom, blur-fit panel, live caption |
| `scripts/shorts_scenes.py` | Project input: slice `mix.wav`, read `SHOTS.tsv`, match scenes from `edl.json` / `SCENES.tsv` |
| `scripts/caption_renderer.py` | Caption engine + font resolving, shared by shorts and long |
| `scripts/retention.py` | Retention research settings (`style.json` `"retention"`): hook timeline, intro window, caption chunks, scene hold caps, end hook, comment prompt, thumbnail defaults + validators |
| `scripts/word_timing.py` | Exact word timing (`WORDS.tsv`): faster-whisper `small`/`hi`/script-prompt recipe, Roman script words mapped scene by scene, settings in style.json `"whisper"` (enabled/model/language/align); optional WhisperX forced alignment (permissive aligners only, opt-in download) |

### Manga reel engine (1080x1920, see `docs/MANGA-REEL.md`)

| File | One job |
|---|---|
| `scripts/manga_reel.py` | Front door + render loop: `build_manga_reel()`, find project assets. Re-exports every old name |
| `scripts/manga_settings.py` | Canvas constants, defaults, validation, `--flag` parsing (`style.json` `"manga"`) |
| `scripts/manga_layout.py` | `lines.txt` parsing, panel captions, word timing, page panel plan (rectangles, never square) |
| `scripts/manga_pages.py` | Draw the cream pages: panel fill/focus, in-panel captions, header and end band |
| `scripts/manga_audio.py` | Voice slots + quiet mix: ducked BGM, rain, whoosh, shimmer |
| `scripts/manga_render.py` | Frame helpers: dimmed background, panel sprite, pop scale, title/teaser rules |

`manga_reel.py` and `shorts_builder.py` are **re-export doors**: the
implementation moved into the one-job modules above, but every name
the old single files had is still importable from them, so old code,
the menu and the CLI work unchanged. New code should import from the
one-job module; the doors exist for compatibility.

### Long video pipeline

| File | One job |
|---|---|
| `scripts/pipeline.py` | One-command `make` + `batch` queue, with resume |
| `scripts/simple_render.py` | The long renderer: scenes + word timing + audio -> mp4, code camera motion |
| `scripts/scene_timing.py` | Scene duration cap and safe auto-splitting |
| `scripts/story_engine.py` | Script beats + image prompts from a topic |
| `scripts/script_director.py` | Raw script -> timed beats |
| `scripts/image_engine.py` | Scene images (free/local/web providers) |
| `scripts/voice_director.py` | Voice synthesis / ingestion (Kokoro, Edge-TTS, your own VO) |
| `scripts/audio_engine.py` | Scene-mood BGM + SFX + ducking -> `mix.wav` |
| `scripts/sound_director.py` | EDL-driven sound/SFX direction |
| `scripts/state_manager.py` | Resumable pipeline state (hashes, atomic writes) |
| `scripts/hardware.py` | GPU/CPU tier detection |

### Optional and specialist tools

| File | One job |
|---|---|
| `scripts/hyperframes_cards.py` | Optional HyperFrames title/counter cards (HeyGen's Apache-2.0 framework, needs Node 22.19+). Matchsticks works fully without it; nothing else imports it except the `card` command and doctor |
| `scripts/edl_planner.py`, `scripts/compositor.py`, `scripts/run_all.py` | Deterministic EDL edit layer (planner -> compositor), alternative to `simple_render` |
| `scripts/broll_planner.py`, `scripts/check_similarity.py`, `scripts/audit_motion.py` | B-roll approval gate, effects-similarity check, motion audit |
| `scripts/depth_parallax.py`, `scripts/parallax_compositor.py` | Depth-layer parallax |
| `scripts/cutout.py`, `scripts/key.py`, `scripts/mascot.py`, `scripts/pictures.py` | Element cut-outs, chroma key, mascot poses, Flow pictures |
| `scripts/qc_player_builder.py` | Standalone HTML QC review player |
| `scripts/test_step*.py`, `scripts/test_30s_render.py` | Older step-verification scripts (not the test suite) |
| `tests/` | The real suite: `python -m unittest discover -s tests` |

## Where does a new thing go?

- **New reel/manga look option** -> add the key + default + validation
  in `reel_settings.py` / `manga_settings.py`, the flag in the same
  file's flag parser and help text, use it in `reel_frame.py` /
  `manga_pages.py` / `manga_render.py`, and offer it in the menu's
  Custom flow in `wizard.py`. Never hard-code a look in the render loop.
- **New menu choice or format preset** -> `wizard.py` only; presets are
  just settings dicts handed to the same engines.
- **New command** -> dispatch in `matchsticks.py`, work in the owning
  engine module, one line in the `commands` menu text.
- **Caption/font change** -> `caption_renderer.py` (shorts + long) or
  the caption code in `manga_render.py`/`manga_reel.py` (manga).
- **Audio change** -> `manga_audio.py` (manga), `audio_engine.py`
  (long `mix.wav`), `shorts_scenes.py` `slice_audio` (shorts slice).
- **A new engine/mode** -> its own module with the same settings
  pattern, a door function the menu and CLI both call, tests in
  `tests/`. Do not grow `matchsticks.py` beyond dispatch.

## Something broke — open this first

| Symptom | Open |
|---|---|
| `[ERROR] ... setting ...` | `reel_settings.py` / `manga_settings.py` — the message names the setting and expected shape |
| Project not found / wrong folder | `project_resolver.py`; check `long_videos/` vs `shorts/` |
| Reel frame looks wrong (badge, title, crop, zoom) | `reel_frame.py`; defaults in `reel_settings.py` |
| Short scenes missing/wrong order | `shorts_scenes.py` `match_scenes` (edl.json first, then SCENES.tsv) |
| Manga panel square, clipped or misplaced | `manga_layout.py` `plan_pages`; drawing in `manga_pages.py` |
| Manga caption cut mid-thought / word timing off | `manga_layout.py` `panel_caption` / `word_timings` |
| Manga audio loud, ducking or whoosh wrong | `manga_audio.py` `build_mix`; gains are settings |
| Captions drift from voice | `word_timing.py`, then `project_tools.py` caption-sync check (`captions <slug>`) |
| Menu asks wrong / renders wrong plan | `wizard.py` (`run_wizard` builds the plan, `render_plan` runs it) |
| Long render slow or wrong motion | `simple_render.py`; scene lengths in `scene_timing.py` |
| Setup/deps missing | `python matchsticks.py doctor` (`project_tools.py`) |
| Card command fails | `hyperframes_cards.py` — optional; check Node, the rest works without it |

## Rules that keep this shape

- One file, one job; if a file needs a second job, split it and keep a
  re-export door so old imports survive.
- Creator-facing looks are settings, never constants buried in a
  render loop; validation errors name the setting.
- Optional stays optional: HyperFrames, faster-whisper and local
  models must never become required to install or render.
- Tests before/after any split or behaviour change:
  `python -m unittest discover -s tests` must not lose a single test.
