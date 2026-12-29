"""Reel frame drawing: badge/title header, scene box, one full frame.

One job: draw a single 1080x1920 reel/black-mode frame from the
settings reel_settings resolved. The render loop is shorts_builder.
"""
import math
import os
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

from caption_renderer import resolve_font  # noqa: E402
from reel_settings import (  # noqa: E402
    REEL_BG, REEL_CAPTION_ZONE, REEL_H, REEL_IMAGE_ZONE, REEL_TITLE_ZONE,
    REEL_W, TITLE_MAX_SIZE, TITLE_MAX_W, TITLE_MIN_SIZE, _hex_rgb,
    resolve_reel_settings,
)

def _wrap_text(draw, text, font, max_w):
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if draw.textlength(trial, font=font) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines



def fit_title(draw, text, font_name="anton", max_w=TITLE_MAX_W,
              max_size=TITLE_MAX_SIZE, min_size=TITLE_MIN_SIZE):
    """Largest title size that fits the width in at most two lines.

    Short titles render big (scroll-stopping); long titles wrap to two
    lines and shrink instead of clipping off the edges.
    Returns (font, lines, size).
    """
    text = text.upper()
    for size in range(max_size, min_size - 1, -4):
        font = resolve_font(font_name, size)
        lines = _wrap_text(draw, text, font, max_w)
        if len(lines) <= 2 and all(
                draw.textlength(line, font=font) <= max_w for line in lines):
            return font, lines, size
    font = resolve_font(font_name, min_size)
    return font, _wrap_text(draw, text, font, max_w)[:2], min_size


def draw_black_header(frame, badge_text, hook_title, vid_y, font="anton",
                      settings=None):
    """Badge + title in the black band above the scene. Returns the
    (badge_size, title_size) actually used, for QC/tests (0 = off).
    All look values come from reel settings; defaults reproduce the
    locked format exactly."""
    st = settings or resolve_reel_settings()
    draw = ImageDraw.Draw(frame)
    badge_str = badge_text or st["badge_text"]
    show_badge = bool(st["badge_on"] and badge_str)
    show_title = bool(st["title_on"] and hook_title)
    if show_title:
        if st["title_size"]:
            title_size = st["title_size"]
            font_title = resolve_font(font, title_size)
            lines = _wrap_text(draw, hook_title.upper(), font_title,
                               TITLE_MAX_W)[:3]
        else:
            font_title, lines, title_size = fit_title(draw, hook_title, font)
    else:
        font_title, lines, title_size = None, [], 0
    badge_size = st["badge_size"] if show_badge else 0
    line_h = int(title_size * 1.12) if show_title else 0
    header_h = (badge_size + 18 if show_badge else 0) + line_h * len(lines)
    # Sit the header just above the scene, like the format reference.
    y = max(40, vid_y - header_h - 36)
    if show_badge:
        font_badge = resolve_font("bahnschrift", badge_size)
        bw = draw.textlength(badge_str, font=font_badge)
        draw.text(((REEL_W - bw) / 2, y), badge_str, font=font_badge,
                  fill=st["badge_colour"])
        y += badge_size + 18
    for line in lines:
        tw = draw.textlength(line, font=font_title)
        draw.text(((REEL_W - tw) / 2, y), line, font=font_title,
                  fill=st["title_colour"])
        y += line_h
    return badge_size, title_size


def black_scene_box(base_img, prog, scene_index=0, W=REEL_W, H=REEL_H,
                    settings=None):
    """Scene size/position for black mode with gentle camera motion.

    The whole 16:9 scene stays uncropped: motion is a slow zoom between
    93% and 100% of the fit size (push on even scenes, pull on odd),
    never larger than the fit, so nothing is ever cut off.
    Returns (vid_w, vid_h, vid_x, vid_y).
    """
    bw, bh = base_img.size
    aspect = bh / max(bw, 1)
    vid_w, vid_h = W, int(W * aspect)
    if vid_h > H:
        vid_h, vid_w = H, int(H / aspect)
    st = settings or resolve_reel_settings()
    if not st["motion_on"]:
        zoom = 1.0
    else:
        p = min(max(prog * st["motion_speed"], 0.0), 1.0)
        ease = 0.5 - 0.5 * math.cos(p * math.pi)
        amount = st["motion_zoom"]
        zoom = (1.0 - amount + amount * ease if scene_index % 2 == 0
                else 1.0 - amount * ease)
    w, h = max(2, int(vid_w * zoom)), max(2, int(vid_h * zoom))
    return w, h, (W - w) // 2, (H - h) // 2


def reel_image_panel(base_img, zone=REEL_IMAGE_ZONE):
    """Image filling the middle zone: blurred cover background + the full
    image contain-fit on top (blur-fit, zero cropping of the artwork)."""
    zw, zh = zone[2] - zone[0], zone[3] - zone[1]
    scale = max(zw / base_img.width, zh / base_img.height)
    bg = base_img.resize((max(zw, int(base_img.width * scale)),
                          max(zh, int(base_img.height * scale))),
                         Image.Resampling.LANCZOS)
    x = (bg.width - zw) // 2
    y = (bg.height - zh) // 2
    bg = bg.crop((x, y, x + zw, y + zh)).filter(
        ImageFilter.GaussianBlur(radius=28))
    bg = Image.blend(bg, Image.new("RGB", (zw, zh), (0, 0, 0)), 0.35)
    fit = min(zw / base_img.width, zh / base_img.height)
    fg = base_img.resize((max(1, int(base_img.width * fit)),
                          max(1, int(base_img.height * fit))),
                         Image.Resampling.LANCZOS)
    bg.paste(fg, ((zw - fg.width) // 2, (zh - fg.height) // 2))
    return bg


def render_reel_frame(base_img, title="", caption_words=None, active=-1,
                      font="anton", panel=None, settings=None,
                      badge_text=None):
    """One 1080x1920 reel frame: title top, image middle, caption bottom.

    ``caption_words`` is the on-screen phrase; ``active`` indexes the live
    spoken word (yellow), -1 for none. ``panel`` lets the caller cache
    reel_image_panel() per scene image instead of blurring every frame.
    """
    st = settings or resolve_reel_settings()
    bg = _hex_rgb(st["background_colour"]) if st["background_colour"] else REEL_BG
    frame = Image.new("RGB", (REEL_W, REEL_H), bg)
    frame.paste(panel if panel is not None else reel_image_panel(base_img),
                (REEL_IMAGE_ZONE[0], REEL_IMAGE_ZONE[1]))
    draw = ImageDraw.Draw(frame)
    # Badge in reel mode only when a badge text was explicitly given
    # (the default reel layout has no badge; black mode always has one).
    if st["badge_on"] and badge_text:
        font_badge = resolve_font("bahnschrift", st["badge_size"])
        bw = draw.textlength(badge_text, font=font_badge)
        draw.text(((REEL_W - bw) / 2, 28), badge_text, font=font_badge,
                  fill=st["badge_colour"])
    if title and st["title_on"]:
        title_size = st["title_size"] or 72
        font_title = resolve_font(font, title_size)
        lines = _wrap_text(draw, title.upper(), font_title, REEL_W - 120)[:3]
        line_h = int(title_size * 84 / 72)
        y = REEL_TITLE_ZONE[1] + (REEL_TITLE_ZONE[3] - REEL_TITLE_ZONE[1]
                                  - line_h * len(lines)) // 2
        for line in lines:
            tw = draw.textlength(line, font=font_title)
            draw.text(((REEL_W - tw) / 2, y), line, font=font_title,
                      fill=st["title_colour"], stroke_width=2,
                      stroke_fill="#000000")
            y += line_h
    if caption_words:
        cap_size = st["caption_size"] or 64
        font_cap = resolve_font(font, cap_size)
        widths = [draw.textlength(wd + " ", font=font_cap)
                  for wd in caption_words]
        # Shrink-to-fit a long phrase instead of clipping the edges.
        total = sum(widths)
        if total > REEL_W - 80:
            font_cap = resolve_font(font, max(36, int(cap_size * (REEL_W - 80) / total)))
            widths = [draw.textlength(wd + " ", font=font_cap)
                      for wd in caption_words]
            total = sum(widths)
        x = (REEL_W - total) / 2
        y = REEL_CAPTION_ZONE[1] + (REEL_CAPTION_ZONE[3]
                                    - REEL_CAPTION_ZONE[1] - 80) // 2
        for j, wd in enumerate(caption_words):
            colour = ((st["caption_active_colour"] or "#FFD02A")
                      if j == active else st["caption_colour"])
            draw.text((x, y), wd, font=font_cap, fill=colour,
                      stroke_width=3, stroke_fill="#000000")
            x += widths[j]
    return frame
