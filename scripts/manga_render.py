"""Manga reel frame helpers: background, panel sprite, pop scale, title.

One job: the small pieces build_manga_reel (in manga_reel) assembles
into each 1080x1920 frame.
"""
from PIL import Image, ImageEnhance, ImageFilter

from manga_settings import H, MAX_PANEL_H, MAX_PANEL_W, W

# --------------------------------------------------------------- render ---

def _ease(x):
    return 1 - (1 - x) ** 3


_GRADIENT = None


def _make_bg(page_img):
    global _GRADIENT
    if _GRADIENT is None:
        grad = Image.new("L", (1, H), 0)
        for y in range(H):
            if y < 155:
                a = 255
            elif y < 280:
                a = int(255 * (1 - (y - 155) / 125))
            elif y > 1560:
                a = int(255 * min(1, (y - 1560) / 120))
            else:
                a = 0
            grad.putpixel((0, y), a)
        _GRADIENT = grad.resize((W, H))
    bg = ImageEnhance.Brightness(page_img).enhance(0.24).filter(ImageFilter.GaussianBlur(5))
    return Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), bg, _GRADIENT)


def _panel_sprite(page_img, box):
    x, y, w, h = box
    crop = page_img.crop((x, y, x + w, y + h))
    scale = min(MAX_PANEL_W / crop.width, MAX_PANEL_H / crop.height)
    crop = crop.resize((int(crop.width * scale), int(crop.height * scale)), Image.LANCZOS)
    bordered = Image.new("RGB", (crop.width + 16, crop.height + 16), (245, 240, 230))
    bordered.paste(crop, (8, 8))
    return bordered


def _panel_scale(age, line_span):
    if age < 0.22:
        return 0.86 + 0.17 * _ease(max(0, age) / 0.22)
    if age < 0.42:
        return 1.03 - 0.03 * _ease((age - 0.22) / 0.20)
    return 1.0 + 0.025 * min(1.0, (age - 0.42) / max(0.4, line_span))


def _title_visible(settings, page_no):
    """Title over the reel: every frame, or only while page one shows."""
    return bool(settings["title_every_frame"]) or page_no == 0


def _teaser_seconds(settings, n_scenes):
    """Hook teaser length; 0 unless the creator picked a teaser scene."""
    scene = settings.get("hook_teaser_scene")
    if not scene or not 1 <= scene <= n_scenes:
        return 0.0
    return float(settings["hook_teaser_seconds"])
