# -*- coding: utf-8 -*-
"""Burn a cue over three backgrounds at the app's default style and measure it."""
import os

from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "audit")
FONT = os.path.join(ROOT, "fonts", "NotoSansArabic-Regular.ttf")
CUE = "الملف اللي إحنا بنتكلم عنه دلوقتي"
W, H = 1280, 720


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


def draw_cue(image, size, outline_pct, shadow=True):
    frame = image.copy()
    draw = ImageDraw.Draw(frame)
    font = ImageFont.truetype(FONT, size)
    stroke = max(1, int(round(size * outline_pct / 100.0)))
    box = draw.textbbox((0, 0), CUE, font=font, direction="rtl", stroke_width=stroke)
    width, height = box[2] - box[0], box[3] - box[1]
    x = (W - width) // 2 - box[0]
    y = H - height - 48 - box[1]
    if shadow:
        draw.text((x + 2, y + 2), CUE, font=font, fill="#000000",
                  direction="rtl", stroke_width=stroke, stroke_fill="#000000")
    draw.text((x, y), CUE, font=font, fill="#ffffff", direction="rtl",
              stroke_width=stroke, stroke_fill="#000000")
    return frame, (x, y, x + width, y + height), stroke


def draw_boxed(image, size, outline_px):
    """نفس النص بصندوق أسود ٥٠٪ وراه — الشكل اللي بيشتغل على أي مشهد."""
    frame = image.copy()
    layer = Image.new("RGBA", frame.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    font = ImageFont.truetype(FONT, size)
    box = draw.textbbox((0, 0), CUE, font=font, direction="rtl", stroke_width=outline_px)
    width, height = box[2] - box[0], box[3] - box[1]
    x = (W - width) // 2 - box[0]
    y = H - height - 48 - box[1]
    pad_x, pad_y = 18, 8
    draw.rectangle([x + box[0] - pad_x, y + box[1] - pad_y,
                    x + box[0] + width + pad_x, y + box[1] + height + pad_y],
                   fill=(0, 0, 0, 179))
    draw.text((x, y), CUE, font=font, fill="#ffffff", direction="rtl",
              stroke_width=outline_px, stroke_fill="#000000")
    return Image.alpha_composite(frame.convert("RGBA"), layer).convert("RGB"), \
        (x, y, x + width, y + height), outline_px


def band_stats(background, box):
    crop = background.crop(box).convert("L")
    values = list(crop.getdata())
    return min(values), sum(values) / len(values), max(values)


def ratio(luma):
    def channel(value):
        value = value / 255.0
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4
    return 1.05 / (channel(luma) + 0.05)


def main():
    os.makedirs(OUT, exist_ok=True)
    for name, make in (("light", light), ("dark", dark), ("busy", busy)):
        background = make()
        frame, box, stroke = draw_cue(background, 28, 3)
        frame.save(os.path.join(OUT, "burn_default_%s.png" % name))
        low, mean, high = band_stats(background, box)
        print("%-6s default 28px/3%%: stroke %dpx, band luma min %d mean %.0f max %d -> white text worst %.2f:1 best %.2f:1"
              % (name, stroke, low, mean, high, ratio(low), ratio(high)))
        better, box2, stroke2 = draw_boxed(background, 28, 1)
        better.save(os.path.join(OUT, "burn_better_%s.png" % name))
        low2, mean2, high2 = band_stats(background, box2)
        box_luma = mean2 * 0.30          # أسود ٧٠٪ فوق أفتح حتة في الشريط
        print("%-6s proposed 28px + 70%% black box: stroke %dpx, white on the box -> %.2f:1"
              % (name, stroke2, ratio(box_luma)))
        combo = Image.new("RGB", (W, H * 2), "#000000")
        combo.paste(frame, (0, 0))
        combo.paste(better, (0, H))
        combo.save(os.path.join(OUT, "burn_compare_%s.png" % name))


if __name__ == "__main__":
    main()
