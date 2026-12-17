# -*- coding: utf-8 -*-
"""Opt-in social video settings, measured in pixels on the final 1080x1920 frame."""
from dataclasses import dataclass
import math
import re
import unicodedata

import i18n
import subtitles

WIDTH, HEIGHT = 1080, 1920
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


@dataclass(frozen=True)
class CaptionLayout:
    """The caption band in final-frame pixels, including its ASS anchor."""
    left: int
    right: int
    band_top: int
    band_bottom: int
    top_aligned: bool
    size: int
    outline: int
    line_length: int

    @property
    def ass_margins(self):
        vertical = self.band_top if self.top_aligned else HEIGHT - self.band_bottom
        return self.left, self.right, vertical

    @property
    def word_budget(self):
        return (WIDTH - self.left - self.right - 2 * self.outline) / self.size

    @property
    def max_lines(self):
        # Leave room for font fallback, diacritics and the border: estimate
        # a line's advance conservatively, rather than assuming one em.
        advance = math.ceil(self.size * 1.18)
        return (self.band_bottom - self.band_top - 2 * self.outline) // advance


def caption_layout(style):
    platform = PLATFORMS[style["vertical_platform"]]
    left, right, upper, lower = platform.margins
    # Captions should not fill the whole middle of the picture. Reserve the
    # quarter of the clear area nearest the selected edge as the caption band.
    clear_bottom = HEIGHT - lower
    band_height = (clear_bottom - upper) // 4
    top_aligned = style["position"] == "Top"
    band_top = upper if top_aligned else clear_bottom - band_height
    return CaptionLayout(left, right, band_top, band_top + band_height, top_aligned,
                         style["font_size"], style["outline"], style["line_length"])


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
        if char == " ":
            width += 0.35
        elif char in "WM@%" or unicodedata.east_asian_width(char) in {"F", "W"}:
            width += 1.0
        elif char in "ilI.,:;!|()'":
            width += 0.38
        elif char.isascii() and (char.islower() or char.isdigit()):
            width += 0.67
        else:
            width += 0.85
    return width


def _wrap_words(text, layout):
    lines = []
    line = ""
    for word in text.split():
        candidate = f"{line} {word}" if line else word
        if line and (len(candidate) > layout.line_length or
                     _token_em_width(candidate) > layout.word_budget):
            lines.append(line)
            line = word
        else:
            line = candidate
    if line:
        lines.append(line)
    return lines


class CaptionFitError(ValueError):
    """The output can't be encoded until the user changes the subtitle layout."""


def prepared_rows(path, layout):
    rows = subtitles.read_subs(path)
    if not rows:
        raise CaptionFitError(i18n.t("The subtitle file has no readable cues."))
    result = []
    suggestion = i18n.t("Shorten or split the cue, choose a smaller font, or try another preset.")
    for number, (start, end, text) in enumerate(rows, 1):
        # Keep times, cue order and dialogue. Strip formatting that could
        # otherwise override the platform margins or font in the ASS renderer.
        text = re.sub(r"\{\\[^{}]*\}|</?(?:[bius]|font)(?:\s[^<>]*)?>", "", text,
                      flags=re.IGNORECASE)
        text = " ".join(text.split())
        family = subtitles.family_from_text(text)
        if subtitles.is_cjk(family):
            # Wide characters approach a full em. Leave space for punctuation
            # that the splitter can attach to the preceding line.
            limit = max(1, min(layout.line_length // 2, int(layout.word_budget) - 1))
            lines = subtitles.split_lines(text, family, limit, preserve_edges=True)
        else:
            lines = _wrap_words(text, layout)
        if any(len(line) > layout.line_length or _token_em_width(line) > layout.word_budget
               for line in lines):
            raise CaptionFitError(f"{i18n.t('Cue %d is too wide for this vertical layout.') % number} {suggestion}")
        if len(lines) > layout.max_lines:
            message = i18n.t("Cue %d wraps to %d lines, but this vertical layout fits %d.")
            raise CaptionFitError(f"{message % (number, len(lines), layout.max_lines)} {suggestion}")
        result.append([start, end, "\n".join(lines)])
    # In ASS each explicit line needs its own direction decision, especially
    # when the new wrap puts a number or parenthesis at the end of a line.
    for row in result:
        row[2] = "\n".join(marked[2] for marked in subtitles.mark_rtl(
            [[0, 0, line] for line in row[2].split("\n")]))
    return result


def write_captions(path, rows, style, color, layout):
    # Don't allow libass to silently add a line after preparation has validated
    # the explicit breaks. The source-size ASS writer keeps its old default.
    subtitles.write_ass(path, rows, font=style["font_name"], size=layout.size,
                        color=color, outline=layout.outline,
                        position="Top" if layout.top_aligned else "Bottom",
                        play_res=(WIDTH, HEIGHT), margins=layout.ass_margins,
                        literal=True, wrap_style=2)
