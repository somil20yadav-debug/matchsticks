"""Matchsticks — local documentary & Shorts video engine (no paid API needed).

Start here:  python matchsticks.py          (menu - choose by number)
Advanced:    python matchsticks.py make <slug> --topic "..."
             python matchsticks.py make <slug> --pack a10-pack.json
             python matchsticks.py doctor
             python matchsticks.py commands  (every command, one screen)
"""
import json, os, subprocess, sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPTS_DIR = os.path.join(BASE_DIR, "scripts")
sys.path.insert(0, SCRIPTS_DIR)
VERSION = "1.3.0"


def print_menu():
    print(f"""
======================================================================
        MATCHSTICKS v{VERSION} — LOCAL VIDEO ENGINE (no paid API)
======================================================================
  START HERE
    (no command) / menu    interactive menu: Shorts / Long / Manga,
                               choose a format, time, colour, title, hook
                               by number - no commands to write
    doctor                 setup check: what is present, what is missing, the fix
    make <slug> --topic "…"   one command: story-image-voice-caption-
                               audio-render-upload pack (with resume)
    make <slug> --pack pack.json   load an A10 pack directly
    make <slug> --mock --draft     offline demo (placeholder image/voice)
    batch <slug1> <slug2>  queue, one after another

  INDIVIDUAL STEPS (if you want them)
    story <slug> --topic "…"   scene beats + image prompts
    generate <slug> [--provider web|gemini|local|mock]
    voice <slug> [--engine edge|kokoro|eleven]
    ingest <slug>          word timing for your own VO.wav (Whisper;
                               make/render also generate it automatically)
    images <slug>          image order check (s01.jpg, two-image s01b.jpg)
    sound <slug>           scene-mood BGM + SFX + ducking -> mix.wav
    captions <slug>        caption sync report (exact vs scene-estimate)
    qc <slug>              quality check (black frames, empty scenes)
    render <slug> [--preset long|short] [--draft] [--fast]
    short <slug>           vertical Short render
    reel <slug> --title "…"  reel layout v2: title top, image middle,
                               live caption bottom (1080x1920)
                               format is yours: --badge "@you" --badge-size 48
                               --badge-colour "#58a6ff" --no-badge --title-size 72
                               --title-colour "#fff" --no-title --caption-size 58
                               --caption-colour "#fff" --caption-active-colour "#FFD02A"
                               --no-motion --motion-zoom 0.07 --motion-speed 1.0
                               --background "#000000" --mode reel|black
                               (or per project in style.json under "reel")
    manga <slug|folder> --title "…" [--part 4] [--bgm track.mp3]
                               manga reel: cream comic pages, wide+tall
                               rectangle panels (never square), one panel
                               pops large at a time, live caption bottom
                               (1080x1920; docs/MANGA-REEL.md)
                               --rain rain.ogg --shimmer-at 3,7 --crf 15
                               --no-caption --no-tbc --out reel.mp4
                               --accent-colour "#D4AF37" --title-first-page-only
                               --focus "11:0.5,0.4,0.8" --hold "11:1.5"
                               --hook-teaser-scene 11 --hook-teaser-seconds 1.2
                               (or per project in style.json under "manga")
    card title --text "…" [--subtitle "…"] [--vertical] [--out card.mp4]
                           optional HyperFrames title/hero/post-credit card (5-10s)
    card counter --label YEAR --from 1 --to 15 [--caption "…"] [--out card.mp4]
                           optional HyperFrames corner counter (year/money/day)
    upload <slug>          title/description/chapters/SRT pack
    report <slug>          report file back for A10
    style <slug> --font anton --caption minimal --camera slow-zoom-in

  Motion comes only from image + code: camera movement by default,
  a two-image (before/after) change where motion is needed. No video-clip scenes.
======================================================================
""")


def _opt(args, name, default=None):
    if name in args and args.index(name) + 1 < len(args):
        return args[args.index(name) + 1]
    return default


def _card(args):
    """Optional HyperFrames card clip (title/counter). See
    scripts/hyperframes_cards.py — HeyGen's Apache-2.0 framework,
    used only for 5-10s cards; Matchsticks works without Node."""
    import hyperframes_cards as hf
    kind = args[0].lower() if args else ""
    rest = args[1:]
    vertical = "--vertical" in rest or kind == "counter"
    width, height = (1080, 1920) if vertical else (1920, 1080)
    duration = float(_opt(rest, "--duration", 6 if kind == "counter" else 5))
    if kind == "title":
        text = _opt(rest, "--text")
        if not text:
            print('Usage: card title --text "…" [--subtitle "…"] [--kicker "…"] '
                  '[--vertical] [--duration 5] [--out card.mp4] [--html-only]')
            return 1
        page = hf.title_card_html(text, subtitle=_opt(rest, "--subtitle", ""),
                                  kicker=_opt(rest, "--kicker", ""),
                                  duration=duration, width=width, height=height)
        name = "title-card"
    elif kind == "counter":
        page = hf.counter_card_html(
            _opt(rest, "--label", "YEAR"), int(_opt(rest, "--from", 1)),
            int(_opt(rest, "--to", 15)), caption=_opt(rest, "--caption", ""),
            prefix=_opt(rest, "--prefix", ""), suffix=_opt(rest, "--suffix", ""),
            duration=duration, width=width, height=height)
        name = "counter-card"
    else:
        print("Usage: card title|counter …   (see `menu`)")
        return 1
    out = _opt(rest, "--out", os.path.join("exports", f"{name}.mp4"))
    project = _opt(rest, "--project",
                   os.path.join(os.path.dirname(os.path.abspath(out)) or ".",
                                f"{name}-hyperframes"))
    hf.write_composition(project, page, name=name)
    print(f"Composition written: {project} (index.html — edit it freely)")
    if "--html-only" in rest:
        print("HTML only. Render later with:")
        print(f"  npx --yes {hf.HYPERFRAMES_CLI} render {project} -o {out}")
        return 0
    try:
        report = hf.render_composition(project, out)
    except hf.HyperFramesUnavailable as e:
        print(f"[card] {e}")
        print("[card] The composition is saved; render it on a machine with Node 22.19+.")
        return 1
    print(json.dumps(report, indent=2))
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("menu", "wizard", "start"):
        # The menu is the front door: choose by number, write no command.
        import wizard
        try:
            wizard.run_wizard()
        except (EOFError, KeyboardInterrupt):
            print("\nBye - nothing was made.")
        return 0
    if argv[0] in ("help", "commands", "-h", "--help"):
        print_menu(); return 0
    if argv[0] in ("--version", "version"):
        print(VERSION); return 0
    action, args = argv[0].lower(), argv[1:]

    # doctor/card first: both must work even when heavy deps are missing
    # (doctor's whole job is reporting that; card needs only Node).
    if action == "card":
        return _card(args)
    if action == "doctor":
        import project_tools
        return project_tools.doctor()

    import pipeline, project_tools, audio_engine, simple_render
    from project_resolver import resolve_project_dir
    if action == "batch":
        slugs = [a for a in args if not a.startswith("--")]
        if not slugs:
            print("Usage: batch <slug1> <slug2> [--mock] [--draft]"); return 1
        res = pipeline.batch(slugs, mock="--mock" in args, draft="--draft" in args)
        return 0 if all(v["ok"] for v in res.values()) else 1
    if not args:
        print_menu(); return 1
    slug, rest = args[0], args[1:]
    project_dir = resolve_project_dir(slug)

    if action == "make":
        pipeline.make(slug, topic=_opt(rest, "--topic"), script_file=_opt(rest, "--script"),
                      pack=_opt(rest, "--pack"), mock="--mock" in rest,
                      draft="--draft" in rest, preset=_opt(rest, "--preset", "long"),
                      engine=_opt(rest, "--engine", "edge"),
                      dry_run="--dry-run" in rest, force="--force" in rest)
    elif action == "pack":
        print(json.dumps(project_tools.import_pack(rest[0], project_dir), indent=2))
    elif action == "images":
        scenes = project_tools.read_scenes(project_dir)
        print(json.dumps(project_tools.image_order_check(project_dir, len(scenes)), indent=2))
    elif action == "captions":
        print(json.dumps(project_tools.caption_sync_check(project_dir), indent=2))
    elif action == "qc":
        print(json.dumps(project_tools.quality_check(project_dir), indent=2))
    elif action == "sound":
        scenes = project_tools.read_scenes(project_dir)
        report = audio_engine.build_mix(os.path.join(project_dir, "VO.wav"), scenes,
                                        os.path.join(project_dir, "mix.wav"))
        audio_engine.write_qc(project_dir, report)
        print(json.dumps(report, indent=2))
    elif action == "reel":
        import shorts_builder
        print(shorts_builder.build_short_video(
            slug, start_t=float(_opt(rest, "--start", 0.0)),
            duration=float(_opt(rest, "--duration", 0) or 0) or None,
            short_name=_opt(rest, "--name", f"{slug}_reel_9x16"),
            mode=_opt(rest, "--mode", "reel"),
            hook_title=_opt(rest, "--title"),
            reel_settings=shorts_builder.parse_reel_flags(rest)))
    elif action == "manga":
        import manga_reel
        overrides, extras = manga_reel.parse_manga_flags(rest)
        print(json.dumps(manga_reel.build_manga_reel(
            project_dir, settings=overrides, bgm=extras["bgm"],
            rain=extras["rain"], shimmer_at=extras["shimmer_at"],
            out=extras["out"]), indent=2, default=str))
    elif action in ("render", "short"):
        scenes = project_tools.read_scenes(project_dir)
        preset = "short" if action == "short" else _opt(rest, "--preset", "long")
        print(simple_render.render(project_dir, scenes, preset=preset,
                                   draft="--draft" in rest,
                                   quality="fast" if "--fast" in rest else "high",
                                   style=project_tools.load_style(project_dir)))
    elif action == "upload":
        print(json.dumps(project_tools.upload_pack(project_dir, _opt(rest, "--title")), indent=2))
    elif action == "report":
        path, report = project_tools.write_report(project_dir)
        print(path); print(json.dumps(report, indent=2))
    elif action == "style":
        print(json.dumps(project_tools.save_style(
            project_dir, font=_opt(rest, "--font"), caption_style=_opt(rest, "--caption"),
            camera=_opt(rest, "--camera"), accent=_opt(rest, "--accent"),
            preset=_opt(rest, "--preset")), indent=2))
    elif action in ("story", "generate", "voice", "ingest"):
        script = {"story": "story_engine.py", "generate": "image_engine.py",
                  "voice": "voice_director.py", "ingest": "voice_director.py"}[action]
        cmd = [sys.executable, os.path.join(SCRIPTS_DIR, script), slug]
        if action == "voice":
            cmd.append("--synthesize")
        if action == "ingest":
            cmd.append("--ingest")
        return subprocess.run(cmd + rest).returncode
    elif action == "init":
        for d in ("img/clean", "exports"):
            os.makedirs(os.path.join(project_dir, d), exist_ok=True)
        print(f"[OK] {project_dir}")
    else:
        print(f"Unknown action: {action}")
        print_menu(); return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(f"[ERROR] {e}")
        sys.exit(1)
