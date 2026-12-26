# -*- coding: utf-8 -*-
"""ملف الـASS اللي بيتصدّر للشخص لازم يكون الملف اللي الحرق بيرسمه.

الكاتب الوحيد للصيغتين هو `ass_writer`، وdocstring بتاعه بيقول كده، وبيحط
خانة الترميز 178 على النص العربي. `subtitles.write_ass` (المعاينة والتصدير)
كان بيبني هيدر تاني بنفسه: الترميز مكتوب فيه `1`، والأقواس `{ }` بتتكتب زي
ما هي. يعني ملف العربي اللي الشخص بياخده بيتفتح في مشغّل ويندوز على ترميز
لاتيني، والكلمة اللي بين قوسين تختفي من المعاينة لأن libass بيقراها بلوك
أوامر - والحرب كان بيهرّبها.

الاختبارات دي بتقرا الملف اللي اتكتب، مش ثابت في المصدر:

1. خانة الترميز في هيدر الملف المصدَّر 178 على العربي و1 على اللاتيني.
2. الملف المصدَّر هو نفسه ملف `ass_writer` من نفس السطور، بايت ببايت.
3. الأقواس مهرّبة في الملف المصدَّر.
4. التصدير بيمر على الكاتب الوحيد - شيل التفويض بيحوّل الاختبار ده أحمر.
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import ass_writer  # noqa: E402
import subtitles  # noqa: E402
import video_clean  # noqa: E402

ARABIC_ROWS = [[1.0, 2.5, "مرحبا {hello} world"]]
LATIN_ROWS = [[1.0, 2.5, "Hello {name} world"]]
SETTINGS = {"font_name": "Arial", "font_size": 28, "font_color": "White",
            "outline": 2, "position": "Bottom"}


def _style_line(path):
    with open(path, "rb") as handle:
        text = handle.read().decode("utf-8-sig", "replace")
    for line in text.splitlines():
        if line.startswith("Style:"):
            return line
    raise AssertionError("the exported file has no Style line: %r" % text[:200])


def _encoding(path):
    """خانة الترميز من الملف نفسه: آخر خانة في سطر الستايل."""
    return int(_style_line(path).rsplit(",", 1)[-1])


def _exported(rows, folder, name="export.ass"):
    """الملف اللي بيتصدّر، من نفس المسار اللي البرنامج بيكتب بيه."""
    path = os.path.join(folder, name)
    video_clean.write_ass_file(path, rows, dict(SETTINGS))
    return path


def _burn_writer(rows, folder, name="burn.ass"):
    """نفس الملف من الكاتب الوحيد، بنفس القيم اللي مسار التصدير حسبها."""
    path = os.path.join(folder, name)
    ass_writer.write_ass(path, rows, font=SETTINGS["font_name"],
                         size=SETTINGS["font_size"],
                         color="#FFFFFF",
                         outline=subtitles.outline_width(SETTINGS["outline"]),
                         position=SETTINGS["position"])
    return path


def test_the_exported_file_says_arabic_in_its_own_header():
    """الملف اللي الشخص بياخده: 178 في خانته، مش ثابت في المصدر."""
    folder = tempfile.mkdtemp()
    assert _encoding(_exported(ARABIC_ROWS, folder)) == 178, _style_line(
        os.path.join(folder, "export.ass"))


def test_latin_text_keeps_the_latin_charset():
    """والاتجاه التاني: القاعدة مش «178 دايمًا»."""
    folder = tempfile.mkdtemp()
    assert _encoding(_exported(LATIN_ROWS, folder)) == 1


def test_the_exported_file_is_the_burn_writers_file_byte_for_byte():
    """ملف واحد من نفس السطور، مش ملفين متشابهين."""
    folder = tempfile.mkdtemp()
    exported = open(_exported(ARABIC_ROWS, folder), "rb").read()
    burned = open(_burn_writer(ARABIC_ROWS, folder), "rb").read()
    assert exported == burned, (
        "the exported file and the burn writer's file differ: %r vs %r"
        % (exported.decode("utf-8-sig", "replace")[:400],
           burned.decode("utf-8-sig", "replace")[:400]))


def test_braces_are_escaped_in_the_exported_file():
    """{hello} في ملف التصدير لازم تكون مهرّبة، وإلا libass بيسيبها."""
    folder = tempfile.mkdtemp()
    path = _exported(ARABIC_ROWS, folder)
    with open(path, "rb") as handle:
        text = handle.read().decode("utf-8-sig", "replace")
    assert "\\{hello\\}" in text, text[-200:]
    assert "{hello}" not in text.replace("\\{hello\\}", ""), text[-200:]


def test_the_export_goes_through_the_single_writer(monkeypatch=None):
    """التفويض نفسه: شيله يبقى في كاتب تاني بيكتب ملف تاني."""
    calls = []
    original = ass_writer.write_ass

    def spy(path, rows, *args, **kwargs):
        calls.append((path, list(rows)))
        return original(path, rows, *args, **kwargs)

    ass_writer.write_ass = spy
    try:
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "delegated.ass")
        subtitles.write_ass(path, ARABIC_ROWS, font="Arial", size=28)
    finally:
        ass_writer.write_ass = original
    assert calls, "subtitles.write_ass wrote the file without the single writer"
    assert os.path.exists(path)


def test_the_preview_settings_reach_the_writer():
    """الكادر والهوامش واللف اللي المعاينة بتطلبها بتوصل للكاتب."""
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "vertical.ass")
    subtitles.write_ass(path, ARABIC_ROWS, font="Arial", size=28,
                        play_res=(1080, 1920), margins=(12, 34, 56),
                        wrap_style=2)
    with open(path, "rb") as handle:
        text = handle.read().decode("utf-8-sig", "replace")
    assert "PlayResX: 1080" in text and "PlayResY: 1920" in text, text[:300]
    assert "WrapStyle: 2" in text, text[:300]
    assert _style_line(path).endswith(",12,34,56,178"), _style_line(path)


def test_a_top_position_still_lands_on_alignment_eight():
    """المرور العمودي بيطلب Top، والكاتب الجديد لازم يحطّها 8 زي الأول.

    المحاذاة في ass أرقام كيباد (8 فوق في النص، 2 تحت)، والقيمة دي كانت
    بتتحسب في الهيدر القديم. دلوقتي بتتحسب في الكاتب الوحيد، والفحص بيقراها
    من الملف - الديف بيوري إن الاتنين متساويين، والاختبار ده بيثبّتها.
    """
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "top.ass")
    subtitles.write_ass(path, ARABIC_ROWS, font="Arial", size=28, position="Top")
    fields = _style_line(path).split(",")
    # Name, Fontname, Fontsize, Primary, Secondary, Outline, Back, Bold, Italic,
    # Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline,
    # Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
    assert fields[18] == "8", _style_line(path)
    bottom = os.path.join(folder, "bottom.ass")
    subtitles.write_ass(bottom, ARABIC_ROWS, font="Arial", size=28, position="Bottom")
    assert _style_line(bottom).split(",")[18] == "2", _style_line(bottom)


def test_a_literal_false_call_is_refused_rather_than_ignored():
    """باراميتر ميّت بيغيّر معناه في صمت فخّ: `literal=False` بيرفض.

    الكاتب الوحيد بيهرّب دايمًا. اللي يمرّر `literal=False` كان هياخد ملفًا
    مهرّبًا وهو فاكر إنه طلب غير كده، فالنداء ده بيرمي بدل ما يتجاهل.
    """
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "refused.ass")
    try:
        subtitles.write_ass(path, ARABIC_ROWS, literal=False)
    except ValueError as error:
        assert "literal" in str(error), error
    else:
        raise AssertionError("literal=False was accepted; the file %s exists: %s"
                             % (path, os.path.exists(path)))
