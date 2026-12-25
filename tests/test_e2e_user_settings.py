# -*- coding: utf-8 -*-
"""إعدادات المستخدم في الفحص الشامل: بتتطلب من سطر الأوامر، وبتوصل للمحرك.

المراجعة لقت إن `e2e_smoke.py` كان بيحط إعداداته هو فوق المحفوظ على الجهاز
(device cpu، وdemucs/denoise/clean_video مقفولين)، فالمستخدم اللي بيشغّل أي
واحدة منهم ما عندهوش دليل من أوله لآخره. الاختبارات دي بتمسك رجوع العيب من
تلات حاجات:

1. القيمة اللي بتتطلب من سطر الأوامر بتوصل لـ`process_one` نفسها، مش بتتكتب
   في التقرير وبس (ده اللي بيتأكد منه `test_a_setting_a_user_turns_on_...`،
   وبيشغّل `main` كامل بمحرك بديل).
2. تشغيل الافتراضيات لسه بيشغّل نفس القيم القديمة بالظبط، فبوابة الـCI
   ما اتغيرتش.
3. التشغيل اللي بيغيّر قيمة بيتكتب "overridden"، فما بيعدّيش على إنه تشغيل
   الافتراضيات.
"""
import os
import sys
import tempfile
import threading
import types

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import e2e_smoke  # noqa: E402


def _stub_modules(calls, cuda=False):
    """بدائل engine/video_clean/translate: الفحص بيستوردهم بنفس الاسم."""

    class Cancelled(Exception):
        pass

    engine = types.ModuleType("engine")
    engine.Cancelled = Cancelled
    engine.log = lambda text: None
    engine.log_exception = lambda text: None
    engine.run_log_path = lambda: ""
    engine.detected_language = lambda: "en"
    engine.new_job = lambda: {"cancel": threading.Event()}

    # الاسم الأول `video` زي المحرك الحقيقي: بوابة tests/test_process_one_signatures
    # بتقارن كل بديل بتوقيع الدالة الأصلية.
    def process_one(video, settings, job, on_status=None, on_progress=None, on_cue=None, batch=None):
        calls["process_one"].append(dict(settings))
        srt = os.path.join(os.path.dirname(video), "out.srt")
        with open(srt, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:01,000\nhello there\n\n"
                         "2\n00:00:01,000 --> 00:00:02,000\nsecond line\n")
        return srt, srt[:-4] + ".txt", [], 2

    def auto_after(media, srt, settings, on_status=None, job=None, progress=None,
                   on_engine=None):
        calls["auto_after"].append(dict(settings))
        if on_engine:
            on_engine("argos")
        return {"srt": srt, "lines": 2, "translated": "", "burned": "", "notes": [],
                "errors": [], "state": "done", "already_in": "", "engine": "argos"}

    engine.process_one = process_one
    engine.auto_after = auto_after

    vc = types.ModuleType("video_clean")
    vc.MODELS_DIR = ""
    vc.log = lambda text: None
    vc.render = lambda value: str(value)
    vc.start_log = lambda: None
    vc.tool_path = lambda name: ""
    vc.cuda_available = lambda: cuda
    vc.default_settings = lambda: {"quality": "small", "translate_engine": "auto",
                                   "device": "auto", "demucs": False,
                                   "denoise": False, "clean_video": False}
    # الإعدادات المحفوظة على الجهاز بتقول cuda/denoise: الفحص لازم يفرض قيمه هو
    # فوقها في تشغيل الافتراضيات، ويسيب اللي بيتطلب صريح يوصل.
    vc.load_settings = lambda: {"quality": "small", "device": "cuda",
                                "denoise": True, "demucs": False,
                                "clean_video": False}

    def model_args(settings):
        wanted = str((settings or {}).get("device", "cpu"))
        if wanted == "cuda" and not cuda:
            return {"device": "cpu", "compute_type": "int8"}
        return {"device": wanted, "compute_type": "int8"}

    vc.model_args = model_args

    tr = types.ModuleType("translate")
    tr.AUTO_ORDER = ("argos",)
    tr.DEFAULT_ENGINE = "auto"
    tr.missing = lambda *a, **k: []
    tr.install = lambda *a, **k: None
    tr.engine_ready = lambda *a, **k: False
    return {"engine": engine, "video_clean": vc, "translate": tr}


def _run_main(argv):
    """main() بمحرك بديل. بترجّع قايمة الإعدادات اللي وصلت للمحرك."""
    media = os.path.join(tempfile.mkdtemp(), "sample.mp4")
    open(media, "w").close()
    out = tempfile.mkdtemp()
    calls = {"process_one": [], "auto_after": []}
    names = ("engine", "video_clean", "translate")
    saved = {name: sys.modules.get(name) for name in names}
    try:
        sys.modules.update(_stub_modules(calls))
        e2e_smoke.main(["--media", media, "--out", out] + list(argv))
    finally:
        for name, module in saved.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module
    return calls


def _report_text(payload, checks):
    report = e2e_smoke.Report()
    for name, ok, detail in checks:
        report.add(name, ok, detail)
    out_dir = tempfile.mkdtemp()
    args = types.SimpleNamespace(json=False, negative_control="")
    e2e_smoke._finish(report, payload, out_dir, args)
    with open(os.path.join(out_dir, "e2e-report.txt"), encoding="utf-8") as handle:
        return handle.read()


def test_a_setting_a_user_turns_on_reaches_the_engine():
    """--denoise و--clean-video لازم يوصلوا لـprocess_one وauto_after نفسهم.

    لو الفحص رجع يفرض False في مكانه (زي ما كان)، الإعدادات اللي بتوصل
    للمحرك هتفضل False والاختبار ده بيفشل.
    """
    calls = _run_main(["--denoise", "--clean-video"])
    transcribed = [settings for settings in calls["process_one"]
                   if settings.get("language") == "en"]
    assert transcribed, "the run never transcribed the clip"
    main = transcribed[0]
    assert main["denoise"] is True, main
    assert main["clean_video"] is True, main
    assert main["demucs"] is False, main
    assert main["device"] == "cpu", main
    assert main["auto_flow"] is True and main["auto_burn"] is True, main
    assert calls["auto_after"], "the next steps never ran"
    assert calls["auto_after"][0]["denoise"] is True


def test_a_device_a_user_picks_reaches_the_engine():
    calls = _run_main(["--device", "auto"])
    transcribed = [settings for settings in calls["process_one"]
                   if settings.get("language") == "en"]
    assert transcribed and transcribed[0]["device"] == "auto", transcribed


def test_the_shipped_defaults_run_passes_the_same_settings_as_before():
    """تشغيل الـCI: نفس القيم اللي كان الفحص بيفرضها قبل التغيير، فوق أي إعداد
    محفوظ على الجهاز."""
    parser = e2e_smoke.build_parser()
    values = e2e_smoke.requested_settings(parser.parse_args(["--media", "m.mp4"]))
    assert values == {"device": "cpu", "demucs": False, "denoise": False,
                      "clean_video": False, "auto_flow": True, "auto_burn": True}, values
    settings = e2e_smoke.build_settings({"device": "cuda", "denoise": True},
                                        "small", "auto", values)
    assert settings["device"] == "cpu", settings
    assert settings["denoise"] is False, settings
    assert settings["auto_flow"] is True and settings["auto_burn"] is True, settings
    assert settings["quality"] == "small" and settings["translate_engine"] == "auto"


def test_the_parser_does_not_choose_the_user_settings():
    """قيمة مكتوبة في الوسائط بترجّع العيب: المستخدم ما يقدرش يطلب غيرها."""
    defaults = {action.dest: action.default
                for action in e2e_smoke.build_parser()._actions}
    for key in ("device", "demucs", "denoise", "clean_video"):
        assert defaults[key] is None, "the e2e still forces %s" % key


def test_a_run_with_a_user_setting_cannot_pass_as_the_shipped_defaults_run():
    parser = e2e_smoke.build_parser()
    plain = parser.parse_args(["--media", "m.mp4"])
    assert e2e_smoke.changed_settings(e2e_smoke.requested_settings(plain)) == []
    assert (e2e_smoke.report_source("shipped model and engine only", [])
            == "shipped model and engine only")

    asked = parser.parse_args(["--media", "m.mp4", "--denoise"])
    changed = e2e_smoke.changed_settings(e2e_smoke.requested_settings(asked))
    assert changed == ["denoise"], changed
    assert (e2e_smoke.report_source("shipped model and engine only", changed)
            == "overridden")

    text = _report_text({"media": "m.mp4", "media_source": "committed",
                         "settings_source": "overridden", "model": "small",
                         "engine": "auto", "shipped_model": "small",
                         "shipped_engine": "auto",
                         "run_settings": dict(e2e_smoke.BASELINE_SETTINGS,
                                              denoise=True)},
                        [("1 media exists", True, "m.mp4")])
    assert not any(line.startswith("settings: shipped model and engine only (")
                   for line in text.splitlines()), text


def test_a_cuda_run_that_fell_back_to_the_processor_fails_the_check():
    assert not e2e_smoke.device_check("cuda", "cpu")[0]
    assert e2e_smoke.device_check("cpu", "cpu")[0]
    assert e2e_smoke.device_check("auto", "cpu")[0]
    assert e2e_smoke.device_check("auto", "cuda")[0]
    assert not e2e_smoke.device_check("cuda", "")[0]


def test_the_report_says_which_settings_ran_and_what_was_not_covered():
    payload = {"media": "m.mp4", "media_source": "committed",
               "settings_source": "shipped model and engine only", "model": "small",
               "engine": "auto", "run_settings": dict(e2e_smoke.BASELINE_SETTINGS),
               "not_covered": e2e_smoke.not_covered("cpu")}
    text = _report_text(payload, [("1 media exists", True, "m.mp4")])
    assert ("settings exercised: device=cpu, demucs=off, denoise=off, "
            "clean_video=off, auto_flow=on, auto_burn=on") in text, text
    assert "not covered here:" in text, text
    assert "device=cuda" in text, text
    assert "auto_flow=off" in text and "auto_burn=off" in text, text
    # الجهاز اللي اشتغل عليه cuda فعلًا مش محتاج سطر "مش متغطي" ليه
    assert "device=cuda" not in e2e_smoke.not_covered("cuda")
