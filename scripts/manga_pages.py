"""Manga reel page art: fill panels, draw captions, compose pages.

One job: render the cream manga pages exactly on the panel boxes
manga_layout planned, so the pop animation crops what the reader sees.
"""
import textwrap

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from manga_layout import panel_caption
from manga_settings import BLACK, BOLD, COL_W, H, W, WHITE, _hex, resolve_manga_settings

# ------------------------------------------------------------- page art ---

def _font(path, size):
    return ImageFont.truetype(path, size)


def _fill(img, w, h, cx=0.5, cy=0.45, zoom=1.0):
    """Crop fill around a focus point (cx, cy as 0..1 of the scene).

    zoom=1 covers the panel. zoom>1 crops tighter around the focus.
    zoom<1 pulls back so a head that filled the frame fits again: the
    scene shrinks over a blurred, darkened copy of itself, so the panel
    stays full with no hard letterbox bars.
    """
    scale = max(w / img.width, h / img.height)
    nw, nh = int(img.width * scale + 0.5), int(img.height * scale + 0.5)
    resized = img.resize((nw, nh), Image.LANCZOS)
    x = int(min(max(cx * nw - w / 2, 0), nw - w))
    y = int(min(max(cy * nh - h / 2, 0), nh - h))
    filled = resized.crop((x, y, x + w, y + h))
    if zoom == 1.0:
        return filled
    if zoom > 1.0:
        cw, ch = max(1, int(w / zoom)), max(1, int(h / zoom))
        fx = int(min(max(cx * nw - cw / 2, 0), nw - cw))
        fy = int(min(max(cy * nh - ch / 2, 0), nh - ch))
        return resized.crop((fx, fy, fx + cw, fy + ch)).resize((w, h),
                                                                 Image.LANCZOS)
    # Pull back gradually: zoom=1 is the fill crop, zoom=0 would fit the
    # whole scene inside the panel. In between, the scene shrinks toward
    # fit size over a blurred backdrop, cropped around the focus point
    # wherever it still overflows -- no distortion, no tiny strip.
    backdrop = ImageEnhance.Brightness(filled).enhance(0.55).filter(
        ImageFilter.GaussianBlur(18))
    fit_scale = min(w / img.width, h / img.height)
    pull_scale = fit_scale + (scale - fit_scale) * zoom
    sw, sh = max(1, int(img.width * pull_scale)), max(1, int(img.height * pull_scale))
    scaled = img.resize((sw, sh), Image.LANCZOS)
    if sw >= w and sh >= h:
        fx = int(min(max(cx * sw - w / 2, 0), sw - w))
        fy = int(min(max(cy * sh - h / 2, 0), sh - h))
        return scaled.crop((fx, fy, fx + w, fy + h))
    px = int(min(max(cx * w - sw / 2, 0), max(0, w - sw)))
    py = int(min(max(cy * h - sh / 2, 0), max(0, h - sh)))
    if sw > w or sh > h:               # overflow on one side: crop that side
        fx = int(min(max(cx * sw - w / 2, 0), max(0, sw - w)))
        fy = int(min(max(cy * sh - h / 2, 0), max(0, sh - h)))
        scaled = scaled.crop((fx, fy, fx + min(sw, w), fy + min(sh, h)))
        px, py = (w - scaled.width) // 2, (h - scaled.height) // 2
    backdrop.paste(scaled, (px, py))
    return backdrop


def _draw_panel_caption(page, box, text):
    x, y, w, h = box
    size = 37 if w > COL_W else 33
    wrap = 24 if w > COL_W else 15
    font = _font(BOLD, size)
    draw = ImageDraw.Draw(page)
    lines = textwrap.wrap(text, width=wrap)[:3]
    tw = max(draw.textlength(l, font=font) for l in lines)
    lh = int(size * 1.24)
    bh = len(lines) * lh + 24
    bx, by = x + 22, y + 22
    draw.rectangle([bx, by, bx + tw + 44, by + bh], fill=WHITE, outline=BLACK, width=4)
    for i, line in enumerate(lines):
        draw.text((bx + 22, by + 12 + i * lh), line, font=font, fill=BLACK)


def compose_pages(scene_images, lines, plan, title, part_label,
                  panel_captions=True, to_be_continued=True, settings=None):
    settings = resolve_manga_settings(settings)
    margin, gutter = settings["margin"], settings["gutter"]
    page_w = W - 2 * margin
    """Render the cream manga pages exactly on the planned panel boxes,
    so the pop animation crops the same boxes the reader sees."""
    pages = []
    for page_no, page_plan in enumerate(plan):
        page = Image.new("RGB", (W, H), _hex(settings["page_colour"]))
        draw = ImageDraw.Draw(page)
        if page_no == 0 and settings["header_on"]:
            draw.rectangle([margin, 36, margin + page_w, 226], fill=BLACK)
            draw.text((margin + 38, 78), title, font=_font(BOLD, 92), fill=WHITE)
            draw.rectangle([margin + 42, 188, margin + 430, 196],
                           fill=_hex(settings["accent_colour"]))
            if part_label:
                font = _font(BOLD, 56)
                draw.text((margin + page_w - 38 - draw.textlength(part_label, font=font), 98),
                          part_label, font=font, fill=WHITE)
        for scene_idx, box in page_plan:
            x, y, w, h = box
            focus = settings["scene_focus"].get(str(scene_idx + 1))
            if focus:
                cx, cy = focus[0], focus[1]
                zoom = focus[2] if len(focus) > 2 else 1.0
                page.paste(_fill(scene_images[scene_idx], w, h, cx, cy, zoom),
                           (x, y))
            else:
                page.paste(_fill(scene_images[scene_idx], w, h), (x, y))
            if settings["panel_border"] > 0:
                ImageDraw.Draw(page).rectangle(
                    [x, y, x + w - 1, y + h - 1],
                    outline=_hex(settings["panel_border_colour"]),
                    width=settings["panel_border"])
            if panel_captions:
                own = settings["scene_captions"].get(str(scene_idx + 1))
                _draw_panel_caption(
                    page, box,
                    own.upper() if own else panel_caption(lines[scene_idx][1]))
        if to_be_continued and page_no == len(plan) - 1 and len(plan) > 1:
            draw = ImageDraw.Draw(page)
            band_y = H - margin - 446
            draw.rectangle([margin, band_y, margin + page_w, H - margin], fill=BLACK)
            text, font = settings["to_be_continued_text"], _font(BOLD, 64)
            draw.text(((W - draw.textlength(text, font=font)) / 2, band_y + 132),
                      text, font=font, fill=WHITE)
            draw.rectangle([(W - 420) / 2, band_y + 226, (W + 420) / 2, band_y + 234],
                           fill=_hex(settings["accent_colour"]))
        pages.append(page)
    return pages
