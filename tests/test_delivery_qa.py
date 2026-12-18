# -*- coding: utf-8 -*-
"""اختبارات فحص التسليم: الحدود نفسها، والحكم النهائي، ومسار الحرق.

كل اختبار هنا بيقيس حدًّا من حدوده بالظبط (عند الحد، وقبله، وبعده)، لأن الفحص
اللي بيتجرب في الحالة الواضحة بس بيعدّي الملفات اللي على الحافة.
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import delivery_qa
import langs
import subtitles

ARABIC = "السلام عليكم ورحمة الله"
LONG_ARABIC = "السطر العربي الطويل اللي بيتقرا في وقت مش كفاية"


def rows(*cues):
    return [[float(start), float(end), text] for start, end, text in cues]


def by_id(report):
    return dict((check["id"], check) for check in report["checks"])


# ---------- ملف الفحص ----------

def test_unknown_profile_key_is_refused():
    """مفتاح مكتوب غلط ما يعديش بصمت: الفحص هيشتغل على رقم غير اللي في دماغك."""
    try:
        delivery_qa.profile_for({"cps_maxx": 12})
    except KeyError:
        return
    raise AssertionError("unknown key was accepted")


def test_langs_profile_matches_the_arabic_defaults():
    """ملف langs للعربي لازم يطابق الافتراضي، وإلا الفحص والتنسيق يختلفوا."""
    profile = langs.delivery_profile("ar")
    for key in ("cps_max", "cpl_max", "lines_max", "min_duration", "max_duration"):
        assert profile[key] == delivery_qa.DEFAULT_PROFILE[key], key


def test_narration_content_is_stricter_than_subtitles():
    """نوع المحتوى بيغيّر الرقم: الشرح بيتقرا أهدى وبياخد سطر أطول."""
    subtitle = langs.delivery_profile("ar", "subtitle")
    narration = langs.delivery_profile("ar", "narration")
    assert narration["cps_max"] < subtitle["cps_max"]
    assert narration["cpl_max"] > subtitle["cpl_max"]


# ---------- سرعة القراءة ----------

def test_speed_passes_exactly_at_the_limit():
    # 20 حرف في ثانية = 20 CPS بالظبط، وده حد العربي بعد قرار 2026-12-18
    # (كان 18، والاختبار ده كان بيقف على 18).
    check = delivery_qa.check_speed(rows((0, 1, "abcdefghijklmnopqrst")),
                                    delivery_qa.profile_for())
    assert check["status"] == delivery_qa.PASS, check


def test_speed_fails_one_character_over():
    check = delivery_qa.check_speed(rows((0, 1, "abcdefghijklmnopqrstu")),
                                    delivery_qa.profile_for())
    assert check["status"] == delivery_qa.FAIL
    assert check["count"] == 1
    assert check["cues"] == [1]
    # الرقم اللي الفحص بيقيس بيه، من CaptionLayout، بعد ما بقى 20.0 للعربي.
    assert check["limit"] == 20.0


def test_speed_counts_every_cue_that_fails():
    check = delivery_qa.check_speed(
        rows((0, 1, LONG_ARABIC), (1, 4, "قصير"), (4, 4.5, LONG_ARABIC)),
        delivery_qa.profile_for())
    assert check["cues"] == [1, 3], check


# ---------- طول السطر ----------

def test_chars_per_line_passes_exactly_at_the_limit():
    check = delivery_qa.check_chars_per_line(rows((0, 3, "a" * 42)),
                                             delivery_qa.profile_for())
    assert check["status"] == delivery_qa.PASS, check


def test_chars_per_line_fails_one_character_over():
    check = delivery_qa.check_chars_per_line(rows((0, 3, "a" * 43)),
                                             delivery_qa.profile_for())
    assert check["status"] == delivery_qa.FAIL
    assert check["cues"] == [1]


def test_chars_per_line_reads_the_longest_line_not_the_sum():
    """سطرين 30+30 = 60 حرف، وكل سطر جوه الحد: المفروض يعدّي."""
    check = delivery_qa.check_chars_per_line(rows((0, 3, "a" * 30 + "\n" + "b" * 30)),
                                             delivery_qa.profile_for())
    assert check["status"] == delivery_qa.PASS, check


def test_lines_check_catches_a_third_line():
    check = delivery_qa.check_lines(rows((0, 3, "a\nb\nc")), delivery_qa.profile_for())
    assert check["status"] == delivery_qa.FAIL
    assert check["limit"] == 2


# ---------- مدة الكارت ----------

def test_min_duration_passes_at_the_limit():
    check = delivery_qa.check_min_duration(rows((0, 0.9, "قصير")),
                                           delivery_qa.profile_for())
    assert check["status"] == delivery_qa.PASS, check


def test_min_duration_fails_just_under():
    check = delivery_qa.check_min_duration(rows((0, 0.89, "قصير")),
                                           delivery_qa.profile_for())
    assert check["status"] == delivery_qa.FAIL
    assert check["cues"] == [1]


def test_max_duration_passes_at_the_limit():
    check = delivery_qa.check_max_duration(rows((0, 7.0, "سطر")),
                                           delivery_qa.profile_for())
    assert check["status"] == delivery_qa.PASS, check


def test_max_duration_fails_just_over():
    check = delivery_qa.check_max_duration(rows((0, 7.01, "سطر")),
                                           delivery_qa.profile_for())
    assert check["status"] == delivery_qa.FAIL


# ---------- التداخل والفواصل ----------

def test_overlap_tolerance_absorbs_one_frame():
    check = delivery_qa.check_overlap(rows((0, 5, "أول"), (4.96, 8, "تاني")),
                                      delivery_qa.profile_for())
    assert check["status"] == delivery_qa.PASS, check


def test_overlap_fails_past_the_tolerance():
    check = delivery_qa.check_overlap(rows((0, 5, "أول"), (4.95, 8, "تاني")),
                                      delivery_qa.profile_for())
    assert check["status"] == delivery_qa.FAIL
    assert check["cues"] == [2]


def test_backwards_cue_is_an_overlap_failure():
    check = delivery_qa.check_overlap(rows((5, 5, "سطر")), delivery_qa.profile_for())
    assert check["status"] == delivery_qa.FAIL


def test_gap_at_the_limit_passes():
    check = delivery_qa.check_gap(rows((0, 5, "أول"), (5.08, 8, "تاني")),
                                  delivery_qa.profile_for())
    assert check["status"] == delivery_qa.PASS, check


def test_short_gap_is_advisory_and_does_not_block_delivery():
    """الفاصل القصير بيتقال، بس ما يمنعش التسليم: الحوار المتصل مش عيب."""
    check = delivery_qa.check_gap(rows((0, 5, "أول"), (5.07, 8, "تاني")),
                                  delivery_qa.profile_for())
    assert check["status"] == delivery_qa.FAIL
    assert check["severity"] == delivery_qa.ADVISORY
    assert check["cues"] == [2]
    assert delivery_qa.verdict([check]) == delivery_qa.VERDICT_PASS


def test_a_gap_the_tidying_step_left_is_reported_as_by_design():
    """0.01 ثانية دي فواصل fix_timings نفسه: معلومة، مش عيب يتصلّح."""
    check = delivery_qa.check_gap(rows((0, 5, "أول"), (5.01, 8, "تاني")),
                                  delivery_qa.profile_for())
    assert check["status"] == delivery_qa.FAIL
    assert check["note"] == "tidied"


def test_a_gap_the_app_cannot_produce_is_a_real_short_gap():
    check = delivery_qa.check_gap(rows((0, 5, "أول"), (5.07, 8, "تاني")),
                                  delivery_qa.profile_for())
    assert check["status"] == delivery_qa.FAIL
    assert check["note"] == ""


# ---------- سطور فاضية ومن غير ترجمة ----------

def test_empty_cue_fails():
    check = delivery_qa.check_empty(rows((0, 2, ""), (2, 4, "كلام")),
                                    delivery_qa.profile_for())
    assert check["status"] == delivery_qa.FAIL
    assert check["cues"] == [1]


def test_whitespace_only_cue_fails():
    check = delivery_qa.check_empty(rows((0, 2, "   \n  ")), delivery_qa.profile_for())
    assert check["status"] == delivery_qa.FAIL


def test_untranslated_is_skipped_without_a_source():
    check = delivery_qa.check_untranslated(rows((0, 2, "كلام")), [],
                                           delivery_qa.profile_for(), False)
    assert check["status"] == delivery_qa.SKIPPED


def test_untranslated_fails_when_the_line_is_the_source():
    source = rows((0, 3, "hello world how are you today"))
    target = rows((0, 3, "hello world how are you today"))
    check = delivery_qa.check_untranslated(target, source, delivery_qa.profile_for(), True)
    assert check["status"] == delivery_qa.FAIL
    assert check["cues"] == [1]


def test_short_identical_line_is_advisory_not_hard():
    """اسم علم أو رقم زي الأصل مش نسخ: بيتقال كتحذير مش كفشل."""
    source = rows((0, 2, "Google"))
    target = rows((0, 2, "Google"))
    check = delivery_qa.check_untranslated(target, source, delivery_qa.profile_for(), True)
    assert check["severity"] == delivery_qa.ADVISORY
    assert check["status"] == delivery_qa.FAIL


def test_untranslated_is_unverified_when_the_cue_counts_differ():
    source = rows((0, 2, "one two three four"), (2, 4, "five six seven eight"))
    target = rows((0, 2, "one two three four"))
    check = delivery_qa.check_untranslated(target, source, delivery_qa.profile_for(), True)
    assert check["status"] == delivery_qa.UNVERIFIED
    assert check["note"] == "cue_counts_differ"


# ---------- التشكيل والاتجاه ----------

def test_pre_shaped_text_fails():
    """حروف العرض معناها النص اتشكّل قبل الحرق، فبيتشكّل تاني غلط."""
    check = delivery_qa.check_shaping(rows((0, 3, "ﻻ ﺣﺮﻑ")), delivery_qa.profile_for())
    assert check["status"] == delivery_qa.FAIL
    assert check["cues"] == [1]


def test_clean_arabic_passes_the_shaping_check():
    check = delivery_qa.check_shaping(rows((0, 3, ARABIC)), delivery_qa.profile_for())
    assert check["status"] == delivery_qa.PASS, check


def test_unclosed_bidi_override_fails():
    check = delivery_qa.check_bidi(rows((0, 3, "مرحبا \u202e")), delivery_qa.profile_for())
    assert check["status"] == delivery_qa.FAIL
    assert check["cues"] == [1]


def test_the_burn_direction_mark_at_the_end_is_not_a_stray_character():
    """RLM في آخر السطر هي اللي الحرق بيضيفها بنفسه: مش عطل."""
    check = delivery_qa.check_bidi(rows((0, 3, "نسخة 4.0.1\u200f")),
                                   delivery_qa.profile_for())
    assert check["status"] == delivery_qa.PASS, check


def test_zero_width_space_mid_line_is_advisory():
    check = delivery_qa.check_bidi(rows((0, 3, "مر\u200bحبا")), delivery_qa.profile_for())
    assert check["severity"] == delivery_qa.ADVISORY
    assert check["status"] == delivery_qa.FAIL


def test_burn_rows_add_the_direction_mark_the_burn_adds():
    """نسخة الفحص لازم تكون نفس النسخة اللي بتتحرق، وملف المستخدم ما يتلمسش."""
    source = rows((0, 3, "نسخة 4.0.1"))
    burned = delivery_qa.burn_rows(source)
    assert burned[0][2].endswith(subtitles.RLM)
    assert not source[0][2].endswith(subtitles.RLM)


def test_burn_rows_keep_the_top_tag_when_the_burn_does():
    burned = delivery_qa.burn_rows(rows((0, 3, "كلام")), top=True)
    assert burned[0][2].startswith("{\\an8}")


# ---------- الحروف اللي بتطلع مربعات ----------

class FakeProbe:
    """بديل مسار الرسم: بيقول أي حرف مش موجود من غير ffmpeg.

    بيعدّ النداءات كمان، عشان نثبّت إن الحروف بتترسم في نداء واحد مش نداء لكل
    حرف: ملف عربي فيه عشرات الحروف، والفحص اللي بياخد دقايق بيتقفل.
    """

    SENTINEL = "\u0378"
    KNOWN = "A"

    def __init__(self, missing=()):
        self.missing = set(missing)
        self.calls = 0

    def signatures(self, chars):
        self.calls += 1
        found = {self.SENTINEL: "NOTDEF", self.KNOWN: "KNOWN"}
        for char in chars:
            found[char] = "NOTDEF" if char in self.missing else "OK:%s" % char
        return found

    def signature(self, text):
        found = self.signatures([text])
        return found.get(text)


def test_glyphs_are_unverified_without_a_renderer():
    check = delivery_qa.check_glyphs(rows((0, 3, ARABIC)), delivery_qa.profile_for(), None)
    assert check["status"] == delivery_qa.UNVERIFIED
    assert check["note"] == "no_renderer"


def test_glyphs_fail_when_the_font_cannot_draw_a_character():
    probe = FakeProbe(missing=["\u062d"])
    check = delivery_qa.check_glyphs(rows((0, 3, ARABIC), (3, 6, "ب")),
                                     delivery_qa.profile_for(), probe)
    assert check["status"] == delivery_qa.FAIL
    assert check["cues"] == [1]
    assert check["count"] == 1


def test_glyphs_pass_when_every_character_renders():
    check = delivery_qa.check_glyphs(rows((0, 3, ARABIC)), delivery_qa.profile_for(),
                                     FakeProbe())
    assert check["status"] == delivery_qa.PASS, check


def test_every_character_is_rendered_in_one_call():
    """نداء واحد لكل الحروف، مش نداء لكل حرف: الفحص ما يبطّأش الحرق."""
    probe = FakeProbe()
    chars = sorted(set(ARABIC + "0123456789"))
    check = delivery_qa.check_glyphs(rows((0, 3, ARABIC + " 0123456789")),
                                     delivery_qa.profile_for(), probe)
    assert check["status"] == delivery_qa.PASS
    assert probe.calls == 1, probe.calls


def test_an_unusable_render_path_is_not_a_pass():
    """لو مسار الرسم نفسه مش سليم، «عدّى» تبقى كذبة."""
    class Broken:
        SENTINEL = "\u0378"
        KNOWN = "A"

        def signatures(self, _chars):
            return {self.SENTINEL: "SAME", self.KNOWN: "SAME"}

    check = delivery_qa.check_glyphs(rows((0, 3, ARABIC)), delivery_qa.profile_for(), Broken())
    assert check["status"] == delivery_qa.UNVERIFIED
    assert check["note"] == "renderer_unusable"


# ---------- الملف المحروق ----------

def test_burned_file_with_a_soft_subtitle_track_fails():
    """الترجمة اللي لسه مسار منفصل بتختفي على أي مشغل مش بيعرضها."""
    info = {"has_video": True, "has_subtitle_stream": True, "duration": 10.0}
    check = delivery_qa.burned_verdict(info, 9.0, delivery_qa.profile_for())
    assert check["status"] == delivery_qa.FAIL
    assert check["note"] == "soft_subtitles"


def test_burned_file_shorter_than_the_last_cue_fails():
    info = {"has_video": True, "has_subtitle_stream": False, "duration": 5.0}
    check = delivery_qa.burned_verdict(info, 10.0, delivery_qa.profile_for())
    assert check["status"] == delivery_qa.FAIL
    assert check["note"] == "tail_cut"


def test_burned_file_ending_inside_the_tolerance_passes():
    info = {"has_video": True, "has_subtitle_stream": False, "duration": 9.9}
    check = delivery_qa.burned_verdict(info, 10.0, delivery_qa.profile_for())
    assert check["status"] == delivery_qa.PASS, check


def test_missing_burned_file_fails():
    info = {"error": "missing_file"}
    check = delivery_qa.burned_verdict(info, 10.0, delivery_qa.profile_for())
    assert check["status"] == delivery_qa.FAIL


def test_no_ffprobe_is_unverified_not_a_pass():
    check = delivery_qa.burned_verdict(None, 10.0, delivery_qa.profile_for())
    assert check["status"] == delivery_qa.UNVERIFIED


# ---------- الحكم النهائي ----------

def test_verdict_is_pass_only_when_every_hard_check_passes():
    ok = delivery_qa._result("speed", delivery_qa.HARD, delivery_qa.PASS)
    assert delivery_qa.verdict([ok]) == delivery_qa.VERDICT_PASS


def test_verdict_is_fail_when_one_hard_check_fails():
    ok = delivery_qa._result("speed", delivery_qa.HARD, delivery_qa.PASS)
    bad = delivery_qa._result("overlap", delivery_qa.HARD, delivery_qa.FAIL)
    assert delivery_qa.verdict([ok, bad]) == delivery_qa.VERDICT_FAIL


def test_verdict_is_unverified_when_a_hard_check_could_not_run():
    """ملف ما اتحققش منه ما يتعرضش كجاهز، حتى لو كل اللي اتفحص عدّى."""
    ok = delivery_qa._result("speed", delivery_qa.HARD, delivery_qa.PASS)
    unknown = delivery_qa._result("glyphs", delivery_qa.HARD, delivery_qa.UNVERIFIED)
    assert delivery_qa.verdict([ok, unknown]) == delivery_qa.VERDICT_UNVERIFIED


def test_a_failed_advisory_does_not_change_the_verdict():
    ok = delivery_qa._result("speed", delivery_qa.HARD, delivery_qa.PASS)
    soft = delivery_qa._result("gap", delivery_qa.ADVISORY, delivery_qa.FAIL)
    assert delivery_qa.verdict([ok, soft]) == delivery_qa.VERDICT_PASS


# ---------- التقرير كامل ----------

def test_report_covers_every_check_and_counts_the_cues(tmp_path):
    srt = str(tmp_path / "ar.srt")
    subtitles.write_srt(srt, rows((0, 2, ARABIC), (2, 4, "سطر تاني")), newline="\n")
    report = delivery_qa.check_delivery("", srt, probe=FakeProbe(), ffprobe="")
    ids = [check["id"] for check in report["checks"]]
    for wanted in ("speed", "chars_per_line", "lines", "min_duration", "max_duration",
                   "gap", "overlap", "empty", "untranslated", "shaping", "bidi",
                   "glyphs", "burned"):
        assert wanted in ids, wanted
    assert report["cues"] == 2
    assert report["verdict"] in (delivery_qa.VERDICT_FAIL,
                                 delivery_qa.VERDICT_UNVERIFIED)


def test_a_langs_profile_can_be_handed_straight_to_the_check(tmp_path):
    """الملف اللي langs بيبنيه بيتاكل في الفحص زي ما هو (مش كل قاموس ينفع)."""
    srt = str(tmp_path / "ar.srt")
    subtitles.write_srt(srt, rows((0, 2, ARABIC)), newline="\n")
    report = delivery_qa.check_delivery(
        "", srt, profile=langs.delivery_profile("arabic"), probe=FakeProbe(), ffprobe="")
    assert report["profile"]["cps_max"] == delivery_qa.DEFAULT_PROFILE["cps_max"]
    assert report["profile"]["family"] == "arabic"


def test_report_is_json_serialisable(tmp_path):
    import json
    srt = str(tmp_path / "ar.srt")
    subtitles.write_srt(srt, rows((0, 2, ARABIC)), newline="\n")
    report = delivery_qa.check_delivery("", srt, probe=FakeProbe(), ffprobe="")
    json.dumps(report)
    assert delivery_qa.ready(report) is False


def test_a_file_that_fails_reading_speed_is_never_ready(tmp_path):
    srt = str(tmp_path / "ar.srt")
    subtitles.write_srt(srt, rows((0, 0.5, LONG_ARABIC)), newline="\n")
    report = delivery_qa.check_delivery("", srt, probe=FakeProbe(), ffprobe="")
    assert delivery_qa.ready(report) is False
    assert by_id(report)["speed"]["status"] == delivery_qa.FAIL
