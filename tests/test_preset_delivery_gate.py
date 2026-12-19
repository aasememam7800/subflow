# -*- coding: utf-8 -*-
"""بوابة التسليم لازم توافق منسّق التخطيط، مش تبقى أقسى منه.

الاختبار الأساسي هنا مش «التصدير شغال». التصدير شغال لوحده في
tests/test_vertical_output.py. اللي بيتقاس هنا حاجة تانية: الملف اللي
المنسّق طلّعه، والفحص اللي بيقرر إذا كان ينفع يتسلّم، لازم يتفقوا. يعني لو
بوابة أقسى من التخطيط، الاختبار يفشل عندنا — مش عند المستخدم بعد ما يكون
صدّر الملف.

عشان كده الاختبار بيعمل اللي التطبيق بيعمله بالظبط: بيصدّر عيّنة بكل قالب
منصّة موجود، وبيشغّل delivery_qa.check_delivery على الملف اللي طلع، وبيطلب
PASS. ومفيش «قالب ممثّل»: القايمة كلها بتتلف، ومجموع اللي اتجرّب بيتقارن
بـvertical_output.PLATFORMS نفسه، فأي قالب جديد بيفشل الاختبار لحد ما يتغطى.

والتاني: عدد السطور وعرض السطر وسرعة القراءة مالهمش رقم تاني في أي ملف.
التقرير والفحص بيقروا من subtitles.CaptionLayout، والاختبارات دي بتقف على
الحد بالظبط (عند الحد يعدّي، وبعده بواحد يفشل) لأن الفحص اللي بيتجرب في
الحالة الواضحة بس بيعدّي الملفات اللي على الحافة.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import delivery_qa
import langs
import qc
import subtitles
import translation_qa
import vertical_output
import video_clean

REVIEW = json.loads((Path(__file__).parent / "fixtures" / "vertical_output_review.json")
                    .read_text(encoding="utf-8"))

SAMPLE = "Look closely at the frame!"


def _tools():
    """ffmpeg/ffprobe زي ما التطبيق بيلاقيهم. غيابهم فشل صريح مش تخطٍّ صامت."""
    ffmpeg, ffprobe = video_clean.tool_path("ffmpeg"), video_clean.tool_path("ffprobe")
    assert ffmpeg and ffprobe, "this gate needs FFmpeg/ffprobe, as the export does"
    return ffmpeg, ffprobe


def _clip(base, ffmpeg, duration=1):
    video = Path(base) / "wide clip.mp4"
    subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i",
                    "color=c=0x183248:s=320x180:r=4:d=%d" % duration,
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(video)],
                   check=True, capture_output=True, timeout=60)
    return str(video)


def _export(base, ffmpeg, style, cues, duration=1):
    """التصدير الرأسي زي ما الصفحة بتناديه: burn_vertical، ونفس التخطيط."""
    srt = Path(base) / "sample.srt"
    subtitles.write_srt(srt, cues, newline="\n")
    video = _clip(base, ffmpeg, duration)
    layout = vertical_output.caption_layout(style)
    job = {"cancel": threading.Event(), "proc": None}
    with mock.patch.multiple(video_clean, OUT_DIR=str(Path(base) / "output"),
                             WORK_DIR=str(Path(base) / "work")):
        target, rows, measured, burn_layout = video_clean.burn_vertical(
            video, str(srt), job, lambda _status: None, style)
    # التخطيط اللي التصدير رجّعه هو اللي بيتفحص بيه، مش نسخة هنا
    return target, rows, measured, burn_layout, str(srt)


def _report(target, srt, layout, rows, measured):
    """نفس اللي الصفحة بتعمله: الفحص بياخد التخطيط اللي الملف اتحرق بيه."""
    ffmpeg, ffprobe = _tools()
    return delivery_qa.check_delivery(
        target, srt, layout=layout, rendered_rows=rows,
        rendered_rails=(layout.left, vertical_output.WIDTH - layout.right, measured),
        ffmpeg=ffmpeg, ffprobe=ffprobe)


def _check(report, check_id):
    return next(item for item in report["checks"] if item["id"] == check_id)


def _rows(lines, text=None):
    """صف جاهز بعد التخطيط: السطور اللي بتتحرق فعلًا."""
    body = text if text is not None else "\n".join("line %d" % (n + 1) for n in range(lines))
    return [[0.0, 1.0, body]]


# ---------- التصدير الحقيقي، كل قالب منصّة ----------

def test_every_preset_exports_a_file_the_delivery_check_accepts():
    """القالب اللي التخطيط بيقبله لازم الفحص يقبله كمان — لكل القوالب."""
    ffmpeg, _ffprobe = _tools()
    exercised = set()
    for key in sorted(vertical_output.PLATFORMS):
        style = vertical_output.preset(key)
        with tempfile.TemporaryDirectory() as base:
            target, rows, measured, layout, srt = _export(
                base, ffmpeg, style, [(0.0, 2.0, SAMPLE)], duration=2)
            report = _report(target, srt, layout, rows, measured)
            lines = _check(report, "lines")
            assert report["verdict"] == delivery_qa.VERDICT_PASS, (
                key, report["verdict"],
                [(item["id"], item["status"]) for item in report["checks"]
                 if item["status"] != delivery_qa.PASS])
            # التقرير بيعرض رقم التخطيط نفسه، مش رقم من عنده.
            assert report["profile"]["lines_max"] == layout.max_lines, key
            assert lines["limit"] == layout.max_lines, key
            assert report["profile"]["cps_max"] == layout.cps, key
            exercised.add(key)
    # القايمة كلها اتجرّبت، مش قالب واحد ممثّل.
    assert exercised == set(vertical_output.PLATFORMS), (
        sorted(set(vertical_output.PLATFORMS) - exercised))


def test_three_line_vertical_cue_passes_both_gates():
    """الحالة الكورية: ثلاث سطور بتطلع من المنسّق، والفحص ما يرفضهاش.

    ده كان العطل الأصلي — كارت بيتعرض في ثلاث سطور وبيترفض لأنه «أربعة».
    الملف هنا حقيقي، والفحص هو فحص التطبيق، وحد السطور بييجي من التخطيط.
    """
    ffmpeg, _ffprobe = _tools()
    style = vertical_output.preset("tiktok")
    fixture = REVIEW["korean_tiktok"]
    with tempfile.TemporaryDirectory() as base:
        target, rows, measured, layout, srt = _export(
            base, ffmpeg, style, [(0.0, 3.8, fixture["cue"])], duration=4)
        assert len(rows[0][2].splitlines()) == 3, rows[0][2]
        assert layout.max_lines == 3, layout.max_lines
        report = _report(target, srt, layout, rows, measured)
        # الحكم الكامل هنا مش مضمون على كل ماكينة: فحص الحروف (glyphs) بيرسم
        # الحروف بخط الماكينة، وماكينة من غير خط كوري بترفض الحبر كله. اللي
        # بيتقاس هنا بالظبط هو حد السطور: الملف اللي المنسّق طلّعه بثلاث سطور
        # لازم الفحص يقبله بحد ٣، مش ٢.
        assert _check(report, "lines")["limit"] == layout.max_lines
        assert _check(report, "lines")["status"] == delivery_qa.PASS
        assert _check(report, "caption_rails")["status"] == delivery_qa.PASS
        assert _check(report, "speed")["status"] == delivery_qa.PASS


# ---------- رقم واحد لكل حد ----------

def test_report_numbers_are_the_layout_numbers_for_every_preset():
    """التقرير بيقول نفس الرقم اللي التخطيط بيفرضه، لكل قالب."""
    profile = delivery_qa.profile_for()
    for key in sorted(vertical_output.PLATFORMS):
        layout = vertical_output.caption_layout(vertical_output.preset(key))
        report_profile = delivery_qa.from_layout(profile, layout)
        assert report_profile["lines_max"] == layout.max_lines, key
        assert report_profile["cps_max"] == layout.cps, key
        # عرض السطر في الرأسي بيتقاس بالحبر، فمفيش رقم حروف بيتفرض هنا.
        assert layout.measured_width, key
        assert report_profile["cpl_max"] == profile["cpl_max"], key


def test_every_consumer_reports_the_layout_number():
    """كل مكان بيعرض أو بيفرض الحد بياخد رقمه من CaptionLayout."""
    for family in sorted(subtitles.LIMITS):
        layout = subtitles.layout_for(family)
        qc_limits = qc.limits(family)
        lang_limits = langs.limits(family)
        lang_profile = langs.delivery_profile(family)
        subtitles_limits = subtitles.limits_for(family)
        assert (qc_limits["max_lines"], qc_limits["max_chars"], qc_limits["cps"]) == \
               (layout.max_lines, layout.max_chars, layout.cps), family
        assert (lang_limits["max_lines"], lang_limits["max_chars"], lang_limits["cps"]) == \
               (layout.max_lines, layout.max_chars, layout.cps), family
        assert (lang_profile["lines_max"], lang_profile["cpl_max"], lang_profile["cps_max"]) == \
               (layout.max_lines, layout.max_chars, layout.cps), family
        assert (subtitles_limits["max_lines"], subtitles_limits["max_chars"],
                subtitles_limits["cps"]) == \
               (layout.max_lines, layout.max_chars, layout.cps), family
    arabic = subtitles.layout_for("arabic")
    assert delivery_qa.DEFAULT_PROFILE["lines_max"] == arabic.max_lines
    assert delivery_qa.DEFAULT_PROFILE["cpl_max"] == arabic.max_chars
    assert delivery_qa.DEFAULT_PROFILE["cps_max"] == arabic.cps
    # تحذير العرض كمان بياخد التلاتة من نفس المكان، فمفيش رقم بيقف فوق
    # البوابة أو تحتها.
    assert translation_qa.DISPLAY["ar"] == arabic.limits()


def test_line_count_boundary_is_the_layout_boundary():
    """عند حد السطور بالظبط بيعدّي، وبعده بواحد بيفشل — لكل قالب وعائلة."""
    for key in sorted(vertical_output.PLATFORMS):
        layout = vertical_output.caption_layout(vertical_output.preset(key))
        settings = delivery_qa.from_layout(delivery_qa.profile_for(), layout)
        at_limit = delivery_qa.check_lines(_rows(layout.max_lines), settings)
        over = delivery_qa.check_lines(_rows(layout.max_lines + 1), settings)
        assert (at_limit["status"], at_limit["limit"]) == (delivery_qa.PASS, layout.max_lines), key
        assert (over["status"], over["limit"], over["cues"]) == \
               (delivery_qa.FAIL, layout.max_lines, [1]), key
    for family in sorted(subtitles.LIMITS):
        layout = langs.caption_layout(family)
        settings = delivery_qa.from_layout(delivery_qa.profile_for(), layout)
        assert delivery_qa.check_lines(_rows(layout.max_lines), settings)["status"] == \
               delivery_qa.PASS, family
        assert delivery_qa.check_lines(_rows(layout.max_lines + 1), settings)["status"] == \
               delivery_qa.FAIL, family


def test_line_width_boundary_is_the_layout_boundary():
    """42 حرف بيعدّي، 43 بيفشل، والرقم في التقرير هو رقم التخطيط."""
    layout = subtitles.layout_for("arabic")
    settings = delivery_qa.from_layout(delivery_qa.profile_for(), layout)
    assert layout.max_chars == 42, layout.max_chars
    at_limit = delivery_qa.check_chars_per_line(_rows(1, "a" * 42), settings)
    over = delivery_qa.check_chars_per_line(_rows(1, "a" * 43), settings)
    assert (at_limit["status"], at_limit["limit"]) == (delivery_qa.PASS, layout.max_chars)
    assert (over["status"], over["limit"], over["cues"]) == \
           (delivery_qa.FAIL, layout.max_chars, [1])


def test_cps_boundary_is_the_layout_boundary():
    """ثانية واحدة: عدد حروف = سرعة القراءة بيعدّي، وزايد واحد بيفشل."""
    for family in sorted(subtitles.LIMITS):
        layout = subtitles.layout_for(family)
        settings = delivery_qa.from_layout(delivery_qa.profile_for(), layout)
        exact = int(layout.cps)
        assert exact == layout.cps, (family, layout.cps)
        at_limit = delivery_qa.check_speed(_rows(1, "a" * exact), settings)
        over = delivery_qa.check_speed(_rows(1, "a" * (exact + 1)), settings)
        assert (at_limit["status"], at_limit["limit"]) == (delivery_qa.PASS, layout.cps), family
        assert (over["status"], over["limit"], over["cues"]) == \
               (delivery_qa.FAIL, layout.cps, [1]), family


def test_arabic_cps_is_twenty_and_latin_is_unchanged():
    """الحد العربي 20.0 (قرار 2026-12-18): عند الحد يعدّي، وبعده بواحد يفشل.

    قبل القرار كان 18.0، وكان سطر 20 حرف/ثانية بيترفض هنا. الرقم اللاتيني
    ما اتغيّرش (20.0)، والتحذير في translation_qa بقى نفس رقم البوابة بدل ما
    يبقى رقمين لنفس الحاجة.
    """
    arabic = subtitles.layout_for("arabic")
    latin = subtitles.layout_for("latin")
    assert arabic.cps == 20.0, arabic.cps
    assert latin.cps == 20.0, latin.cps
    assert translation_qa.DISPLAY["ar"]["cps"] == arabic.cps
    settings = delivery_qa.from_layout(delivery_qa.profile_for(), arabic)
    at_limit = delivery_qa.check_speed(_rows(1, "a" * 20), settings)
    over = delivery_qa.check_speed(_rows(1, "a" * 21), settings)
    assert (at_limit["status"], at_limit["value"], at_limit["limit"]) == \
           (delivery_qa.PASS, 20.0, arabic.cps)
    assert (over["status"], over["cues"], over["limit"]) == \
           (delivery_qa.FAIL, [1], arabic.cps)
    # الرقم اللي في التقرير هو اللي الفحص قاس بيه، للعربي وللاتيني.
    for layout in (arabic, latin):
        report_profile = delivery_qa.from_layout(delivery_qa.profile_for(), layout)
        assert report_profile["cps_max"] == layout.cps
