# Manga reel mode

Vertical comic pages with one panel popping large at a time.

**There is no preset format.** Matchsticks gives you the manga-page
mechanics; the format is yours to set — page colour, margins, borders,
header, captions, motion and audio levels are all settings (below).
Nothing is pre-set to any one creator's look. The THREAD series is used
in the examples only as an example of one creator's choices.

## The mechanics

- **1080×1920, 30fps.** The manga pages are portrait too; a landscape page
  gets clipped at the frame edge.
- **Rectangle panels only — never square.** Each page mixes wide
  (full-width) and tall (half-width pair) panels on cream paper
  (`#F3EFE6`), 36px margin, 22px gutter, 6px black panel outline.
- The series title and part label sit in a black header band on the
  **first page only**. No header, footer or username on later pages.
- The last page can carry a black **TO BE CONTINUED** band, and the reel
  ends holding on that full page.
- Each panel gets a small white caption box with the punchy core of its
  line — whole sentences only, never a cut fragment ("YOU ARE NOT WEAK,
  BOY.", never "...BOY. YOU."). During the reel the active panel pops
  large over a darkened, blurred page; the rest of the page stays dim
  behind it. Panels never touch the frame edge, so nothing is clipped.
- Crop focus is yours per scene: point the crop at the face (`cx, cy`),
  zoom tighter, or pull back (`zoom` under 1) so a head that filled the
  frame fits again over a blurred backdrop.
- Hook and pacing are yours too: flash a strong frame first
  (`--hook-teaser-scene`), hold a reaction panel longer (`--hold`), and
  keep the series title on every frame or only while the first page
  shows (`--title-first-page-only`). None of this is preset — the teaser
  stays off until you pick a scene.
- A live caption runs along the bottom (Anton, white, spoken word
  yellow). Timing comes from the voice files: each line is silence-trimmed
  into its slot, emotional lines (ellipses, questions) breathe longer.
- Encode starts at high quality: libx264 preset slow, crf 15,
  profile high 4.2, maxrate 20M, yuv420p, AAC 256k.

## Project folder

```
my-story/
  frames/scene-01.webp ... scene-NN.webp   one image per scene (jpg/png ok)
  lines.txt                                character|line, one per scene
  lines/line01.mp3 ... lineNN.mp3          one voice file per line
```

`reel/lines.txt` and `reel/lines/` are recognised too, and scenes may
live in `scenes/` instead of `frames/`. Keep each character's voice the
same across the whole series, and write emotion into the lines
(`...` pauses, short fragments) — the timing follows the voice.

## Command

```bash
python matchsticks.py manga my-story --title "THREAD" --part 4 \
    --bgm heartbreaking.mp3 --rain rain.ogg --shimmer-at 3,7
```

Output lands in `<project>/exports/<project>_manga_9x16.mp4` plus a
cover image, unless `--out` says otherwise. `<slug>` resolves like the
other commands, or pass a folder path directly.

## Audio

Premium but quiet — no boom-doom:

- **BGM is yours.** Matchsticks ships no music files. Pass `--bgm` with a
  track you are licensed to use; it is levelled, ducked about 8.5dB under
  the voice, and swells back up in the pauses and the final hold.
  **Crediting the music is your responsibility** — put whatever the
  licence requires (for example a CC BY credit line) in your post
  caption/description.
- **Rain** (`--rain`) is an optional ambience bed, looped with a
  crossfade, softened and kept at about −40dB: a whisper, never loud.
- **SFX** are soft only: a page whoosh on each panel pop (−31dB) and an
  optional shimmer before chosen scenes (`--shimmer-at 3,7`, −33dB).
- With BGM or rain present the voice also gets a gentle polish
  (high-pass, presence EQ, light compression, a touch of room echo).
  Without them the reel still renders: voice plus the soft pop.

## Settings — make it yours

No format is preset. The values in the Default column are only neutral
starting values so the code can run before you set anything — they are
not a recommended look. Set your own format per render with flags, or
per project in `style.json` under `"manga"` (flags win over
`style.json`). Unknown or invalid settings fail with a clear error
instead of rendering the wrong thing.

| Setting | Flag | `style.json` key | Default |
|---|---|---|---|
| Series title / part | `--title "THREAD"` `--part 4` | `title` / `part` | folder name / hidden |
| Header band | `--no-header` | `header_on` | on |
| Page colour | `--page-colour "#F3EFE6"` | `page_colour` | cream |
| Margin / gutter | `--margin 36` `--gutter 22` | `margin` / `gutter` | 36 / 22 |
| Panel border | `--panel-border 6` `--panel-border-colour "#080808"` | `panel_border` / `panel_border_colour` | 6px black |
| In-panel captions | `--no-panel-captions` | `panel_captions_on` | on |
| End band | `--no-tbc` `--tbc-text "TO BE CONTINUED"` | `to_be_continued` / `to_be_continued_text` | on |
| Live caption | `--no-caption` `--caption-size 64` | `caption_on` / `caption_size` | on, 64 |
| Caption colours | `--caption-colour "#FFFFFF"` `--caption-active-colour "#FFD02A"` | `caption_colour` / `caption_active_colour` | white / yellow |
| Accent colour | `--accent-colour "#D4AF37"` | `accent_colour` | red |
| Title placement | `--title-first-page-only` | `title_every_frame` | every frame |
| Per-scene crop focus | `--focus "11:0.5,0.4,0.8;15:0.5,0.35"` | `scene_focus` `{"11": [0.5, 0.4, 0.8]}` | auto centre |
| Per-scene panel caption | — | `scene_captions` `{"15": "You are early."}` | auto, whole sentences |
| Reaction hold | `--hold "11:1.5,15:2"` | `scene_hold` `{"11": 1.5}` | none |
| Hook teaser | `--hook-teaser-scene 11` `--hook-teaser-seconds 1.2` | `hook_teaser_scene` / `hook_teaser_seconds` | off |
| Pop speed | `--pop-speed 1.0` | `pop_speed` | 1.0 |
| BGM level / duck | `--bgm-volume -24.5` `--bgm-duck 8.5` | `bgm_gain_db` / `bgm_duck_db` | −24.5dB / 8.5dB |
| Rain level | `--rain-volume -40` | `rain_gain_db` | −40dB |
| Whoosh / shimmer | `--whoosh-volume -31` `--no-whoosh` `--shimmer-volume -33` | `whoosh_gain_db` / `whoosh_on` / `shimmer_gain_db` | −31 / on / −33 |
| Line gap | `--pause 0.18` | `pause` | 0.18s |
| Encode | `--crf 15` `--maxrate 20M` `--audio-bitrate 256k` | `crf` / `maxrate` / `audio_bitrate` | 15 / 20M / 256k |

```bash
# Your own look: white paper, wider margins, no end band, faster pops
python matchsticks.py manga my-story --title "MY STORY" --part 1 \
    --page-colour "#FFFFFF" --margin 48 --no-tbc --pop-speed 1.4

# Hook, focus and pacing: gold accent, scene 11 flashes first and holds,
# its crop pulls back so the head fits, title only on the first page
python matchsticks.py manga my-story --title "MY STORY" --part 2 \
    --accent-colour "#D4AF37" --hook-teaser-scene 11 \
    --focus "11:0.5,0.4,0.8;15:0.5,0.35" --hold "11:1.5,15:2" \
    --title-first-page-only

# Same look every time: put it in the project's style.json
# {"manga": {"page_colour": "#FFFFFF", "margin": 48,
#            "to_be_continued": false, "pop_speed": 1.4}}
python matchsticks.py manga my-story --title "MY STORY" --part 1
```

Save your choices in `style.json` once and every part of your series
keeps your format; change them any time.
