# -*- coding: utf-8 -*-
"""Opt-in social video settings, measured in pixels on the final 1080x1920 frame."""
from dataclasses import dataclass
import math
import os
import re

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


class CaptionFitError(ValueError):
    """The output can't be encoded until the user changes the subtitle layout."""


def _mark_line(text):
    return subtitles.mark_rtl([[0, 0, text]])[0][2]


def _wrap_cue(text, layout, number, suggestion):
    """Yield candidate lines, longest first, and accept measured fit decisions."""
    family = subtitles.family_from_text(text)
    cjk = subtitles.is_cjk(family)
    tokens = list(text) if cjk else text.split()
    sep = "" if cjk else " "
    limit = max(1, layout.line_length // 2) if cjk else layout.line_length
    lengths = [subtitles.vertical_line_length(token, family) for token in tokens]
    sep_length = int(bool(sep) and family != "arabic")
    lines = []
    start = 0
    while start < len(tokens):
        end = start
        count = 0
        while end < len(tokens):
            count += lengths[end] + (sep_length if end > start else 0)
            if count > limit:
                break
            end += 1
        for stop in range(end, start, -1):
            candidate = sep.join(tokens[start:stop]).strip()
            if not candidate:
                continue
            if cjk and stop < len(tokens) and (tokens[stop] in subtitles.NO_START or
                                                tokens[stop - 1] in subtitles.NO_END):
                continue
            marked = _mark_line(candidate)
            if (yield marked):
                lines.append(marked)
                start = stop
                break
        else:
            message = i18n.t("Cue %d is too wide for this vertical layout.") % number
            raise CaptionFitError(f"{message} {suggestion}")
    if len(lines) > layout.max_lines:
        message = i18n.t("Cue %d wraps to %d lines, but this vertical layout fits %d.")
        raise CaptionFitError(f"{message % (number, len(lines), layout.max_lines)} {suggestion}")
    return "\n".join(lines)


def prepared_rows(path, layout, measure_fit):
    """Rewrap without changing cue order/timing; only keep measured fitting lines."""
    rows = subtitles.read_subs(path)
    if not rows:
        raise CaptionFitError(i18n.t("The subtitle file has no readable cues."))
    suggestion = i18n.t("Shorten or split the cue, choose a smaller font, or try another preset.")
    active = []
    result = [[start, end, ""] for start, end, _text in rows]
    for index, (_start, _end, text) in enumerate(rows):
        # Strip formatting that could otherwise override the platform layout.
        text = re.sub(r"\{\\[^{}]*\}|</?(?:[bius]|font)(?:\s[^<>]*)?>", "", text,
                      flags=re.IGNORECASE)
        text = " ".join(text.split())
        if text:
            cue = _wrap_cue(text, layout, index + 1, suggestion)
            active.append((index, cue, next(cue)))
    if not active:
        raise CaptionFitError(i18n.t("The subtitle file has no readable cues."))

    # Render one candidate per active cue per round, rather than spawning
    # FFmpeg per line or measuring every combination of words. A repeated
    # candidate is measured only once for this export.
    fits = {}
    while active:
        missing = list(dict.fromkeys(text for _index, _cue, text in active if text not in fits))
        if missing:
            fits.update(measure_fit(missing))
        waiting = []
        for index, cue, text in active:
            try:
                waiting.append((index, cue, cue.send(fits[text])))
            except StopIteration as finished:
                result[index][2] = finished.value
        active = waiting
    return result


class CaptionFitProbe:
    """Render isolated lines with the burn's libass setup and measure the ink."""
    HEIGHT = 240
    FPS = 10
    BATCH = 512

    def __init__(self, ffmpeg, work, style, layout, run):
        self.ffmpeg, self.work, self.style, self.layout, self.run = ffmpeg, work, style, layout, run

    def __call__(self, texts):
        fits = {}
        for offset in range(0, len(texts), self.BATCH):
            batch = texts[offset:offset + self.BATCH]
            self._measure(batch, fits)
        return fits

    def _measure(self, batch, fits):
        # Match PlayRes to the probe frame, as in the burn. This keeps font
        # and outline at 1:1 pixels on a shorter canvas without changing the
        # horizontal alignment, font selection, shaping or glyph advances.
        rows = [(max(0, i / self.FPS - 0.02), i / self.FPS + 0.05, text)
                for i, text in enumerate(batch)]
        layout = self.layout
        subtitles.write_ass(os.path.join(self.work, "fit.ass"), rows,
                            font=self.style["font_name"], size=layout.size,
                            outline=layout.outline, position="Top" if layout.top_aligned else "Bottom",
                            play_res=(WIDTH, self.HEIGHT), margins=(layout.left, layout.right, 40),
                            literal=True, wrap_style=2)
        self.run([self.ffmpeg, "-v", "error", "-f", "lavfi", "-i",
                  f"color=c=black@0:s={WIDTH}x{self.HEIGHT}:r={self.FPS},format=rgba",
                  "-vf", "ass=fit.ass:alpha=1,alphaextract,bbox=min_val=0,"
                         "metadata=mode=print:file=fit-bounds.txt",
                  "-frames:v", str(len(batch)), "-f", "null", "-"], cwd=self.work, timeout=60)
        bounds = [{} for _ in batch]
        index = None
        with open(os.path.join(self.work, "fit-bounds.txt"), encoding="utf-8") as file:
            for line in file:
                if line.startswith("frame:"):
                    index = int(line.split()[0].split(":")[1])
                elif index is not None and line.startswith(("lavfi.bbox.x1=", "lavfi.bbox.x2=")):
                    key, value = line.split("=", 1)
                    bounds[index][key.rsplit(".", 1)[1]] = int(value)
        for text, bbox in zip(batch, bounds):
            fits[text] = ("x1" in bbox and "x2" in bbox and
                          layout.left <= bbox["x1"] <= bbox["x2"] < WIDTH - layout.right)


def write_captions(path, rows, style, color, layout):
    # Don't allow libass to silently add a line after preparation has validated
    # the explicit breaks. The source-size ASS writer keeps its old default.
    subtitles.write_ass(path, rows, font=style["font_name"], size=layout.size,
                        color=color, outline=layout.outline,
                        position="Top" if layout.top_aligned else "Bottom",
                        play_res=(WIDTH, HEIGHT), margins=layout.ass_margins,
                        literal=True, wrap_style=2)
