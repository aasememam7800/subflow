# -*- coding: utf-8 -*-
"""The PDF text layer carries the text the author wrote, not the glyphs drawn.

A PDF records glyphs, not characters: the exporter shapes a cue (joins its
letters, orders it right to left, turns lam-alef into one glyph) and draws the
result. Nothing in the file says what the cue actually was, so a reader that
extracts text gives the presentation string back - "اإلسكندرية" for
"الإسكندرية" - and searching the PDF for the word the author typed finds
nothing.

The fix is /ActualText on a marked-content span around each drawn line, which
is where the spec (ISO 32000-1, 14.9.4) puts the text a reader must report
instead of the glyphs. These tests read the text layer back out of the
produced file: they check the spans carry exactly the fixture's lines, and
they read the page the way a reader does - following /ActualText, and falling
back to the glyphs through the font's ToUnicode map when there is none - so
the same file proves both that the text comes back now and that it did not
before.

Which readers see /ActualText, measured on this file rather than assumed:
pypdf (7.3.1) and pdfminer (20260107, behind pdfplumber) both ignore it and
return the presentation forms, so neither can be the oracle here. poppler's
pdftotext honours it, but poppler reverses every right-to-left run on the way
out, so it prints a span's logical text back to front; the poppler check below
therefore asks only that the author's characters come back, and the exact
order is pinned by the span check and the reader in this file.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import unittest
import zlib
from unittest.mock import patch

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import exports  # noqa: E402

# Every form the shaping path can get wrong: lam-alef inside the article,
# lam-alef at the start of a word, and a plain lam-meem word, plus a cue that
# mixes both scripts and ends in digits.
FIXTURE = [
    [0.0, 2.0, "الإسكندرية"],
    [2.0, 4.0, "الأول"],
    [4.0, 6.0, "اللغة العربية"],
    [6.0, 8.0, "الإسكندرية Alexandria 2026"],
]
LOGICAL = [row[2] for row in FIXTURE]
MIXED = "الإسكندرية Alexandria 2026"


# ------------------------------------------------------------- PDF reading
def _objects(data):
    """The file's indirect objects, keyed by number, stream bodies included."""
    objects = {}
    header = re.compile(rb"(\d+)\s+0\s+obj")
    position = 0
    while True:
        match = header.search(data, position)
        if not match:
            return objects
        start = match.end()
        stream_at = data.find(b"stream", start)
        endobj_at = data.find(b"endobj", start)
        if stream_at != -1 and (endobj_at == -1 or stream_at < endobj_at):
            # A compressed stream may hold any bytes, so its end is the
            # endstream marker, never the next "endobj" found by luck.
            body_end = data.find(b"endstream", stream_at + 6)
            objects[int(match.group(1))] = data[start:body_end]
            position = data.find(b"endobj", body_end)
            if position == -1:
                return objects
        else:
            objects[int(match.group(1))] = data[start:endobj_at]
            position = endobj_at


def _stream(objects, number):
    """One object's stream, inflated when it is compressed."""
    body = objects[number]
    at = body.find(b"stream")
    if at == -1:
        raise AssertionError("object %d carries no stream" % number)
    raw = body[at + 6:]
    while raw[:1] in (b"\r", b"\n"):
        raw = raw[1:]
    if b"/FlateDecode" in body[:at]:
        return zlib.decompress(raw)
    return raw


def _utf16(hexdigits):
    """The text of a UTF-16BE PDF string, written as hex digits."""
    raw = bytes.fromhex(hexdigits if len(hexdigits) % 2 == 0 else "0" + hexdigits)
    if raw[:2] == b"\xfe\xff":
        raw = raw[2:]
    return raw.decode("utf-16-be", "replace")


def _to_unicode_map(cmap):
    """cid -> text, from the font's ToUnicode CMap."""
    text = cmap.decode("latin1")
    mapping = {}
    for block in re.findall(r"beginbfchar(.*?)endbfchar", text, re.S):
        for source, target in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            mapping[int(source, 16)] = _utf16(target)
    for block in re.findall(r"beginbfrange(.*?)endbfrange", text, re.S):
        for low, high, target in re.findall(
                r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(<[0-9A-Fa-f]+>|\[[^\]]*\])", block):
            start, end = int(low, 16), int(high, 16)
            if target.startswith("["):
                for offset, item in enumerate(re.findall(r"<([0-9A-Fa-f]+)>", target)):
                    mapping[start + offset] = _utf16(item)
            else:
                base = int(target[1:-1], 16)
                for offset in range(end - start + 1):
                    mapping[start + offset] = _utf16("%04X" % (base + offset))
    return mapping


class _Reader(object):
    """Just enough of the content-stream grammar to find text and spans."""

    _WHITESPACE = b" \t\r\n\f\x00"
    _DELIMITERS = b" \t\r\n\f\x00/[]<>(){}%"

    def __init__(self, data):
        self.data = data
        self.i = 0

    def _skip(self):
        while self.i < len(self.data):
            char = self.data[self.i:self.i + 1]
            if char in self._WHITESPACE:
                self.i += 1
            elif char == b"%":
                while self.i < len(self.data) and self.data[self.i:self.i + 1] not in b"\r\n":
                    self.i += 1
            else:
                return

    def token(self):
        self._skip()
        data = self.data
        if self.i >= len(data):
            return "eof", None
        char = data[self.i:self.i + 1]
        if char == b"/":
            start = self.i + 1
            self.i = start
            while self.i < len(data) and data[self.i:self.i + 1] not in self._DELIMITERS:
                self.i += 1
            return "name", data[start:self.i].decode("latin1")
        if char == b"(":
            return "str", self._literal()
        if char == b"<":
            if data[self.i:self.i + 2] == b"<<":
                self.i += 2
                return "dict_open", None
            return "str", self._hex()
        if char == b">":
            if data[self.i:self.i + 2] == b">>":
                self.i += 2
                return "dict_close", None
            self.i += 1
            return self.token()
        if char == b"[":
            self.i += 1
            return "arr_open", None
        if char == b"]":
            self.i += 1
            return "arr_close", None
        if char in b"+-.0123456789":
            start = self.i
            while self.i < len(data) and data[self.i:self.i + 1] in b"+-.0123456789":
                self.i += 1
            return "num", float(data[start:self.i])
        start = self.i
        while self.i < len(data) and data[self.i:self.i + 1] not in self._DELIMITERS:
            self.i += 1
        return "op", data[start:self.i].decode("latin1")

    def _literal(self):
        data = self.data
        self.i += 1
        depth = 1
        out = bytearray()
        while self.i < len(data):
            char = data[self.i:self.i + 1]
            self.i += 1
            if char == b"\\":
                nxt = data[self.i:self.i + 1]
                self.i += 1
                if nxt and nxt in b"01234567":
                    digits = nxt
                    while len(digits) < 3 and data[self.i:self.i + 1] in b"01234567":
                        digits += data[self.i:self.i + 1]
                        self.i += 1
                    out.append(int(digits, 8) & 0xFF)
                elif nxt == b"\r":
                    if data[self.i:self.i + 1] == b"\n":
                        self.i += 1
                elif nxt == b"\n":
                    pass
                else:
                    out.extend({b"n": b"\n", b"r": b"\r", b"t": b"\t",
                                b"b": b"\b", b"f": b"\f"}.get(nxt, nxt))
            elif char == b"(":
                depth += 1
                out.extend(char)
            elif char == b")":
                depth -= 1
                if not depth:
                    return bytes(out)
                out.extend(char)
            else:
                out.extend(char)
        return bytes(out)

    def _hex(self):
        end = self.data.find(b">", self.i)
        raw = re.sub(rb"[^0-9A-Fa-f]", b"", self.data[self.i + 1:end])
        self.i = end + 1
        if len(raw) % 2:
            raw += b"0"
        return bytes.fromhex(raw.decode("ascii"))

    def _array(self):
        items = []
        while True:
            kind, value = self.token()
            if kind in ("arr_close", "eof"):
                return items
            if kind == "dict_open":
                items.append(self._dict())
            elif kind == "arr_open":
                items.append(self._array())
            else:
                items.append(value)

    def _dict(self):
        mapping = {}
        while True:
            kind, value = self.token()
            if kind in ("dict_close", "eof"):
                return mapping
            if kind != "name":
                continue
            kind, item = self.token()
            if kind == "dict_open":
                mapping[value] = self._dict()
            elif kind == "arr_open":
                mapping[value] = self._array()
            else:
                mapping[value] = item

    def operations(self):
        """(operator, operands) for every operator in the stream."""
        operands = []
        while True:
            kind, value = self.token()
            if kind == "eof":
                return
            if kind == "op":
                yield value, operands
                operands = []
            elif kind == "dict_open":
                operands.append(self._dict())
            elif kind == "arr_open":
                operands.append(self._array())
            else:
                operands.append(value)


def _decode(raw, cmap):
    """The text of a CID string, through the font's ToUnicode map."""
    if cmap is None:
        return raw.decode("latin1")
    return "".join(cmap.get((raw[i] << 8) | raw[i + 1], "")
                   for i in range(0, len(raw) - 1, 2))


def _shown(operands):
    """The bytes a text-showing operator draws."""
    for value in reversed(operands):
        if isinstance(value, bytes):
            return value
        if isinstance(value, list):
            return b"".join(item for item in value if isinstance(item, bytes))
    return b""


def content_streams(path):
    """The decoded content stream of every page in the file."""
    with open(path, "rb") as handle:
        data = handle.read()
    objects = _objects(data)
    pages = [number for number in sorted(objects)
             if re.search(rb"/Type\s*/Page(?![s])", objects[number])]
    streams = []
    for page in pages:
        contents = re.search(rb"/Contents\s+(\d+)\s+0\s+R", objects[page])
        if contents is None:
            raise AssertionError("page object %d has no content stream" % page)
        streams.append(_stream(objects, int(contents.group(1))))
    return streams


def _cmap(path):
    """The document's ToUnicode map. The export writes one font, so one map."""
    with open(path, "rb") as handle:
        data = handle.read()
    objects = _objects(data)
    fonts = [number for number in sorted(objects)
             if re.search(rb"/Type\s*/Font", objects[number])]
    maps = []
    for font in fonts:
        reference = re.search(rb"/ToUnicode\s+(\d+)\s+0\s+R", objects[font])
        if reference is not None:
            maps.append(_stream(objects, int(reference.group(1))))
    if len(maps) != 1:
        raise AssertionError("the export writes one font with one ToUnicode map, "
                             "found %d" % len(maps))
    return _to_unicode_map(maps[0])


def actual_texts(path):
    """Every /ActualText in the page, in the order the page carries them."""
    found = []
    for content in content_streams(path):
        for operator, operands in _Reader(content).operations():
            if operator not in ("BDC", "DP"):
                continue
            properties = operands[1] if len(operands) > 1 else None
            if isinstance(properties, dict) and isinstance(properties.get("ActualText"), bytes):
                found.append(_utf16(properties["ActualText"].hex()))
    return found


def extracted_lines(path):
    """The lines a reader gets out of the file, /ActualText included."""
    cmap = _cmap(path)
    lines = []
    for content in content_streams(path):
        buffers = [[]]        # text collected so far, innermost span last
        actual = [None]       # the /ActualText in force for each span
        for operator, operands in _Reader(content).operations():
            if operator == "BDC":
                properties = operands[1] if len(operands) > 1 else None
                text = properties.get("ActualText") if isinstance(properties, dict) else None
                buffers.append([])
                actual.append(_utf16(text.hex()) if isinstance(text, bytes) else None)
            elif operator == "BMC":
                buffers.append([])
                actual.append(None)
            elif operator == "EMC":
                if len(buffers) > 1:
                    inside = buffers.pop()
                    marked = actual.pop()
                    # A span with /ActualText replaces the glyphs it encloses.
                    buffers[-1].append(marked if marked is not None else "".join(inside))
            elif operator in ("Tj", "'", '"'):
                buffers[-1].append(_decode(_shown(operands), cmap))
            elif operator == "TJ":
                buffers[-1].append(_decode(_shown(operands), cmap))
            elif operator == "BT":
                # Each text object is one drawn line; the break belongs to the
                # page, not to whichever span happens to be open.
                buffers[0].append("\n")
        lines.extend(line for line in "".join(buffers[0]).split("\n") if line.strip())
    return lines


def export(path, rows=None):
    exports.write_pdf(str(path), rows or FIXTURE)


def without_harfbuzz():
    """The same export on the shaping path this machine does not have."""
    return {"uharfbuzz": None}


class TextLayerTests(unittest.TestCase):
    def setUp(self):
        try:
            import fpdf  # noqa: F401
            import arabic_reshaper  # noqa: F401
            from bidi.algorithm import get_display  # noqa: F401
        except Exception:
            self.skipTest("PDF export needs fpdf2 and arabic-reshaper")
        self.folder = tempfile.mkdtemp()
        self.target = os.path.join(self.folder, "fixture.pdf")

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def test_each_drawn_line_carries_the_text_it_was_given(self):
        """The spans hold the fixture's own strings, in the order drawn."""
        for native in (True, False):
            with self.subTest(native=native):
                with patch.dict(sys.modules, {} if native else without_harfbuzz()):
                    export(self.target)
                spans = actual_texts(self.target)
                # One span per drawn line: a time stamp, then the cue, per row.
                self.assertEqual(spans[1::2], LOGICAL)
                self.assertEqual(len(spans), 2 * len(FIXTURE))

    def test_the_logical_text_comes_back(self):
        for native in (True, False):
            with self.subTest(native=native):
                with patch.dict(sys.modules, {} if native else without_harfbuzz()):
                    export(self.target)
                lines = extracted_lines(self.target)
                for cue in LOGICAL:
                    self.assertIn(cue, lines,
                                  "%r did not survive extraction (native=%s): %r"
                                  % (cue, native, lines))

    def test_without_the_text_layer_the_glyphs_come_back(self):
        """The bug this fixes, reproduced: the control the assertions need.

        With the spans turned off the export draws exactly what it drew
        before, and extraction gives the shaped glyphs back, so the test
        above is checking the text layer and not the fixture.
        """
        for native in (True, False):
            with self.subTest(native=native):
                with patch.dict(sys.modules, {} if native else without_harfbuzz()), \
                        patch.object(exports, "_pdf_actual_text", return_value=None):
                    export(self.target)
                lines = extracted_lines(self.target)
                for cue in LOGICAL:
                    self.assertNotIn(cue, lines,
                                     "%r came back with no text layer, so the "
                                     "assertions above prove nothing: %r" % (cue, lines))
                self.assertNotIn(MIXED, lines)
                # The cue comes back as the glyphs that were drawn: the same
                # letters, in the order the eye reads them rather than the
                # order the author typed them.
                cue = LOGICAL[0]
                drawn = unicodedata.normalize("NFKC", exports._shape(cue, "R"))
                self.assertEqual(unicodedata.normalize("NFKC", lines[1]), drawn)
                self.assertNotEqual(drawn, cue)

    def test_the_page_is_drawn_exactly_as_before(self):
        """The text layer adds markers and nothing else: same glyphs, same place."""
        marked = os.path.join(self.folder, "marked.pdf")
        plain = os.path.join(self.folder, "plain.pdf")
        export(marked)
        with patch.object(exports, "_pdf_actual_text", return_value=None):
            export(plain)
        before = content_streams(plain)
        after = content_streams(marked)
        self.assertEqual(len(before), len(after))
        for drawn_before, drawn_after in zip(before, after):
            self.assertEqual(_markers_removed(drawn_after), drawn_before)
            self.assertIn(b"/ActualText", drawn_after)


def _markers_removed(content):
    """The drawing operators, with the marked-content spans taken back out."""
    return b"\n".join(
        line for line in content.split(b"\n")
        if not line.startswith(b"/Span <</ActualText") and line != b"EMC")


POPPLER = shutil.which("pdftotext")


@unittest.skipUnless(POPPLER, "poppler's pdftotext is not installed here; it is "
                               "the only reader available that honours "
                               "/ActualText at all")
class PopplerTests(unittest.TestCase):
    """A reader that is not this test, on the same file.

    poppler reverses every right-to-left run on the way out, so it hands back a
    span's logical text back to front. That is poppler's own reordering, not
    the file's text: what this checks is that poppler now sees the author's
    characters (the lam-alef pair whole, no presentation forms) instead of the
    glyphs, in one order or the other.
    """

    def test_poppler_reads_the_authors_characters(self):
        folder = tempfile.mkdtemp()
        try:
            target = os.path.join(folder, "fixture.pdf")
            export(target)
            done = subprocess.run([POPPLER, "-enc", "UTF-8", target, "-"],
                                  capture_output=True, check=True)
            text = unicodedata.normalize(
                "NFC", "".join(char for char in done.stdout.decode("utf-8")
                               if unicodedata.category(char) != "Cf"))
            for cue in LOGICAL[:3]:
                self.assertTrue(cue in text or cue[::-1] in text,
                                "%r is not in what poppler read: %r" % (cue, text))
            # A cue that mixes the two scripts comes back with the Latin half
            # moved around the Arabic, so its halves are checked on their own.
            self.assertIn("Alexandria 2026", text)
        finally:
            shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
