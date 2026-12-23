"""Optional HyperFrames cards: short HTML/CSS title & counter clips.

HyperFrames is HeyGen's open-source framework (Apache License 2.0,
https://hyperframes.heygen.com) — it is NOT part of Matchsticks and
Matchsticks does not need it. This module only writes a small
HyperFrames composition (index.html + config) and, when Node.js and
npx are available, renders it to MP4 with the pinned CLI.

Why only cards: HyperFrames renders frame-by-frame in a browser, so it
is slow (measured locally: a 6s clip took ~35s). Use it for 5-10s
pieces only — title cards, hero-name reveals, post-credit cards, reel
hooks, corner counters (year / money / day). Full videos stay on the
normal Matchsticks render path.

Requirements for rendering (writing the HTML needs none of these):
Node.js >= 22.19, npx, FFmpeg. The first render downloads the pinned
CLI via npx and the GSAP script from a CDN, so it needs network once.
No account, API key, or watermark.
"""
import html
import json
import os
import re
import shutil
import subprocess
import time

# Pinned to the version this integration was tested with, so a card
# re-renders identically later. Bump only after a real test render.
HYPERFRAMES_CLI = "hyperframes@0.10.60"
MIN_NODE = (22, 19, 0)
MAX_CARD_SECONDS = 10.0  # cards only; see module docstring


class HyperFramesUnavailable(RuntimeError):
    """Node/npx/FFmpeg missing — Matchsticks itself still works."""


def _node_version(node_path):
    try:
        out = subprocess.run([node_path, "--version"], capture_output=True,
                             text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.match(r"v(\d+)\.(\d+)\.(\d+)", out)
    return tuple(int(x) for x in m.groups()) if m else None


def availability():
    """Report whether a card can be rendered here. Never raises."""
    node = shutil.which("node")
    version = _node_version(node) if node else None
    problems = []
    if not node:
        problems.append("Node.js not found (install Node 22.19+ from nodejs.org)")
    elif version is None or version < MIN_NODE:
        got = ".".join(map(str, version)) if version else "unknown"
        problems.append(f"Node {got} is too old (HyperFrames needs >= 22.19)")
    if not shutil.which("npx"):
        problems.append("npx not found (it ships with Node.js)")
    if not shutil.which("ffmpeg"):
        problems.append("FFmpeg not found (winget install Gyan.FFmpeg / "
                        "brew install ffmpeg / apt install ffmpeg)")
    return {"ok": not problems, "node": node,
            "node_version": ".".join(map(str, version)) if version else None,
            "problems": problems}


def doctor_row():
    """One (name, ok, detail, fix) row for `matchsticks.py doctor`."""
    info = availability()
    detail = f"node {info['node_version']}" if info["node_version"] else "no node"
    fix = ("optional, only for `card` clips: install Node.js 22.19+ "
           "(nodejs.org) + FFmpeg; Matchsticks renders fine without it")
    return ("optional hyperframes cards", info["ok"], detail, fix)


# --------------------------------------------------------------------------
# Composition writing (pure stdlib, works with no Node at all)
# --------------------------------------------------------------------------

def _check_duration(duration):
    duration = float(duration)
    if not 1.0 <= duration <= MAX_CARD_SECONDS:
        raise ValueError(
            f"card duration must be 1-{MAX_CARD_SECONDS:.0f}s (got {duration}s): "
            "HyperFrames is for short cards, not full videos")
    return duration


def _page(width, height, duration, body, script):
    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width={width}, height={height}" />
    <script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"></script>
    <style>
      * {{ margin: 0; padding: 0; box-sizing: border-box; }}
      html, body {{ width: {width}px; height: {height}px; overflow: hidden;
        background: #070605; font-family: "DejaVu Sans", Arial, sans-serif; }}
      #root {{ position: relative; width: 100%; height: 100%; }}
      .clip {{ position: absolute; inset: 0; }}
      #scene {{ background:
        radial-gradient(ellipse 60% 45% at 82% 4%, rgba(255,214,150,.45), transparent 65%),
        radial-gradient(ellipse 90% 55% at 50% 112%, rgba(255,120,30,.28), transparent 70%),
        linear-gradient(180deg, #14100c 0%, #0b0908 55%, #050404 100%); }}
      #card {{ display: flex; flex-direction: column; align-items: center;
        justify-content: center; text-align: center; padding: 8%; }}
      #kicker {{ color: #ffb15e; font-size: {max(28, width // 36)}px; font-weight: 700;
        letter-spacing: .42em; text-transform: uppercase; }}
      #title {{ color: #fff7ea; font-size: {max(56, width // 11)}px; font-weight: 800;
        line-height: 1.08; margin-top: 28px;
        text-shadow: 0 0 34px rgba(255,140,40,.45), 0 8px 40px rgba(0,0,0,.9); }}
      #subtitle {{ color: #e8ded0; font-size: {max(30, width // 34)}px;
        margin-top: 30px; letter-spacing: .04em; }}
      #rule {{ width: 240px; height: 5px; border-radius: 3px; margin-top: 42px;
        background: linear-gradient(90deg, transparent, #ff8a2a, transparent); }}
      #counter {{ position: absolute; top: 6%; right: 7%; text-align: right; }}
      #counter .label {{ color: #ffb15e; font-size: {max(28, width // 30)}px;
        font-weight: 700; letter-spacing: .42em; text-transform: uppercase; }}
      #counter .numwrap {{ position: relative; height: {max(120, width // 6)}px; }}
      #counter .num {{ position: absolute; right: 0; top: 0; color: #fff7ea;
        font-size: {max(90, width // 6)}px; font-weight: 800; line-height: 1.05;
        opacity: 0; text-shadow: 0 0 30px rgba(255,140,40,.65), 0 8px 40px rgba(0,0,0,.9); }}
      #caption {{ display: flex; align-items: flex-end; justify-content: center;
        padding-bottom: 9%; }}
      #caption .line {{ color: #fff; font-size: {max(36, width // 22)}px;
        font-weight: 700; letter-spacing: .05em; text-align: center;
        text-shadow: 0 4px 22px rgba(0,0,0,.95); }}
    </style>
  </head>
  <body>
    <div id="root" data-composition-id="main" data-start="0"
         data-duration="{duration:g}" data-width="{width}" data-height="{height}">
{body}
    </div>
    <script>
      window.__timelines = window.__timelines || {{}};
      const tl = gsap.timeline({{ paused: true }});
{script}
      window.__timelines["main"] = tl;
      tl.seek(0);
    </script>
  </body>
</html>
"""


def title_card_html(title, subtitle="", kicker="", duration=5.0,
                    width=1920, height=1080):
    """Title / hero-name / post-credit / reel-hook card."""
    duration = _check_duration(duration)
    body = f"""      <div id="scene" class="clip" data-start="0" data-duration="{duration:g}" data-track-index="0"></div>
      <div id="card" class="clip" data-start="0" data-duration="{duration:g}" data-track-index="1">
        {f'<div id="kicker">{html.escape(kicker)}</div>' if kicker else ''}
        <div id="title">{html.escape(title)}</div>
        <div id="rule"></div>
        {f'<div id="subtitle">{html.escape(subtitle)}</div>' if subtitle else ''}
      </div>"""
    script = f"""      tl.fromTo("#scene", {{ scale: 1.0 }}, {{ scale: 1.06, duration: {duration:g}, ease: "none" }}, 0);
      tl.fromTo("#kicker", {{ opacity: 0, y: -24 }}, {{ opacity: 1, y: 0, duration: .5, ease: "power3.out" }}, .25);
      tl.fromTo("#title", {{ opacity: 0, y: 46, scale: .96 }}, {{ opacity: 1, y: 0, scale: 1, duration: .7, ease: "power3.out" }}, .45);
      tl.fromTo("#rule", {{ scaleX: 0 }}, {{ scaleX: 1, duration: .6, ease: "power2.out" }}, 1.0);
      tl.fromTo("#subtitle", {{ opacity: 0, y: 30 }}, {{ opacity: 1, y: 0, duration: .55, ease: "power3.out" }}, 1.25);
      tl.to("#root", {{ opacity: 0, duration: .5, ease: "power2.in" }}, {max(duration - 0.5, 0):g});"""
    return _page(width, height, duration, body, script)


def counter_card_html(label, start, end, caption="", prefix="", suffix="",
                      duration=6.0, width=1080, height=1920):
    """Corner counter that ticks start -> end (year / money / day)."""
    duration = _check_duration(duration)
    start, end = int(start), int(end)
    step = 1 if end >= start else -1
    values = list(range(start, end + step, step))
    if len(values) > 200:
        raise ValueError(f"counter range too large ({len(values)} steps, max 200); "
                         "count in bigger steps, e.g. --from 0 --to 100000 is too fine")
    nums = "\n".join(
        f'          <div class="num">{html.escape(prefix)}{v:,}{html.escape(suffix)}</div>'
        for v in values)
    body = f"""      <div id="scene" class="clip" data-start="0" data-duration="{duration:g}" data-track-index="0"></div>
      <div class="clip" data-start="0" data-duration="{duration:g}" data-track-index="1">
        <div id="counter">
          <div class="label">{html.escape(label)}</div>
          <div class="numwrap">
{nums}
          </div>
        </div>
      </div>
      {f'<div id="caption" class="clip" data-start="{duration * 0.6:g}" data-duration="{duration * 0.4:g}" data-track-index="2"><div class="line">{html.escape(caption)}</div></div>' if caption else ''}"""
    # Spread the ticks over the first 75% so the final number can land.
    tick_span = duration * 0.75
    per = tick_span / max(len(values), 1)
    script = f"""      tl.fromTo("#scene", {{ scale: 1.0 }}, {{ scale: 1.06, duration: {duration:g}, ease: "none" }}, 0);
      tl.fromTo("#counter", {{ opacity: 0, y: -26 }}, {{ opacity: 1, y: 0, duration: .5, ease: "power3.out" }}, .2);
      document.querySelectorAll("#counter .num").forEach((n, i) => {{
        const t = .35 + i * {per:.4f};
        tl.fromTo(n, {{ opacity: 0, y: 34, scale: .82 }},
          {{ opacity: 1, y: 0, scale: 1, duration: .16, ease: "power3.out" }}, t);
        if (i < {len(values) - 1}) tl.to(n, {{ opacity: 0, y: -26, duration: .14, ease: "power2.in" }}, t + {per * 0.88:.4f});
      }});
      tl.fromTo("#caption .line", {{ opacity: 0, y: 44 }}, {{ opacity: 1, y: 0, duration: .45, ease: "power3.out" }}, {duration * 0.6:g});
      tl.to("#root", {{ opacity: 0, duration: .5, ease: "power2.in" }}, {max(duration - 0.5, 0):g});"""
    return _page(width, height, duration, body, script)


def write_composition(out_dir, index_html, name="matchsticks-card"):
    """Write a renderable HyperFrames project folder. Returns out_dir."""
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8") as f:
        f.write(index_html)
    with open(os.path.join(out_dir, "hyperframes.json"), "w", encoding="utf-8") as f:
        json.dump({"$schema": "https://hyperframes.heygen.com/schema/hyperframes.json",
                   "registry": "https://raw.githubusercontent.com/heygen-com/hyperframes/main/registry",
                   "paths": {"blocks": "compositions",
                             "components": "compositions/components",
                             "assets": "assets"},
                   "media": {"autoProxy": True}}, f, indent=2)
    with open(os.path.join(out_dir, "package.json"), "w", encoding="utf-8") as f:
        json.dump({"name": name, "private": True, "type": "module",
                   "scripts": {"dev": f"npx --yes {HYPERFRAMES_CLI} preview",
                               "check": f"npx --yes {HYPERFRAMES_CLI} check",
                               "render": f"npx --yes {HYPERFRAMES_CLI} render"}},
                  f, indent=2)
    with open(os.path.join(out_dir, "meta.json"), "w", encoding="utf-8") as f:
        json.dump({"id": name, "name": name}, f, indent=2)
    return out_dir


def render_composition(project_dir, output_mp4, fps=30):
    """Render a written composition to MP4. Returns a report dict.

    Raises HyperFramesUnavailable with a plain fix-it message when
    Node/npx/FFmpeg are missing — callers should show it and carry on;
    the rest of Matchsticks does not depend on this.
    """
    info = availability()
    if not info["ok"]:
        raise HyperFramesUnavailable(
            "HyperFrames card render unavailable: " + "; ".join(info["problems"]) +
            ". Matchsticks itself works without it.")
    output_mp4 = os.path.abspath(output_mp4)
    os.makedirs(os.path.dirname(output_mp4) or ".", exist_ok=True)
    cmd = ["npx", "--yes", HYPERFRAMES_CLI, "render", os.path.abspath(project_dir),
           "-o", output_mp4, "--fps", str(int(fps))]
    env = dict(os.environ)
    # HyperFrames refuses to render when the system temp dir is nearly
    # full (small tmpfs /tmp is common). Give it a temp dir next to the
    # composition in that case instead of failing the card.
    import tempfile
    try:
        if shutil.disk_usage(tempfile.gettempdir()).free < 2 * 1024 ** 3:
            tmp = os.path.join(os.path.abspath(project_dir), ".tmp")
            os.makedirs(tmp, exist_ok=True)
            env["TMPDIR"] = tmp
    except OSError:
        pass
    started = time.time()
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env)
    seconds = round(time.time() - started, 1)
    if proc.returncode != 0 or not os.path.exists(output_mp4):
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-8:]
        raise RuntimeError("HyperFrames render failed:\n" + "\n".join(tail))
    return {"output": output_mp4, "render_seconds": seconds,
            "bytes": os.path.getsize(output_mp4), "cli": HYPERFRAMES_CLI}
