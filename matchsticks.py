"""Matchsticks — local documentary & Shorts video engine (no paid API needed).

One command: python matchsticks.py make <slug> --topic "..."
             python matchsticks.py make <slug> --pack a10-pack.json
             python matchsticks.py doctor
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


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("menu", "help", "-h", "--help"):
        print_menu(); return 0
    if argv[0] in ("--version", "version"):
        print(VERSION); return 0
    action, args = argv[0].lower(), argv[1:]

    import pipeline, project_tools, audio_engine, simple_render
    from project_resolver import resolve_project_dir

    if action == "doctor":
        return project_tools.doctor()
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
            mode="reel", hook_title=_opt(rest, "--title")))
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
