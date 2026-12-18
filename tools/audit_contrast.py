# -*- coding: utf-8 -*-
"""Contrast audit of the interface stylesheet, in both themes.

The numbers come from the same stylesheet Qt is given (theme.stylesheet), with
the $tokens already resolved, so a colour here is the colour on screen. A rule
that sets a text colour but no background is measured against every surface it
can sit on, and the worst one is reported.

    python3 tools/audit_contrast.py [--all]
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from subflow_qt import theme  # noqa: E402

FLOOR = 4.5
SURFACES = ("bg", "card", "panel")
THEMES = (("dark", True), ("light", False))


def _channel(value):
    value = value / 255.0
    return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4


def luminance(hex_color):
    text = hex_color.lstrip("#")
    red, green, blue = (int(text[index:index + 2], 16) for index in (0, 2, 4))
    return 0.2126 * _channel(red) + 0.7152 * _channel(green) + 0.0722 * _channel(blue)


def contrast(first, second):
    a, b = luminance(first), luminance(second)
    if a < b:
        a, b = b, a
    return (a + 0.05) / (b + 0.05)


def rules(text):
    """(selector, {property: value}) for every block in the stylesheet."""
    out = []
    for block in re.finditer(r"([^{}]+)\{([^{}]*)\}", text):
        selector = " ".join(block.group(1).split())
        body = {}
        for piece in block.group(2).split(";"):
            if ":" not in piece:
                continue
            name, value = piece.split(":", 1)
            body[name.strip().lower()] = value.strip()
        if selector and body:
            out.append((selector, body))
    return out


def line_of(selector, source):
    head = selector.split()[0].split(":")[0].split("[")[0]
    for number, line in enumerate(source.splitlines(), 1):
        if head and head in line:
            return number
    return 0


def audit(dark):
    values = theme.palette(dark)
    text = theme.stylesheet(dark)
    source = open(theme.__file__, encoding="utf-8").read()
    found = []
    for selector, body in rules(text):
        color = body.get("color", "")
        if not color.startswith("#"):
            continue
        own = body.get("background", "")
        if own.startswith("#"):
            candidates = [own]
        else:
            candidates = [values[name] for name in SURFACES]
        worst = min(candidates, key=lambda surface: contrast(color, surface))
        found.append((contrast(color, worst), selector, color, worst,
                      line_of(selector, source)))
    return sorted(found)


def main():
    show_all = "--all" in sys.argv
    for name, dark in THEMES:
        rows = audit(dark)
        under = [row for row in rows if row[0] < FLOOR]
        print("== %s theme: %d text rules, %d under %.1f:1"
              % (name, len(rows), len(under), FLOOR))
        print("  %-6s %-9s %-9s %-5s %s" % ("ratio", "colour", "on", "line", "selector"))
        for ratio, selector, color, surface, line in rows:
            if ratio >= FLOOR and not show_all:
                continue
            print("  %-6.2f %-9s %-9s %-5d %s" % (ratio, color, surface, line, selector[:64]))


if __name__ == "__main__":
    main()
