"""Interactive menu (wizard): choose by number, never write a command.

Somil's design (2026-12-25): one command installs Matchsticks, after
that the user writes no commands. The menu opens and asks, one question
at a time, in English:

  1. What do you want to make?  Shorts video / Long video / Manga reel
  2. Inside that choice, 2-3 formats to pick from (plus Custom)
  3. How long?  seconds (Shorts/Manga) or minutes (Long) - user decides
  4. Colour, title, hook - one question at a time, pick a number

Settings stay behind the menu (CLI flags / style.json still work for
advanced users); the menu only fills the same settings in. No format
is fixed or preset for the user: every format is a starting point and
Custom changes any part of it.

``run_wizard`` takes injectable ``input_fn`` / ``print_fn`` /
``render_fn`` / ``projects_fn`` so tests can drive it without a
terminal. The CLI wires it to real stdin/stdout and the real renderers,
so a menu choice reaches an actual render - it is not a display.
"""
import os
import subprocess

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

KINDS = ["Shorts video", "Long video", "Manga reel"]

# Format starting points per kind. These are choices, not a fixed
# format: Custom (always the last option) changes every part.
FORMATS = {
    "shorts": [
        ("Black stage - badge and big title on top, full scene in the "
         "middle, live caption below",
         {"mode": "black", "settings": {}}),
        ("Clean reel - title on top, blur-fit scene in the middle, "
         "live caption below, no badge",
         {"mode": "reel", "settings": {"badge_on": False}}),
        ("Bold caption - black stage with bigger captions and a "
         "stronger camera move",
         {"mode": "black",
          "settings": {"caption_size": 72, "motion_zoom": 0.12}}),
    ],
    "long": [
        ("Documentary - full HD 16:9, best quality",
         {"preset": "long", "draft": False, "quality": "high"}),
        ("Fast preview - smaller draft render to check the story first",
         {"preset": "long", "draft": True, "quality": "fast"}),
        ("Vertical cut - 9:16 version of the long video",
         {"preset": "short", "draft": False, "quality": "high"}),
    ],
    "manga": [
        ("Cream comic page - warm paper, red accent line",
         {"settings": {"page_colour": "#F3EFE6",
                       "accent_colour": "#C8141E"}}),
        ("White page, gold accent - clean page, gold line",
         {"settings": {"page_colour": "#FFFFFF",
                       "accent_colour": "#D4AF37"}}),
        ("Dark page - near-black paper, gold accent",
         {"settings": {"page_colour": "#141414",
                       "accent_colour": "#D4AF37",
                       "panel_border_colour": "#F3EFE6"}}),
    ],
}

COLOURS = [
    ("Blue", "#58a6ff"), ("Gold", "#D4AF37"), ("Red", "#C8141E"),
    ("White", "#FFFFFF"), ("Yellow", "#FFD02A"),
]


def _ask_choice(print_fn, input_fn, question, options):
    """Ask until the user picks a valid numbered option; return 1-based."""
    while True:
        print_fn(question)
        for i, option in enumerate(options, 1):
            print_fn(f"{i}. {option}")
        answer = str(input_fn("> ")).strip()
        if answer.isdigit() and 1 <= int(answer) <= len(options):
            return int(answer)
        for i, option in enumerate(options, 1):
            if answer and answer.lower() in option.lower():
                return i
        print_fn(f"Please type a number from 1 to {len(options)}.")


def _ask_number(print_fn, input_fn, question, allow_zero=False):
    while True:
        print_fn(question)
        answer = str(input_fn("> ")).strip()
        try:
            value = float(answer)
        except ValueError:
            value = -1.0
        if value > 0 or (allow_zero and value == 0):
            return value
        print_fn("Please type a number" +
                 (" (0 is allowed)." if allow_zero else " bigger than zero."))


def _ask_text(print_fn, input_fn, question):
    print_fn(question)
    return str(input_fn("> ")).strip()


def discover_projects(base_dir=BASE_DIR):
    """Project folders the menu can offer: examples, long_videos, shorts."""
    found = []
    for parent in ("examples", "long_videos", "shorts"):
        folder = os.path.join(base_dir, parent)
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            path = os.path.join(folder, name)
            if os.path.isdir(path) and not name.startswith((".", "-")):
                found.append(os.path.join(parent, name))
    return found


def _ask_project(print_fn, input_fn, projects_fn):
    projects = list(projects_fn() or [])
    options = projects + ["Type a project name or folder path myself"]
    pick = _ask_choice(print_fn, input_fn,
                       "Which project should I use?", options)
    if pick <= len(projects):
        return projects[pick - 1]
    while True:
        project = _ask_text(print_fn, input_fn,
                            "Type the project name or folder path:")
        if project:
            return project
        print_fn("Please type a project name or folder path.")


def _ask_colour(print_fn, input_fn, question):
    options = [name for name, _ in COLOURS] + ["Type my own hex colour"]
    pick = _ask_choice(print_fn, input_fn, question, options)
    if pick <= len(COLOURS):
        return COLOURS[pick - 1][1]
    while True:
        colour = _ask_text(print_fn, input_fn,
                           "Type a hex colour like #58a6ff:")
        if colour.startswith("#") and len(colour) in (4, 7):
            return colour
        print_fn("Please type a hex colour like #58a6ff.")


def _custom_shorts(print_fn, input_fn, plan):
    settings = plan["settings"]
    pick = _ask_choice(print_fn, input_fn, "Badge (your @name on top)?",
                       ["Show it", "Hide it"])
    settings["badge_on"] = pick == 1
    if settings["badge_on"]:
        badge = _ask_text(print_fn, input_fn,
                          "Badge text (blank keeps the project setting):")
        if badge:
            settings["badge_text"] = badge
        settings["badge_colour"] = _ask_colour(
            print_fn, input_fn, "Badge colour?")
    pick = _ask_choice(print_fn, input_fn, "Camera movement?",
                       ["Gentle zoom", "Stronger zoom", "No movement"])
    settings["motion_on"] = pick != 3
    if pick == 2:
        settings["motion_zoom"] = 0.12
    pick = _ask_choice(print_fn, input_fn, "Background?",
                       ["Black", "Dark blue", "Type my own colour"])
    if pick == 2:
        settings["background_colour"] = "#0a1128"
    elif pick == 3:
        settings["background_colour"] = _ask_colour(
            print_fn, input_fn, "Background colour?")
    plan["mode"] = "black" if _ask_choice(
        print_fn, input_fn, "Scene layout?",
        ["Black stage (full scene, never cropped)",
         "Clean reel (blur-fit scene)"]) == 1 else "reel"


def _custom_long(print_fn, input_fn, plan):
    plan["preset"] = "long" if _ask_choice(
        print_fn, input_fn, "Shape?",
        ["Wide 16:9", "Vertical 9:16"]) == 1 else "short"
    pick = _ask_choice(print_fn, input_fn, "Quality?",
                       ["Best quality", "Fast preview (draft)"])
    plan["draft"] = pick == 2
    plan["quality"] = "fast" if pick == 2 else "high"


def _custom_manga(print_fn, input_fn, plan):
    settings = plan["settings"]
    pick = _ask_choice(print_fn, input_fn, "Page colour?",
                       ["Cream", "White", "Dark", "Type my own colour"])
    settings["page_colour"] = {1: "#F3EFE6", 2: "#FFFFFF",
                               3: "#141414"}.get(pick) or _ask_colour(
        print_fn, input_fn, "Page colour?")
    settings["accent_colour"] = _ask_colour(
        print_fn, input_fn, "Accent line colour?")
    pick = _ask_choice(print_fn, input_fn, "Title placement?",
                       ["Only on the first page", "On every frame"])
    settings["title_every_frame"] = pick == 2
    pick = _ask_choice(print_fn, input_fn, "End band (TO BE CONTINUED)?",
                       ["Show it", "Hide it"])
    settings["to_be_continued"] = pick == 1


def run_wizard(input_fn=input, print_fn=print, render_fn=None,
               projects_fn=None):
    """Run the menu; return the plan dict (with the render result)."""
    if projects_fn is None:
        projects_fn = discover_projects
    print_fn("MATCHSTICKS - choose by number, no commands to write.")
    kind = ("shorts", "long", "manga")[_ask_choice(
        print_fn, input_fn, "What do you want to make?", KINDS) - 1]
    plan = {"kind": kind, "settings": {}}
    plan["project"] = _ask_project(print_fn, input_fn, projects_fn)

    formats = FORMATS[kind]
    options = [label for label, _ in formats] + \
        ["Custom - I choose every part myself"]
    pick = _ask_choice(print_fn, input_fn, "Choose a format:", options)
    if pick <= len(formats):
        plan["format"] = formats[pick - 1][0].split(" - ")[0]
        for key, value in formats[pick - 1][1].items():
            plan[key] = dict(value) if isinstance(value, dict) else value
    else:
        plan["format"] = "Custom"
        {"shorts": _custom_shorts, "long": _custom_long,
         "manga": _custom_manga}[kind](print_fn, input_fn, plan)

    if kind == "long":
        plan["minutes"] = _ask_number(
            print_fn, input_fn,
            "How many minutes? (0 = the full video)", allow_zero=True)
    else:
        plan["seconds"] = _ask_number(
            print_fn, input_fn,
            "How many seconds? (0 = the full video)", allow_zero=True)

    title = _ask_text(print_fn, input_fn,
                      "Title on the video (blank = project title):")
    if title:
        plan["title"] = title
    if kind == "shorts" and plan["format"] != "Custom":
        plan["settings"]["badge_colour"] = _ask_colour(
            print_fn, input_fn, "Badge colour?")
        pick = _ask_choice(print_fn, input_fn, "Hook movement?",
                           ["Gentle zoom (never crops the scene)",
                            "No movement, static scene"])
        plan["settings"]["motion_on"] = pick == 1
    if kind == "manga":
        if plan["format"] != "Custom":
            plan["settings"]["accent_colour"] = _ask_colour(
                print_fn, input_fn, "Accent line colour?")
        scene = _ask_number(
            print_fn, input_fn,
            "Hook: which scene flashes first? (0 = no hook flash)",
            allow_zero=True)
        if scene:
            plan["settings"]["hook_teaser_scene"] = int(scene)
    if kind == "long" and plan["format"] != "Custom":
        pick = _ask_choice(print_fn, input_fn, "Captions?",
                           ["Live word-by-word captions",
                            "Plain captions"])
        plan["caption_style"] = "live" if pick == 1 else "plain"

    length = (f"{plan['minutes']:g} minutes" if kind == "long"
              else f"{plan['seconds']:g} seconds")
    if length.startswith("0 "):
        length = "full length"
    print_fn(f"You chose: {kind} video, project {plan['project']}, "
             f"format {plan['format']}, {length}.")
    if _ask_choice(print_fn, input_fn, "Make it now?",
                   ["Yes, make it", "No, stop here"]) == 2:
        plan["rendered"] = False
        return plan
    result = (render_fn or render_plan)(plan)
    plan["rendered"] = True
    plan["result"] = result
    print_fn(f"Done: {result}")
    return plan


def _trim_to_seconds(path, seconds):
    """Cut a rendered file to the length the user chose (real trim)."""
    if not seconds or not path or not os.path.exists(path):
        return path
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", path], capture_output=True, text=True)
    try:
        duration = float(probe.stdout.strip())
    except ValueError:
        return path
    if duration <= seconds + 0.05:
        return path
    root, ext = os.path.splitext(path)
    trimmed = f"{root}_{int(seconds)}s{ext}"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", path,
                    "-t", str(seconds), "-c:v", "libx264", "-crf", "15",
                    "-c:a", "aac", trimmed], check=True)
    return trimmed


def render_plan(plan):
    """Render a menu plan with the real engines; return the output path."""
    from project_resolver import resolve_project_dir
    project_dir = resolve_project_dir(plan["project"])
    if plan["kind"] == "shorts":
        import shorts_builder
        seconds = plan.get("seconds") or None
        return shorts_builder.build_short_video(
            plan["project"], duration=seconds,
            short_name=f"{os.path.basename(project_dir)}_reel_9x16",
            mode=plan.get("mode", "black"),
            hook_title=plan.get("title"),
            reel_settings=plan.get("settings") or None)
    if plan["kind"] == "manga":
        import manga_reel
        settings = dict(plan.get("settings") or {})
        if plan.get("title"):
            settings["title"] = plan["title"]
        report = manga_reel.build_manga_reel(project_dir, settings=settings)
        out = report.get("out") or report.get("output") or ""
        return _trim_to_seconds(out, plan.get("seconds") or 0)
    import project_tools
    import simple_render
    scenes = project_tools.read_scenes(project_dir)
    style = project_tools.load_style(project_dir)
    if plan.get("caption_style"):
        style["caption"] = plan["caption_style"]
    report = simple_render.render(
        project_dir, scenes, preset=plan.get("preset", "long"),
        draft=plan.get("draft", False),
        quality=plan.get("quality", "high"), style=style)
    out = report.get("path", "") if isinstance(report, dict) else report
    minutes = plan.get("minutes") or 0
    return _trim_to_seconds(out, minutes * 60 if minutes else 0)
