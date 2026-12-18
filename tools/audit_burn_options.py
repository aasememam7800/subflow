# -*- coding: utf-8 -*-
"""Five burn styles on the same cue and backgrounds: contrast and picture cost."""
import os

from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "audit")
FONT = os.path.join(ROOT, "fonts", "NotoSansArabic-Regular.ttf")
CUE = "الملف اللي إحنا بنتكلم عنه دلوقتي"
W, H = 1280, 720
SIZE = 28

VARIANTS = (
    ("baseline 28px / 3% outline (1px)", dict(outline=1)),
    ("white, no box, 4px outline", dict(outline=4)),
    ("white, no box, 6px outline", dict(outline=6)),
    ("white on 50% black box", dict(box=128, outline=0)),
    ("white on 70% black box", dict(box=179, outline=0)),
)


def light():
    image = Image.new("RGB", (W, H), "#f4f1ea")
    draw = ImageDraw.Draw(image)
    for step in range(0, H, 4):
        shade = 244 - int(18 * step / H)
        draw.rectangle([0, step, W, step + 4], fill=(shade, shade - 3, shade - 8))
    draw.rectangle([120, 90, 700, 420], fill="#ffffff")
    draw.rectangle([740, 160, 1180, 500], fill="#e8e2d6")
    return image


def dark():
    image = Image.new("RGB", (W, H), "#0e1114")
    draw = ImageDraw.Draw(image)
    for step in range(0, H, 4):
        shade = 14 + int(26 * step / H)
        draw.rectangle([0, step, W, step + 4], fill=(shade, shade + 4, shade + 7))
    draw.ellipse([160, 120, 520, 480], fill="#1b2530")
    draw.rectangle([720, 200, 1160, 470], fill="#151d26")
    return image


def busy():
    image = Image.new("RGB", (W, H), "#404040")
    pixels = image.load()
    for y in range(H):
        for x in range(0, W, 2):
            value = ((x * 7 + y * 13) % 160) + 60
            pixels[x, y] = (value, (value * 3) % 200, 255 - value)
    return image.filter(ImageFilter.GaussianBlur(1.2))


def draw(image, outline=1, box=0):
    frame = image.copy()
    layer = Image.new("RGBA", frame.size, (0, 0, 0, 0))
    pen = ImageDraw.Draw(layer)
    font = ImageFont.truetype(FONT, SIZE)
    metrics = pen.textbbox((0, 0), CUE, font=font, direction="rtl", stroke_width=outline)
    width, height = metrics[2] - metrics[0], metrics[3] - metrics[1]
    x = (W - width) // 2 - metrics[0]
    y = H - height - 48 - metrics[1]
    box_rect = None
    if box:
        pad_x, pad_y = 18, 8
        box_rect = (x + metrics[0] - pad_x, y + metrics[1] - pad_y,
                    x + metrics[0] + width + pad_x, y + metrics[1] + height + pad_y)
        pen.rectangle(box_rect, fill=(0, 0, 0, box))
    pen.text((x, y), CUE, font=font, fill="#ffffff", direction="rtl",
             stroke_width=outline, stroke_fill="#000000")
    frame = Image.alpha_composite(frame.convert("RGBA"), layer).convert("RGB")
    return frame, box_rect, (x + metrics[0], y + metrics[1],
                             x + metrics[0] + width, y + metrics[1] + height)


def ratio(luma):
    def channel(value):
        value = value / 255.0
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4
    return 1.05 / (channel(luma) + 0.05)


def changed_fraction(background, frame):
    before = background.convert("L").load()
    after = frame.convert("L").load()
    changed = 0
    for y in range(H):
        for x in range(W):
            if abs(before[x, y] - after[x, y]) > 8:
                changed += 1
    return changed / float(W * H)


def band_max(background, box_rect):
    crop = background.crop(box_rect).convert("L")
    return max(list(crop.getdata()))


def main():
    os.makedirs(OUT, exist_ok=True)
    for name, make in (("light", light), ("dark", dark), ("busy", busy)):
        background = make()
        panels = []
        print("== %s background" % name)
        print("   %-34s %-9s %-10s %s" % ("variant", "worst:1", "covers", "note"))
        for title, spec in VARIANTS:
            frame, box_rect, glyph = draw(background, **spec)
            behind = band_max(background, glyph)
            alpha = spec.get("box", 0)
            if alpha:
                behind = behind * (1.0 - alpha / 255.0)
            worst = ratio(behind)
            covers = changed_fraction(background, frame)
            note = ("box %.2f%% of frame" % (100.0 * (box_rect[2] - box_rect[0])
                                             * (box_rect[3] - box_rect[1]) / (W * H))
                    if box_rect else "no box")
            print("   %-34s %-9.2f %-10s %s" % (title, worst, "%.2f%%" % (covers * 100), note))
            crop = frame.crop((0, 430, W, H))
            canvas = Image.new("RGB", (W, crop.height + 26), "#000000")
            canvas.paste(crop, (0, 26))
            ImageDraw.Draw(canvas).text((12, 6), title, fill="#ffffff")
            panels.append(canvas)
        sheet = Image.new("RGB", (W, sum(panel.height for panel in panels)), "#000000")
        offset = 0
        for panel in panels:
            sheet.paste(panel, (0, offset))
            offset += panel.height
        sheet.save(os.path.join(OUT, "burn_options_%s.png" % name))


if __name__ == "__main__":
    main()
