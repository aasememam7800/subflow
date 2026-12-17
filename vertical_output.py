# -*- coding: utf-8 -*-
"""Opt-in social video settings, measured in pixels on the final 1080x1920 frame."""
from dataclasses import dataclass
import re
import unicodedata

import i18n
import subtitles

WIDTH, HEIGHT = 1080, 1920
MAX_READABLE_LINES = 3
MAX_RENDER_LINES = 6
# Scale to cover using the displayed aspect ratio (including anamorphic inputs),
# round scaled dimensions up to even numbers, then take the center of the image.
FRAME_FILTER = (
    "scale=w='ceil(max(1080,1920*dar)/2)*2':h='ceil(max(1920,1080/dar)/2)*2',"
    "setsar=1,crop=1080:1920:(iw-ow)/2:(ih-oh)/2"
)


@dataclass(frozen=True)
class Platform:
    name: str
    font: str
    size: int
    position: str
    line_length: int
    # Clear margins for captions, in final pixels: left, right, top, bottom.
    margins: tuple[int, int, int, int]


PLATFORMS = {
    # TikTok In-Feed Standard, with room for the action rail on either side
    # (the Arabic template mirrors it). Instagram Reels and YouTube reference
    # their respective vertical ad overlays. These are conservative starting
    # points for organic uploads, not a guarantee about every app/device.
    "tiktok": Platform("TikTok", "Arial", 54, "Bottom", 16, (320, 320, 280, 720)),
    "reels": Platform("Instagram Reels", "Segoe UI", 52, "Bottom", 20, (245, 245, 305, 720)),
    "shorts": Platform("YouTube Shorts", "Arial", 50, "Bottom", 23, (96, 230, 325, 720)),
}


def preset(platform):
    item = PLATFORMS[platform]
    return {"vertical_platform": platform, "font_name": item.font,
            "font_size": item.size, "position": item.position,
            "line_length": item.line_length, "font_color": "White", "outline": 3}


def _token_em_width(token):
    """Conservative span estimate for words libass cannot break at spaces."""
    width = 0.0
    for char in token:
        if unicodedata.category(char) in {"Cf", "Mn", "Me"}:
            continue
        if char in "WM@%" or unicodedata.east_asian_width(char) in {"F", "W"}:
            width += 1.0
        elif char in "ilI.,:;!|()'":
            width += 0.38
        elif char.isascii() and (char.islower() or char.isdigit()):
            width += 0.67
        else:
            width += 0.85
    return width


def prepared_rows(path, line_length, *, style=None):
    rows = subtitles.read_subs(path)
    if not rows:
        raise ValueError(i18n.t("The subtitle file has no readable cues."))
    result = []
    word_budget = None
    if style is not None:
        left, right, _top, _bottom = PLATFORMS[style["vertical_platform"]].margins
        inner_width = WIDTH - left - right - 2 * style["outline"]
        word_budget = inner_width / style["font_size"]
    for number, (start, end, text) in enumerate(rows, 1):
        # Keep times, cue order and dialogue. Strip formatting that could
        # otherwise override the platform margins or font in the ASS renderer.
        text = re.sub(r"\{\\[^{}]*\}|</?(?:[bius]|font)(?:\s[^<>]*)?>", "", text,
                      flags=re.IGNORECASE)
        text = " ".join(text.split())
        family = subtitles.family_from_text(text)
        # CJK characters tend to occupy a full em. Treat the controls as a
        # maximum, and use a shorter target for wide scripts so libass isn't
        # left trying to fit an unbroken Japanese line into a narrow rail.
        limit = line_length
        if subtitles.is_cjk(family):
            limit = max(1, min(line_length // 2, int(word_budget) - 1 if word_budget else line_length))
        lines = subtitles.split_lines(text, family, limit, preserve_edges=True)
        # Reject clearly oversized cues before producing a file. Libass can
        # wrap at spaces, but won't wrap a very long unbroken word or URL.
        too_wide = word_budget is not None and any(
            _token_em_width(word) > word_budget for line in lines for word in line.split())
        if too_wide or len(lines) > MAX_RENDER_LINES or any(len(line) > line_length for line in lines):
            message = "Cue %d is too large for this vertical layout. Shorten or split it in the subtitle editor."
            raise ValueError(i18n.t(message) % number)
        result.append([start, end, "\n".join(lines)])
    # In ASS each explicit line needs its own direction decision, especially
    # when the new wrap puts a number or parenthesis at the end of a line.
    for row in result:
        row[2] = "\n".join(marked[2] for marked in subtitles.mark_rtl(
            [[0, 0, line] for line in row[2].split("\n")]))
    return result


def write_captions(path, rows, style, color):
    item = PLATFORMS[style["vertical_platform"]]
    top = style["position"] == "Top"
    left, right, upper, lower = item.margins
    subtitles.write_ass(path, rows, font=style["font_name"], size=style["font_size"],
                        color=color, outline=style["outline"], position=style["position"],
                        play_res=(WIDTH, HEIGHT), margins=(left, right, upper if top else lower),
                        literal=True)
