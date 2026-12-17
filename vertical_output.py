# -*- coding: utf-8 -*-
"""Opt-in social video settings, measured in pixels on the final 1080x1920 frame."""
from dataclasses import dataclass
from bisect import bisect_right
import math
import os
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


_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7a3\uf900-\ufaff]")


def _breakpoints(text, internal_cjk):
    """Keep intact words; optionally allow legal breaks next to CJK glyphs."""
    cuts = {match.end() for match in re.finditer(r"\S+", text)}
    if internal_cjk:
        for index in range(1, len(text)):
            left, right = text[index - 1], text[index]
            if not (_CJK.fullmatch(left) or _CJK.fullmatch(right)):
                continue
            if left.isspace() or right.isspace() or left == "\u200d" or right == "\u200d":
                continue
            if unicodedata.category(right).startswith("M"):
                continue
            cuts.add(index)
    return sorted(cut for cut in cuts if cut == len(text) or
                  (text[cut - 1] not in subtitles.NO_END and
                   text[cut:].lstrip()[0] not in subtitles.NO_START))


def _wrap_pass(text, cuts, layout, family, *, prefer):
    """Yield lines to measure and return the chosen lines or None if none fit."""
    start = 0
    lines = []
    while start < len(text):
        first = bisect_right(cuts, start)
        last = len(cuts)
        if prefer:
            target = max(1, layout.line_length // 2) if subtitles.is_cjk(family) else layout.line_length
            last = first
            while last < len(cuts):
                candidate = text[start:cuts[last]].strip()
                counted = candidate.replace(" ", "") if subtitles.is_cjk(family) else candidate
                if last > first and subtitles.vertical_line_length(counted, family) > target:
                    break
                # A single intact word must still be measured even beyond target.
                last += 1
        # Fallback tries the longest lines in small batches. This keeps a
        # difficult cue from spawning one FFmpeg process per candidate.
        descending = cuts[first:last][::-1]
        batch_size = 1 if prefer else 8
        for offset in range(0, len(descending), batch_size):
            group = [(stop, _mark_line(text[start:stop].strip()))
                     for stop in descending[offset:offset + batch_size]]
            fitted = yield [candidate for _stop, candidate in group]
            choice = next(((stop, candidate) for stop, candidate in group if fitted[candidate]), None)
            if choice is not None:
                start, marked = choice
                lines.append(marked)
                while start < len(text) and text[start].isspace():
                    start += 1
                break
        else:
            return None
    return lines


def _wrap_cue(text, layout, number, suggestion):
    """Measure the preferred layout first, then compact it if that cannot fit."""
    family = subtitles.family_from_text(text)
    cjk = subtitles.is_cjk(family)
    # Japanese normally has no spaces. Korean/mixed text can keep whole words
    # unless a measured compact pass demonstrates that they won't fit.
    cuts = _breakpoints(text, internal_cjk=family == "japanese")
    lines = yield from _wrap_pass(text, cuts, layout, family, prefer=True)
    shortest = lines
    if lines is None or len(lines) > layout.max_lines:
        lines = yield from _wrap_pass(text, cuts, layout, family, prefer=False)
        if lines is not None and (shortest is None or len(lines) < len(shortest)):
            shortest = lines
        if (shortest is None or len(shortest) > layout.max_lines) and cjk and family != "japanese":
            cuts = _breakpoints(text, internal_cjk=True)
            lines = yield from _wrap_pass(text, cuts, layout, family, prefer=False)
            if lines is not None and (shortest is None or len(lines) < len(shortest)):
                shortest = lines
    if shortest is None:
        message = i18n.t("Cue %d is too wide for this vertical layout.") % number
        raise CaptionFitError(f"{message} {suggestion}")
    if len(shortest) > layout.max_lines:
        message = i18n.t("Cue %d wraps to %d lines, but this vertical layout fits %d.")
        raise CaptionFitError(f"{message % (number, len(shortest), layout.max_lines)} {suggestion}")
    return "\n".join(shortest)


def prepared_rows(path, layout, measure_fit):
    """Rewrap without changing cue order/timing; only keep measured fitting lines."""
    rows = subtitles.read_subs(path)
    if not rows:
        raise CaptionFitError(i18n.t("The subtitle file has no readable cues."))
    suggestion = i18n.t("Shorten or split the cue, choose a smaller font, or try another preset.")
    active = []
    result = [None] * len(rows)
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

    # Render candidates from all active cues together. A repeated candidate
    # is measured only once for this export.
    fits = {}
    while active:
        missing = list(dict.fromkeys(text for _index, _cue, candidates in active
                                     for text in candidates if text not in fits))
        if missing:
            fits.update(measure_fit(missing))
        waiting = []
        for index, cue, _candidates in active:
            try:
                waiting.append((index, cue, cue.send(fits)))
            except StopIteration as finished:
                start, end, _text = rows[index]
                result[index] = [start, end, finished.value]
        active = waiting
    return [row for row in result if row is not None]


class CaptionFitProbe:
    """Render isolated lines with the burn's libass setup and measure the ink."""
    HEIGHT = 240
    FPS = 10
    BATCH = 512

    def __init__(self, ffmpeg, work, style, layout, run):
        self.ffmpeg, self.work, self.style, self.layout, self.run = ffmpeg, work, style, layout, run
        self.bounds = {}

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
            if "x1" in bbox and "x2" in bbox:
                left, right = bbox["x1"], bbox["x2"] + 1  # exclusive right edge
                self.bounds[text] = (left, right)
                fits[text] = layout.left <= left < right <= WIDTH - layout.right
            else:
                fits[text] = False


def write_captions(path, rows, style, color, layout):
    # Don't allow libass to silently add a line after preparation has validated
    # the explicit breaks. The source-size ASS writer keeps its old default.
    subtitles.write_ass(path, rows, font=style["font_name"], size=layout.size,
                        color=color, outline=layout.outline,
                        position="Top" if layout.top_aligned else "Bottom",
                        play_res=(WIDTH, HEIGHT), margins=layout.ass_margins,
                        literal=True, wrap_style=2)
