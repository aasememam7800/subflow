# -*- coding: utf-8 -*-
"""كتابة ملفات ass وssa.

ده المكان الوحيد اللي بيكتب الصيغتين، وsubtitles.write_ass بينادي عليه،
فالملف اللي بيتكتب من التطبيق هو نفسه اللي بيتكتب من الاختبارات.

الفروق اللي بتوجع لو اتبدلت بين الصيغتين:
- ass (v4.00+): قسم [V4+ Styles]، والستايل 23 خانة، واللون &HAABBGGRR
  (00 في الأول معناها مش شفاف).
- ssa (v4.00): قسم [V4 Styles]، والستايل 18 خانة، واللون &HBBGGRR من غير
  شفافية، ومكان اللون التالت (TertiaryColour) هو لون الحدود.
- المحاذاة: ass بأرقام الكيباد (8 فوق في النص، 2 تحت في النص)، وssa بالأرقام
  القديمة (6 فوق في النص، 2 تحت في النص). لو استخدمنا رقم ass في ملف ssa
  السطر بيطلع في مكان غلط.
- الأحداث: ass بتبدأ بـ Dialogue: 0، وssa بـ Dialogue: Marked=0.

العربي: المحاذاة 2 (تحت في النص) صح للاتجاهين، واللي بيفرق هو خانة الترميز
(Encoding) في الستايل: 178 للنص العربي زي ما VSFilter متوقع، و1 لغيره.
libass بيسيب الخانة دي، فمفيش ضرر لو النص اتفرّج عليه بـ ffmpeg.
"""

import unicodedata

from atomic_write import atomic_write

# علامة اتجاه من غير عرض: بتتضاف في آخر السطر لما آخر حرف محايد (رقم أو قوس
# أو كلمة لاتينية) بعد نص عربي، عشان libass ما يقلبش ترتيب القوس.
RLM = "\u200f"

# ترميز الحروف في الستايل: 178 = عربي، 1 = لاتيني.
ARABIC_ENCODING = 178
DEFAULT_ENCODING = 1

# خانات الستايل في كل صيغة، بالترتيب اللي الصيغة بتطلبه.
ASS_STYLE_FORMAT = (
    "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
    "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
    "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
    "MarginL, MarginR, MarginV, Encoding"
)
ASS_EVENT_FORMAT = (
    "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"
)
SSA_STYLE_FORMAT = (
    "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
    "TertiaryColour, BackColour, Bold, Italic, BorderStyle, Outline, Shadow, "
    "Alignment, MarginL, MarginR, MarginV, AlphaLevel, Encoding"
)
SSA_EVENT_FORMAT = (
    "Format: Marked, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"
)


# ---------- التوقيت ----------

def ass_time(seconds):
    """h:mm:ss.cc — الساعات رقم واحد، والأجزاء من المية."""
    total = int(round(max(0.0, float(seconds)) * 100))
    hours, total = divmod(total, 360000)
    minutes, total = divmod(total, 6000)
    secs, centis = divmod(total, 100)
    return "%d:%02d:%02d.%02d" % (hours, minutes, secs, centis)


def ssa_time(seconds):
    """نفس صيغة ass بالظبط: الصيغتين بيكتبوا h:mm:ss.cc."""
    return ass_time(seconds)


# ---------- اللون ----------

def _hex6(color):
    """#RRGGBB → RRGGBB، وأي حاجة غلط بترجع أبيض (زي القديم)."""
    value = str(color).lstrip("#")
    if len(value) != 6:
        return "FFFFFF"
    try:
        int(value, 16)
    except ValueError:
        return "FFFFFF"
    return value


def ass_colour(color):
    """&HAABBGGRR: شفافية 00 (مش شفاف) وبعدها الأزرق فالأخضر فالأحمر."""
    value = _hex6(color)
    return "&H00%s%s%s" % (value[4:6], value[2:4], value[0:2])


def ssa_colour(color):
    """&HBBGGRR: الصيغة القديمة مفيهاش خانة شفافية خالص."""
    value = _hex6(color)
    return "&H%s%s%s" % (value[4:6], value[2:4], value[0:2])


# ---------- العربي ----------

def is_arabic_char(char):
    """حرف من نطاقات العربي؟ (زي اللي في subtitles، عشان القاعدة تفضل واحدة)"""
    point = ord(char)
    return (0x0600 <= point <= 0x06FF or 0x0750 <= point <= 0x077F
            or 0x08A0 <= point <= 0x08FF or 0xFB50 <= point <= 0xFDFF
            or 0xFE70 <= point <= 0xFEFF)


def is_rtl_text(text):
    """فيه حرف عربي واحد على الأقل؟"""
    return any(is_arabic_char(char) for char in str(text or ""))


def needs_rtl_mark(text):
    """السطر عربي وبينتهي بحاجة محايدة (رقم أو قوس أو حرف لاتيني)؟

    نفس قاعدة subtitles.needs_rtl_mark بالظبط. فيه اختبار بيتأكد إن الاتنين
    بيدّوا نفس النتيجة على نفس السطور، عشان لو القاعدة اتغيّرت في مكان
    تفضل واحدة.
    """
    value = str(text or "").strip()
    if not value:
        return False
    if not is_rtl_text(value):
        return False
    for char in reversed(value):
        if char.isspace() or unicodedata.combining(char):
            continue
        return not is_arabic_char(char)
    return False


def _encoding_for(rows, encoding=None):
    """178 لو فيه سطر عربي، وإلا 1. القيمة اللي المستدعي بيدّيها بتغلب."""
    if encoding is not None:
        return int(encoding)
    for row in rows or []:
        if len(row) > 2 and is_rtl_text(row[2]):
            return ARABIC_ENCODING
    return DEFAULT_ENCODING


# ---------- تنضيف النص ----------

# الحروف اللي بعد الشرطة المايلة بتتفسّر أمر: \\N سطر جديد، \\n مسافة، \\h
# مسافة مش بتنكسر. أي حاجة تانية بتفضل زي ما هي (اتأكد بالحرق الفعلي،
# tests/test_ass_writer.py فيه نفس الحالات).
_ESCAPE_LETTERS = "Nnh"

# حرف من غير عرض بيتحط بين الشرطة والحرف اللي بعدها عشان التسلسل ما يتفسّرش.
# مضاعفة الشرطة نفسها مش بتنفع: libass بيرسم الاتنين.
ZWSP = "\u200b"


def _guard_backslashes(line):
    """يمنع \\N و\\n و\\h اللي جوه نص المستخدم إنها تتحوّل لأوامر."""
    if "\\" not in line:
        return line
    out = []
    for position, char in enumerate(line):
        out.append(char)
        if (char == "\\" and position + 1 < len(line)
                and line[position + 1] in _ESCAPE_LETTERS):
            out.append(ZWSP)
    return "".join(out)


def escape_text(text, rtl_marks=False):
    """ينضّف نص كارت ويحوّله للحاجة اللي تتكتب في خانة Text.

    - \\r\\n و\\r بيتحوّلوا \\n.
    - السطر الجديد بيبقى \\N (سطر جديد صريح في الصيغتين).
    - الشرطة المايلة اللي بعدها N أو n أو h بتاخد ZWSP بعدها، عشان النص يتفرّج
      عليه زي ما هو وما يتفسّرش كسطر جديد أو مسافة.
    - الأقواس { } بتتكتب \\{ و\\} عشان ما تفتحش بلوك أوامر.
    - الفاصلة مش محتاجة حاجة: خانة Text هي الأخيرة في السطر.
    - لو rtl_marks: السطر اللي محتاج علامة اتجاه بياخد RLM في آخره.
    """
    body = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    out = []
    for line in body.split("\n"):
        line = _guard_backslashes(line)
        line = line.replace("{", "\\{").replace("}", "\\}")
        if rtl_marks and needs_rtl_mark(line):
            line = line + RLM
        out.append(line)
    return "\\N".join(out)


# ---------- الستايل ----------

def _is_top(position):
    return str(position or "").strip().lower() in ("top", "أعلى")


def ass_alignment(position):
    """أرقام الكيباد: 8 فوق في النص، 2 تحت في النص."""
    return 8 if _is_top(position) else 2


def ssa_alignment(position):
    """الأرقام القديمة: 6 فوق في النص، 2 تحت في النص."""
    return 6 if _is_top(position) else 2


def ass_style_line(font="Arial", size=None, color="#FFFFFF", outline=2,
                   position="Bottom", encoding=DEFAULT_ENCODING, box=False,
                   margins=(30, 30, 30)):
    """سطر Style بترتيب خانات ass (v4.00+).

    BorderStyle=3 مع BackColour شبه شفاف: الصندوق هو اللي بيضمن القراءة على
    مشهد فاتح. الحدود لوحدها مش كفاية — نص أبيض على خلفية فاتحة بيقف على
    ١.٣:١ حتى لو الحدود ٣ بكسل، لأن جوه الحرف نفسه أبيض على أبيض. الصندوق
    بيخلي النص على أسود ٥٠٪ مهما كان اللي تحته.
    """
    if size is None:
        # الرقم في مكان واحد: نفس الثابت اللي البانل والحرق والمعاينة بيقروا منه.
        from subtitles import DEFAULT_FONT_SIZE
        size = DEFAULT_FONT_SIZE
    border = 3 if box else 1
    back = "&H4D000000" if box else "&H00000000"
    return ("Style: Default,%s,%d,%s,&H00FFFFFF,%s,%s,"
            "0,0,0,0,100,100,0,0,%d,%d,0,%d,%d,%d,%d,%d"
            % (font or "Arial", int(size), ass_colour(color), ass_colour("#000000"),
               back, border, int(outline), ass_alignment(position),
               int(margins[0]), int(margins[1]), int(margins[2]), int(encoding)))


def ssa_style_line(font="Arial", size=None, color="#FFFFFF", outline=2,
                   position="Bottom", encoding=DEFAULT_ENCODING):
    """سطر Style بترتيب خانات ssa (v4.00): 18 خانة، ومكان الحدود TertiaryColour."""
    if size is None:
        # الرقم في مكان واحد: نفس الثابت اللي البانل والحرق والمعاينة بيقروا منه.
        from subtitles import DEFAULT_FONT_SIZE
        size = DEFAULT_FONT_SIZE
    return ("Style: Default,%s,%d,%s,%s,%s,&H000000,0,0,1,%d,0,%d,30,30,30,0,%d"
            % (font or "Arial", int(size), ssa_colour(color), ssa_colour(color),
               ssa_colour("#000000"), int(outline), ssa_alignment(position),
               int(encoding)))


# ---------- الكتابة ----------

def _write(path, lines):
    with atomic_write(path, encoding="utf-8-sig", newline="\r\n") as handle:
        handle.write("\n".join(lines))
    return None


def write_ass(path, rows, font="Arial", size=None, color="#FFFFFF",
              outline=2, position="Bottom", rtl_marks=False, encoding=None,
              play_res=(384, 288), margins=(30, 30, 30), wrap_style=0):
    """يكتب ملف ass (v4.00+). نفس واجهة write_srt: (المسار، السطور) وخلاص.

    play_res وmargins وwrap_style موجودين عشان المعاينة والتصدير يقدروا
    يطلبوا نفس الكادر اللي الحرق بيرسمه، من غير ما يكتبوا ملف تاني: الكاتب
    ده هو الكاتب الوحيد، والقيم الافتراضية هي اللي كان الكود بيحطها بنفسه.
    """
    if size is None:
        # الرقم في مكان واحد: نفس الثابت اللي البانل والحرق والمعاينة بيقروا منه.
        from subtitles import DEFAULT_FONT_SIZE
        size = DEFAULT_FONT_SIZE
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        "WrapStyle: %d" % int(wrap_style),  # 0 = لف ذكي: فواصلنا الصريحة تفضل، والطويل بيتلفّ
        "ScaledBorderAndShadow: yes",
        "PlayResX: %d" % int(play_res[0]),
        "PlayResY: %d" % int(play_res[1]),
        "",
        "[V4+ Styles]",
        ASS_STYLE_FORMAT,
        ass_style_line(font, size, color, outline, position,
                       _encoding_for(rows, encoding), margins=margins),
        "",
        "[Events]",
        ASS_EVENT_FORMAT,
    ]
    for start, end, text in rows:
        lines.append("Dialogue: 0,%s,%s,Default,,0,0,0,,%s"
                     % (ass_time(start), ass_time(end),
                        escape_text(text, rtl_marks)))
    return _write(path, lines)


def write_ssa(path, rows, font="Arial", size=None, color="#FFFFFF",
              outline=2, position="Bottom", rtl_marks=False, encoding=None):
    """يكتب ملف ssa (v4.00 القديمة). نفس واجهة write_ass بالظبط."""
    if size is None:
        # الرقم في مكان واحد: نفس الثابت اللي البانل والحرق والمعاينة بيقروا منه.
        from subtitles import DEFAULT_FONT_SIZE
        size = DEFAULT_FONT_SIZE
    lines = [
        "[Script Info]",
        "ScriptType: v4.00",
        "Collisions: Normal",
        "PlayResX: 384",
        "PlayResY: 288",
        "Timer: 100.0000",
        "",
        "[V4 Styles]",
        SSA_STYLE_FORMAT,
        ssa_style_line(font, size, color, outline, position,
                       _encoding_for(rows, encoding)),
        "",
        "[Events]",
        SSA_EVENT_FORMAT,
    ]
    for start, end, text in rows:
        lines.append("Dialogue: Marked=0,%s,%s,Default,,0,0,0,,%s"
                     % (ssa_time(start), ssa_time(end),
                        escape_text(text, rtl_marks)))
    return _write(path, lines)
