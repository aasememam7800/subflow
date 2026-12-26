# -*- coding: utf-8 -*-
"""الفحص الشامل بيشغّل إعدادات البرنامج، مش إعداد أرخص مكتوب في الـCI.

المراجعة المستقلة لقت إن `e2e_smoke.py` بيفترض tiny/argos، والـworkflow
بيمرّرهم صريح كمان، والبرنامج بيشتغل small وauto (وauto معناها Hy-MT3
الأول وArgos احتياطي). يعني الـCI ما اختبرش الإعداد اللي المستخدم بياخده
ولا مرة، ومسار Hy-MT3 ما اتجربش من أوله لآخره خالص.

الاختبارات دي بتمسك ثلاث حاجات لو رجعت تاني:
1. مفيش موديل أو محرك مكتوب كافتراضي في الفحص.
2. الافتراضي بيتقرأ من `video_clean.default_settings` (مصدر واحد للحقيقة).
3. سطر `settings:` اللي الفحص بيكتبه هو نفسه اللي الـworkflow بيتأكد منه،
   فالبوابة في الـCI مربوطة بتقرير البرنامج مش بنص متوقع في مكان تاني.
"""
import ast
import os
import re
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import e2e_smoke  # noqa: E402

WORKFLOW = os.path.join(HERE, ".github", "workflows", "build-windows.yml")
APP = os.path.join(HERE, "video_clean.py")


def _read(path):
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def _e2e_step(workflow):
    """نص خطوة الفحص الشامل في الـworkflow، من اسمها لآخر سطر قبل الخطوة اللي بعدها."""
    start = workflow.index("- name: End-to-end on the installed app")
    rest = workflow[start:]
    end = rest.find("\n      - name:", 1)
    return rest if end < 0 else rest[:end]


def test_the_e2e_parser_has_no_hardcoded_model_or_engine():
    parser = e2e_smoke.build_parser()
    defaults = {action.dest: action.default for action in parser._actions}
    assert defaults["model"] is None, "the e2e still defaults to a model of its own"
    assert defaults["engine"] is None, "the e2e still defaults to an engine of its own"


def test_shipped_defaults_come_from_the_app_settings():
    shipped = {"quality": "small", "translate_engine": "auto"}
    assert e2e_smoke.resolve_settings(shipped) == (
        "small", "auto", "shipped model and engine only")
    # A cheaper local run stays possible, and says so in the report.
    assert e2e_smoke.resolve_settings(shipped, "tiny", "argos") == (
        "tiny", "argos", "overridden")


def test_the_e2e_reads_the_app_defaults_not_a_saved_settings_file():
    source = _read(os.path.join(HERE, "e2e_smoke.py"))
    assert "vc.default_settings()" in source
    assert "resolve_settings(" in source


def test_the_app_has_one_set_of_defaults():
    """load_settings لازم تبني على default_settings، مش قاموس تاني جنبها."""
    tree = ast.parse(_read(APP))
    functions = {node.name: node for node in tree.body
                 if isinstance(node, ast.FunctionDef)}
    assert "default_settings" in functions, "video_clean has no default_settings()"

    returns = [node for node in ast.walk(functions["default_settings"])
               if isinstance(node, ast.Return)]
    assert returns, "default_settings returns nothing"
    literal = returns[0].value
    assert isinstance(literal, ast.Dict), "default_settings does not return a dict literal"
    keys = [key.value for key in literal.keys
            if isinstance(key, ast.Constant) and isinstance(key.value, str)]
    assert "quality" in keys and "translate_engine" in keys

    first = functions["load_settings"].body[0]
    assert isinstance(first, ast.Assign), "load_settings does not start by building defaults"
    call = first.value
    assert isinstance(call, ast.Call) and getattr(call.func, "id", "") == "default_settings", (
        "load_settings keeps its own copy of the defaults instead of calling default_settings()")


def test_the_workflow_does_not_pass_a_model_or_engine():
    step = _e2e_step(_read(WORKFLOW))
    assert "--model" not in step, "the workflow still overrides the model"
    assert "--engine" not in step, "the workflow still overrides the engine"


def _report_text(payload, checks):
    report = e2e_smoke.Report()
    for name, ok, detail in checks:
        report.add(name, ok, detail)
    out_dir = tempfile.mkdtemp()
    args = types.SimpleNamespace(json=False, negative_control="")
    e2e_smoke._finish(report, payload, out_dir, args)
    with open(os.path.join(out_dir, "e2e-report.txt"), "r", encoding="utf-8") as handle:
        return handle.read()


def test_the_report_says_which_settings_ran():
    shipped = {"media": "m.mp4", "media_source": "committed", "settings_source":
               "shipped model and engine only", "model": "small", "engine": "auto",
               "engine_used": "argos", "detected_language": "ar",
               "forced_settings": e2e_smoke.forced_settings()}
    text = _report_text(shipped, [("1 media exists", True, "m.mp4")])
    assert "settings: shipped model and engine only (quality=small, engine=auto)" in text
    assert ("settings forced by the run: language=en, audio_only=off, "
            "auto_translate_to=ar, position=Bottom, word_times=on") in text
    assert "translation engine used: argos" in text

    overridden = dict(shipped, settings_source="overridden", model="tiny",
                      engine="argos", shipped_model="small", shipped_engine="auto")
    text = _report_text(overridden, [("1 media exists", True, "m.mp4")])
    assert "settings: overridden (quality=tiny, engine=argos)" in text
    assert "shipped settings: quality=small, engine=auto" in text


def test_the_workflow_gate_matches_the_report_the_app_writes():
    """النمط اللي الـworkflow بيفلتر بيه لازم يطابق السطر اللي البرنامج بيكتبه.

    من غير الربط ده، البوابة ممكن تبقى بتدور على نص مبيتحققش أبدًا (أو
    بتقبله غلط)، والفحص يفضل أخضر وهو بيشغّل إعداد تاني.
    """
    step = _e2e_step(_read(WORKFLOW))
    patterns = re.findall(r"Select-String -Path \$report -Pattern '([^']+)'", step)
    assert patterns, "the e2e step checks no line of the report"
    settings_patterns = [p for p in patterns if "settings:" in p]
    assert settings_patterns, "the e2e step does not require the shipped settings line"

    shipped = {"media": "m.mp4", "media_source": "committed", "settings_source":
               "shipped model and engine only", "model": "small", "engine": "auto",
               "engine_used": "argos", "detected_language": "ar"}
    overridden = dict(shipped, settings_source="overridden", model="tiny", engine="argos")
    good = _report_text(shipped, [("1 media exists", True, "m.mp4")])
    bad = _report_text(overridden, [("1 media exists", True, "m.mp4")])
    for pattern in settings_patterns:
        regex = re.compile(pattern)
        assert any(regex.search(line) for line in good.splitlines()), (
            "the workflow pattern %r does not match a shipped-defaults report" % pattern)
        assert not any(regex.search(line) for line in bad.splitlines()), (
            "the workflow pattern %r accepts an overridden report" % pattern)


def test_every_setting_the_run_forces_is_named_in_the_report():
    """مفيش إعداد مفروض بيسيب سطر "settings:" يدّعي إنه من البرنامج.

    السطر بيثبت الموديل والمحرك بس، فكل حاجة تانية build_settings بتحطها
    لازم تكون مسمّاة: إما في BASELINE_SETTINGS (سطر settings exercised)
    أو في FORCED_SETTINGS (سطر settings forced by the run). إعداد مفروض
    جديد من غير اسم بيرجّع العيب ده تاني.
    """
    parser = e2e_smoke.build_parser()
    values = e2e_smoke.requested_settings(parser.parse_args(["--media", "m.mp4"]))
    settings = e2e_smoke.build_settings({}, "small", "auto", values)
    named = set(e2e_smoke.forced_settings()) | set(e2e_smoke.BASELINE_SETTINGS)
    unnamed = sorted(set(settings) - named - {"quality", "translate_engine"})
    assert not unnamed, "the run forces settings the report never names: %s" % unnamed
    assert set(e2e_smoke.forced_settings()) == {
        "language", "audio_only", "auto_translate_to", "position", "word_times"}


def test_the_engine_the_report_expects_is_the_first_ready_one_in_the_auto_order():
    """«auto» بتاخد أول محرك جاهز، مش أي عضو في السلسلة.

    الفحص كان بيقبل أي عضو في AUTO_ORDER، فتشغيل اختار Argos وساب Hy-MT3
    جاهز كان بيعدّي، والتقرير يقول «auto» كأن السلسلة عملت اللي المفروض.
    """
    import types
    module = types.SimpleNamespace(AUTO_ORDER=("hy-mt3", "index", "argos"),
                                   engine_ready=lambda name, *rest: name == "argos")
    expected, ready = e2e_smoke.expected_auto_engine(module, "models", "en", "ar")
    assert (expected, ready) == ("argos", ["argos"]), (expected, ready)

    module.engine_ready = lambda name, *rest: name in ("hy-mt3", "argos")
    expected, ready = e2e_smoke.expected_auto_engine(module, "models", "en", "ar")
    assert expected == "hy-mt3", "the first ready engine is not what the report expects"
    assert ready == ["hy-mt3", "argos"], ready

    def explode(*_args):
        raise RuntimeError("the engine check is broken")

    module.engine_ready = explode
    assert e2e_smoke.expected_auto_engine(module, "models", "en", "ar") == ("", [])


def test_a_machine_value_that_is_not_the_default_is_the_only_thing_named_from_the_machine():
    """من ملف الجهاز: قيمة مختلفة عن الافتراضي، ومفاتيح الافتراضي بس."""
    import video_clean as vc
    defaults = vc.default_settings()
    loaded = {"timing": "precise", "quality": defaults["quality"],
              "keys": {"google": "a-key-that-must-not-be-printed"},
              "presets": {"client": {"src": "ar"}}}
    found = e2e_smoke.machine_profile_settings(loaded, defaults)
    assert found == {"timing": "precise"}, found


def test_every_setting_that_differs_from_the_default_is_named_somewhere():
    """إعداد قيمته مش الافتراضي لازم التقرير يقول جت منين.

    التشغيل بياخد الإعدادات من تلات مصادر: البرنامج، والفحص، والجهاز. اللي
    قيمته مختلفة عن الافتراضي ومش مسمّى في التقرير هو إعداد اشتغل ومحدش
    عارف إنه اشتغل.
    """
    import video_clean as vc
    defaults = vc.default_settings()
    parser = e2e_smoke.build_parser()
    values = e2e_smoke.requested_settings(parser.parse_args(["--media", "m.mp4"]))
    settings = e2e_smoke.build_settings({"timing": "precise"}, "small", "auto", values)
    payload = {"media": "m.mp4", "media_source": "committed",
               "settings_source": "shipped model and engine only",
               "model": "small", "engine": "auto", "engine_used": "argos",
               "detected_language": "ar", "run_settings": values,
               "forced_settings": e2e_smoke.forced_settings(),
               "machine_settings": {"timing": "precise"}}
    text = _report_text(payload, [])
    unnamed = []
    for key, default in defaults.items():
        used = settings.get(key, default)
        if used != default and ("%s=" % key) not in text:
            unnamed.append(key)
    assert not unnamed, "the run used settings the report never names: %s" % unnamed


def test_the_report_says_which_settings_came_from_the_machine_profile():
    payload = {"media": "m.mp4", "media_source": "committed",
               "settings_source": "shipped model and engine only",
               "model": "small", "engine": "auto", "engine_used": "argos",
               "detected_language": "ar",
               "forced_settings": e2e_smoke.forced_settings(),
               "machine_settings": {"timing": "precise"}}
    text = _report_text(payload, [])
    assert "settings from the machine profile: timing=precise" in text, text

    payload["machine_settings"] = {}
    assert "settings from the machine profile: none" in _report_text(payload, [])


def test_ci_also_runs_the_configuration_a_user_actually_gets():
    """الفحص المفروض بيثبت المسار، مش الإعداد اللي المستخدم بياخده."""
    step = _e2e_step(_read(WORKFLOW))
    assert "--defaults-run" in step, "CI never runs the shipped configuration"
    parser = e2e_smoke.build_parser()
    assert parser.parse_args(["--media", "m.mp4"]).defaults_run is False, (
        "a local run pays for the second pass without asking for it")
    assert parser.parse_args(["--media", "m.mp4", "--defaults-run"]).defaults_run is True


def test_the_second_run_starts_from_the_shipped_defaults_and_forces_nothing():
    """التشغيل التاني بيوصل للمحرك بإعدادات `default_settings()` نفسها.

    الاختبار ده كان بيقرا نص `e2e_smoke.py` ويدوّر على `forced_settings(`
    جوه البلوك. القراءة دي بتعدّي على أي إعادة ترتيب، وبتقول حاجة عن الكود
    مش عن اللي بيوصل للمحرك. اللي بيتقاس هنا هو اللي المحرك استلمه فعلًا:
    إعدادات المرور التاني في `process_one`.
    """
    sys.path.insert(0, os.path.join(HERE, "tests"))
    from test_e2e_user_settings import _run_main  # noqa: E402

    calls = _run_main(["--defaults-run"])
    shipped = {"quality": "small", "translate_engine": "auto", "device": "auto",
               "demucs": False, "denoise": False, "clean_video": False}
    passes = calls["process_one"]
    assert len(passes) == 3, passes  # الكشف، المرور المفروض، مرور الافتراضيات
    detection, forced_pass, defaults_pass = passes
    assert detection.get("language") == "auto", detection
    assert defaults_pass == shipped, defaults_pass
    assert forced_pass != defaults_pass, (
        "the first pass and the defaults pass are the same run")
    for key in e2e_smoke.forced_settings():
        assert key not in defaults_pass, (
            "the second run forces %s, so it is not the configuration a user gets" % key)


def test_the_engine_check_is_decided_by_the_auto_order_not_by_a_constant():
    """سطر 7d لازم يتحسب من AUTO_ORDER وقت التشغيل، مش من ثابت.

    الاختبار كان بيدّي `_report_text` حمولة مصطنعة، و`expected_auto_engine`
    كان بيتختبر لوحده. فاستبدال النداء بثابت (expected="argos") كان بيسيب
    الأربعتاشر كلهم خضرا، والحساب اللي بيقرر لو التشغيل راح لمحرك تاني كان
    من غير فحص خالص. هنا النداء اللي مسار التشغيل بينده عليه هو اللي بيتنفذ:
    محرك واحد جاهز (hy-mt3)، والتشغيل استخدم argos، فلازم السطر يفشل.
    """
    module = types.SimpleNamespace(AUTO_ORDER=("hy-mt3", "index", "argos"),
                                   engine_ready=lambda name, *rest: name == "hy-mt3")

    name, ok, detail = e2e_smoke.engine_check_result(
        module, {"engine_used": "argos"}, "auto", "models", "en", "ar")
    assert name.startswith("7d "), name
    assert ok is False, detail
    assert "expected hy-mt3" in detail, detail
    assert "argos" in name or "first ready engine" in name, name

    _name, ok, detail = e2e_smoke.engine_check_result(
        module, {"engine_used": "hy-mt3"}, "auto", "models", "en", "ar")
    assert ok is True, detail

    # إعداد محرك صريح: التشغيل بيتقاس على المحرك اللي اتقال له، مش على السلسلة.
    _name, ok, detail = e2e_smoke.engine_check_result(
        module, {"engine_used": "argos"}, "argos", "models", "en", "ar")
    assert ok is True, detail
