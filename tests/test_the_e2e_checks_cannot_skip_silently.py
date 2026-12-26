# -*- coding: utf-8 -*-
"""فحوص الـe2e مسجّلة بمعرّفات: مفيش فحص يقدر يختفي من غير أثر.

الفحوص كانت سطور `report.add` في نص مسار التشغيل، وعددها كان بيتقارن برقم
واحد في تشغيل الـCI. الحاجتين دول بيسيبوا نفس العيب: الفحص اللي شرطه
حواليه يتغيّر (`--src AR`، أو غياب ملف، أو مرور تاني ما اشتغلش) بيختفي
من التقرير، والتشغيل يفضل أخضر. والرقم ما بيفرقش بين «ما اشتغلش» و«اتشال».

السجل بيغيّر ده: لكل فحص معرّف ثابت وشرط مكتوب، والـHarness بيمشي عليه
ويسجّل لكل واحد إما PASS/FAIL وإما SKIP بسبب. الاختبارات دي بتقيس:

1. المعرّفات مثبّتة: فحص اتشال من السجل بيبان هنا، مش في رقم أصغر.
2. تشغيل بشكل الـCI بيسجّل كل معرّف في السجل وبيتخطى صفر.
3. الفحص اللي شرطه مش متحقق بيتكتب SKIP بسببه، مش بيختفي.
4. الفحص المسجّل اللي محدش بلّغ عنه بيفشّل التشغيل.
5. بوابة اللغة (عربي/غير عربي) بتقبل اللي المستخدم بيكتبه فعلًا.
6. فحص الحرق بيقرا الملف نفسه (ستريم وطول) مش حجمه.
7. البوابة في الـworkflow بتقيس التخطّي مش عدّاد.
"""
import os
import re
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import e2e_smoke  # noqa: E402

WORKFLOW = os.path.join(HERE, ".github", "workflows", "build-windows.yml")

# المعرّفات المثبّتة، بترتيبها. الفحص الجديد بيضيف سطر هنا؛ والفحص اللي
# بيتشال بيرجّع الاختبار ده أحمر قبل ما حد يلاحظ النقص في تقرير.
PINNED_IDS = [
    "1",
    "2-load",
    "2-ffmpeg",
    "2b",
    "3",
    "4",
    "4b",
    "5",
    "5a",
    "5b",
    "5c",
    "6",
    "7",
    "7b",
    "7c",
    "7d",
    "8",
    "8b",
    "9",
    "9f",
    "9g",
    "9h",
    "9i",
    "10",
    "10b",
    "10c",
]

SRT_TEXT = ("1\n00:00:00,000 --> 00:00:01,000\n"
            "مرحبا بكم في هذا الفيديو القصير\n\n"
            "2\n00:00:01,000 --> 00:00:02,000\n"
            "هذه هي الجملة الثانية هنا\n")
TRANSLATED_TEXT = ("1\n00:00:00,000 --> 00:00:01,000\nWelcome to this short video\n\n"
                   "2\n00:00:01,000 --> 00:00:02,000\nThis is the second sentence here\n")


def _write(path, text):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


def _media(path):
    with open(path, "wb") as handle:
        handle.write(b"\x00" * 64)
    return path


def _ci_args(tmp_path, **overrides):
    """وسائط تشغيل الـCI نفسها، زي build-windows.yml."""
    control = _media(os.path.join(tmp_path, "control.mp4"))
    values = {"media": _media(os.path.join(tmp_path, "sample.mp4")),
              "out": tmp_path, "src": "ar", "dst": "en", "model": None,
              "engine": None, "device": None, "demucs": None, "denoise": None,
              "clean_video": None, "auto_flow": None, "auto_burn": None,
              "defaults_run": True, "negative_control": control,
              "media_source": "committed", "json": False}
    values.update(overrides)
    return types.SimpleNamespace(**values)


def _ci_context(tmp_path, **overrides):
    """حقائق تشغيل كامل بشكل الـCI: كل شرط في السجل متحقق."""
    srt = _write(os.path.join(tmp_path, "out.srt"), SRT_TEXT)
    translated = _write(os.path.join(tmp_path, "out.en.srt"), TRANSLATED_TEXT)
    burned = _media(os.path.join(tmp_path, "burned.mp4"))
    arabic_burned = _media(os.path.join(tmp_path, "burned.ar.mp4"))
    payload = {"engine_used": "argos"}
    context = {
        "args": _ci_args(tmp_path),
        "report": e2e_smoke.Report(),
        "payload": payload,
        "media": payload.setdefault("media", ""),
        "reached_import": True,
        "load_error": None,
        "ffmpeg": "ffmpeg",
        "ffprobe": "ffprobe",
        "source_seconds": 2.0,
        "model_missing": [],
        "values": dict(e2e_smoke.BASELINE_SETTINGS),
        "device_used": "cpu",
        "engine_name": "auto",
        "srt": srt,
        "cues": 2,
        "chars": 60,
        "srt_text": SRT_TEXT,
        "detected_language": "ar",
        "control_language": "en",
        "auto": {},
        "auto_errors": [],
        "engine_used": "argos",
        "translated": translated,
        "translated_cues": 2,
        "translated_chars": 60,
        "translated_text": TRANSLATED_TEXT,
        "burned": burned,
        "burned_seconds": 2.0,
        "burned_streams": (True, True),
        "bright_gains": [0.02],
        "arabic_burned": arabic_burned,
        "arabic_seconds": 2.0,
        "arabic_streams": (True, True),
        "arabic_bright_gains": [0.02],
        "defaults_srt": srt,
        "defaults_errors": [],
        "defaults_translated": "",
        "defaults_burned": "",
        "tr": types.SimpleNamespace(AUTO_ORDER=("argos",),
                                    engine_ready=lambda *a, **k: False),
        "vc": types.SimpleNamespace(MODELS_DIR="models"),
    }
    context["media"] = context["args"].media
    context.update(overrides)
    return context


def _report_text(report, payload, tmp_path, args=None):
    folder = tempfile.mkdtemp()
    args = args or types.SimpleNamespace(json=False, negative_control="")
    e2e_smoke._finish(report, payload, folder, args)
    with open(os.path.join(folder, "e2e-report.txt"), encoding="utf-8") as handle:
        return handle.read()


def test_the_registered_checks_are_pinned_by_id():
    """الفحص اللي بيتشال من السجل بيبان هنا، مش في رقم أصغر."""
    assert [entry["id"] for entry in e2e_smoke.CHECKS] == PINNED_IDS


def test_every_registered_check_has_a_name_and_a_run():
    for entry in e2e_smoke.CHECKS:
        assert entry["name"], entry
        assert callable(entry["run"]), entry
        assert entry.get("when") is None or callable(entry["when"]), entry


def test_the_ci_run_reports_every_registered_check_and_skips_none():
    """تشغيل الـCI بيمر على كل فحص مسجّل: صفر تخطّي، وصفر بلاغ ناقص."""
    folder = tempfile.mkdtemp()
    context = _ci_context(folder)
    harness = e2e_smoke.Harness(context, report=context["report"])
    report = harness.run_all()
    assert report.skipped == [], report.skipped
    assert report.unreported == [], report.unreported
    assert report.ok, report.failed
    assert harness.reported == [entry["id"] for entry in e2e_smoke.CHECKS]
    assert len(report.checks) == len(e2e_smoke.CHECKS)


def test_a_check_whose_condition_is_false_is_skipped_with_a_reason():
    """مصدر إنجليزي: الفحوص العربية بتتخطى بسطر وسبب، مش بتختفي."""
    folder = tempfile.mkdtemp()
    context = _ci_context(folder)
    context["args"].src = "en"
    context["detected_language"] = "en"
    context["srt_text"] = "hello there\n"
    report = e2e_smoke.Harness(context).run_all()
    skipped = {item["check"]: item["reason"] for item in report.skipped}
    for name in ("5a detected language is Arabic",
                 "5b transcript is Arabic script",
                 "9f the transcript being burned is Arabic",
                 "9g burning the Arabic transcript produced a video"):
        assert name in skipped, (name, skipped)
        assert "not Arabic" in skipped[name], skipped[name]
    reported = {item["check"] for item in report.checks}
    assert not (set(skipped) & reported), "a check both reported and skipped"


def test_a_registered_check_that_never_reports_fails_the_run():
    """الفحص اللي في السجل ومحدش بلّغ عنه: فحص اختفى، مش فحص ناجح."""
    folder = tempfile.mkdtemp()
    context = _ci_context(folder)

    class Silent(e2e_smoke.Harness):
        def run_one(self, entry):
            if entry["id"] == "9h":
                return
            e2e_smoke.Harness.run_one(self, entry)

    report = Silent(context).run_all()
    assert report.unreported == ["9h"], report.unreported
    assert not report.ok, "a registered check that never reported left the run green"
    assert any("never reported: 9h" in item["detail"] for item in report.checks), report.checks


def test_the_arabic_gate_accepts_the_ways_a_person_writes_arabic():
    for value in ("ar", "AR", "ar-EG", "ar_EG", " ar ", "Ar-eg"):
        assert e2e_smoke.is_arabic_source(value), value
    for value in ("en", "en-US", "EN", "", None, "argos", "ara"):
        assert not e2e_smoke.is_arabic_source(value), value


def test_the_burn_check_reads_the_file_not_its_size():
    """ملف كبير من غير ستريم فيديو مش فيديو متحرق.

    الفحص القديم كان `getsize > 100000`: ملف نصي 200 كيلوبايت كان بيعدّي،
    وفيديو بلا طول مقروء كان بيعدّي. اللي بيثبت الحرق هو الستريم والطول
    اللي بيتقروا من الملف نفسه.
    """
    folder = tempfile.mkdtemp()
    big = os.path.join(folder, "burned.mp4")
    with open(big, "wb") as handle:
        handle.write(b"x" * 200000)

    context = _ci_context(folder, burned=big, burned_streams=(False, True),
                          burned_seconds=2.0)
    report = e2e_smoke.Harness(context).run_all()
    entry = next(item for item in report.checks
                 if item["check"] == "8 burn produced a video")
    assert entry["ok"] is False, entry
    assert "no video stream" in entry["detail"], entry

    context = _ci_context(folder, burned=big, burned_streams=(True, True),
                          burned_seconds=None)
    report = e2e_smoke.Harness(context).run_all()
    entry = next(item for item in report.checks
                 if item["check"] == "8 burn produced a video")
    assert entry["ok"] is False, entry
    assert "duration" in entry["detail"], entry

    context = _ci_context(folder, burned=big, burned_streams=(True, True),
                          burned_seconds=2.0)
    report = e2e_smoke.Harness(context).run_all()
    entry = next(item for item in report.checks
                 if item["check"] == "8 burn produced a video")
    assert entry["ok"] is True, entry
    assert "video stream, 2.00s" in entry["detail"], entry


def _e2e_step():
    with open(WORKFLOW, encoding="utf-8") as handle:
        workflow = handle.read()
    start = workflow.index("- name: End-to-end on the installed app")
    rest = workflow[start:]
    end = rest.find("\n      - name:", 1)
    return rest if end < 0 else rest[:end]


def test_the_workflow_grades_skips_not_a_count():
    """البوابة بتطلب صفر تخطّي، مش رقم بيتطابق.

    الرقم كان بيقيس تشغيل واحد بعينه، وما بيفرقش بين فحص ما اشتغلش وفحص
    اتشال. «صفر تخطّي» بيقول الحاجة اللي تهم: كل فحص مسجّل اشتغل.
    """
    step = _e2e_step()
    assert "E2E_EXPECTED_CHECKS" not in step, (
        "the workflow still grades a count instead of the registered checks")
    assert not hasattr(e2e_smoke, "EXPECTED_CHECKS"), (
        "e2e_smoke still declares the count the registry replaced")
    patterns = re.findall(r"Select-String -Path \$report -Pattern '([^']+)'", step)
    summary_patterns = [p for p in patterns if "result: PASS" in p]
    assert summary_patterns, "the workflow does not grade the e2e summary line"

    folder = tempfile.mkdtemp()
    context = _ci_context(folder)
    report = e2e_smoke.Harness(context).run_all()
    text = _report_text(report, context["payload"], folder, context["args"])
    for pattern in summary_patterns:
        regex = re.compile(pattern)
        assert any(regex.search(line) for line in text.splitlines()), (
            "the workflow pattern %r does not match the report the run writes: %r"
            % (pattern, [line for line in text.splitlines() if "result:" in line]))
    # والنمط اللي بيقيس التخطّي نفسه ما بيقبلش تشغيل فيه تخطّي: نمط
    # `^result: PASS` الأوسع بيقول إن التقرير نجح، ومش هو اللي بيقيس التخطّي.
    graded = [pattern for pattern in summary_patterns if "skipped" in pattern]
    assert graded, "the workflow does not grade the skipped count in the summary line"
    context = _ci_context(folder)
    context["args"].defaults_run = False
    report = e2e_smoke.Harness(context).run_all()
    assert report.skipped, "a run without --defaults-run skipped nothing"
    text = _report_text(report, context["payload"], folder, context["args"])
    for pattern in graded:
        assert not any(re.compile(pattern).search(line) for line in text.splitlines()), (
            "the workflow pattern %r accepts a report that skipped checks" % pattern)


def test_a_run_that_legitimately_skips_still_reads_pass_with_its_skip_count():
    """التخطّي المشروع مش فشل: التشغيل بيقول PASS وبيقول كام اتخطّى.

    المرور التاني (`--defaults-run`) بيتخطى في تشغيل محلي مقصود، ولو
    التخطّي ده خلّى سطر النتيجة مش مقروء كان المرور التاني ما ينفعش يبقى
    أخضر أبدًا. السطر بيحمل العددين مع بعض، والبوابة اللي بتطلب «صفر
    تخطّي» هي اللي بترفضه - مش السطر نفسه.
    """
    folder = tempfile.mkdtemp()
    context = _ci_context(folder)
    context["args"].defaults_run = False
    report = e2e_smoke.Harness(context).run_all()
    text = _report_text(report, context["payload"], folder, context["args"])
    lines = [line for line in text.splitlines() if line.startswith("result:")]
    assert lines, text
    line = lines[-1]
    match = re.match(r"^result: PASS \((\d+) checks, 0 failed, (\d+) skipped\)$", line)
    assert match, line
    assert int(match.group(1)) == len(report.checks), line
    assert int(match.group(2)) == len(report.skipped) > 0, line
    assert report.ok, "a run with only declared skips is not a failure"


def test_the_report_text_names_every_skipped_check():
    folder = tempfile.mkdtemp()
    context = _ci_context(folder)
    context["args"].defaults_run = False
    report = e2e_smoke.Harness(context).run_all()
    text = _report_text(report, context["payload"], folder, context["args"])
    assert "registered checks: %d" % len(e2e_smoke.CHECKS) in text
    for item in report.skipped:
        assert ("SKIP  %-38s %s" % (item["check"], item["reason"])) in text, item
    assert "skipped: %d (" % len(report.skipped) in text
