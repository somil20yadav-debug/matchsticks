"""Manga reel layout: lines, captions, word timing, page panel plan.

One job: decide what goes where on each cream page (rectangles only,
never square) and when each spoken word lights up. Settings come from
manga_settings; drawing the pages is manga_pages.
"""
import re

from manga_settings import GUTTER, H, MARGIN, W

# ---------------------------------------------------------------- lines ---

def parse_lines(text):
    """lines.txt -> [(character, line), ...]. Blank lines and # comments
    are skipped; a line without '|' is treated as narration."""
    out = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "|" in line:
            who, spoken = line.split("|", 1)
            out.append((who.strip() or "narrator", spoken.strip()))
        else:
            out.append(("narrator", line))
    return out


_DANGLING = {"you", "the", "a", "an", "and", "but", "or", "to", "of",
             "is", "it", "i", "he", "she", "we", "they", "my", "your"}


def panel_caption(spoken, max_chars=30):
    """Short in-panel caption: whole sentences only, never a cut fragment.

    "You are not weak, boy. You are early." captions as
    "YOU ARE NOT WEAK, BOY." -- the first complete sentence -- never
    "...BOY. YOU." with the next sentence sliced off mid-thought. A first
    sentence longer than the box is cut at a clause/word boundary, drops
    dangling short words, and ends with an ellipsis so the cut is honest.
    """
    text = spoken.replace("...", " ").replace("—", " ").strip(' "')
    text = re.sub(r"\s+", " ", text).strip()
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    picked = ""
    for sentence in sentences:
        candidate = f"{picked} {sentence}".strip()
        if len(candidate) <= max_chars:
            picked = candidate
        else:
            break
    if picked:
        return picked.upper()
    first = sentences[0] if sentences else text
    cut = first[:max_chars].rsplit(" ", 1)[0].rstrip(",;:")
    words = cut.split()
    while len(words) > 2 and words[-1].lower().strip(",;:") in _DANGLING:
        words.pop()
    return " ".join(words).upper().rstrip(",;:") + "…"


def word_timings(spoken, start, end):
    """Split a line's slot across its words, weighted by word length.
    Returns [(word, word_start, word_end), ...] with punctuation trimmed
    for display."""
    words = spoken.replace("...", " ").split()
    if not words:
        return []
    weights = [len(w) + 2 for w in words]
    total = sum(weights)
    out, cur = [], start
    for word, weight in zip(words, weights):
        dur = (end - start) * weight / total
        out.append((word.strip(",.!"), cur, cur + dur))
        cur += dur
    return out


def line_pause(spoken, base=0.18):
    """Emotional lines breathe longer: ellipses and questions hold."""
    if "..." in spoken:
        return max(base, 0.7)
    if spoken.rstrip().endswith(("?", "!")):
        return max(base, 0.45)
    return base


# --------------------------------------------------------------- layout ---

def _group_sizes(n):
    """Scenes per page: first page 2 (under the header), then 3s with the
    remainder folded in so no page is left with a single orphan panel
    unless the whole story is one scene."""
    if n <= 2:
        return [n]
    sizes, rest = [2], n - 2
    while rest >= 3:
        sizes.append(3)
        rest -= 3
    if rest == 2:
        sizes.append(2)
    elif rest == 1:
        sizes[-1] += 1          # 2->3 on page one, 3->4 later
    return sizes


# Row patterns per group size, cycled so consecutive pages do not repeat.
# "wide" = one full-width panel, "tall" = a pair of half-width panels.
_PATTERNS = {
    1: [["wide"]],
    2: [["wide", "wide"], ["tall"]],
    3: [["wide", "tall"], ["tall", "wide"]],
    4: [["wide", "tall", "wide"]],
}
_ROW_WEIGHT = {"wide": 0.85, "tall": 1.65}


def plan_pages(n_scenes, to_be_continued=True, margin=MARGIN,
               gutter=GUTTER, header_on=True):
    """Auto layout -> list of pages; each page is a list of
    (scene_index_0based, (x, y, w, h)). No square panels, ever: wide
    panels are 1008 wide and at most ~880 tall, tall panels are 493 wide
    and at least ~700 tall, all inside the 36px margin."""
    if n_scenes < 1:
        raise ValueError("manga reel needs at least one scene")
    page_w = W - 2 * margin
    col_w = (page_w - gutter) // 2
    sizes = _group_sizes(n_scenes)
    pages, scene = [], 0
    for page_no, size in enumerate(sizes):
        patterns = _PATTERNS[size]
        # First page always opens with wide panels under the header.
        rows = patterns[0] if page_no == 0 else patterns[page_no % len(patterns)]
        top = 248 if (page_no == 0 and header_on) else margin
        bottom = H - margin
        if to_be_continued and page_no == len(sizes) - 1 and len(sizes) > 1:
            bottom -= 446 + gutter      # TO BE CONTINUED band
        avail = bottom - top - gutter * (len(rows) - 1)
        weights = [_ROW_WEIGHT[r] for r in rows]
        if size == 2 and rows == ["wide", "wide"]:
            weights = [1.03, 1.0]       # first panel a touch taller
        heights = [int(avail * w / sum(weights)) for w in weights]
        heights[-1] += avail - sum(heights)
        if rows == ["wide", "wide"] and 0.9 < page_w / heights[0] < 1.1:
            # Two stacked wide panels on a tall page would come out
            # square-ish; make the first clearly tall, second clearly wide.
            heights[0] = int(page_w / 0.9) + 1
            heights[1] = avail - heights[0]
        page, y = [], top
        for row, height in zip(rows, heights):
            if row == "wide":
                page.append((scene, (margin, y, page_w, height)))
                scene += 1
            else:
                page.append((scene, (margin, y, col_w, height)))
                page.append((scene + 1, (margin + col_w + gutter, y, col_w, height)))
                scene += 2
            y += height + gutter
        pages.append(page)
    for page in pages:
        for _, (x, y, w, h) in page:
            assert w != h and not 0.9 < w / h < 1.1, f"square-ish panel {(x, y, w, h)}"
            assert x >= margin and y >= margin
            assert x + w <= W - margin and y + h <= H - margin
    return pages
