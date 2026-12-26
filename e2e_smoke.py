# -*- coding: utf-8 -*-
"""فحص شامل للنسخة المثبتة نفسها: تفريغ، ترجمة، حرق، وبعدين فحص الناتج.

بيتشغّل جوّه الـexe (جهاز المستخدم مفيهوش بايثون):

    SubFlow4.exe --e2e --media sample.mp4 --out out [--src en] [--dst ar]
                 [--model small] [--engine auto] [--device cpu]
                 [--demucs] [--denoise] [--clean-video] [--json]

من غير `--model`/`--engine` الفحص بياخد إعدادات البرنامج الافتراضية نفسها
(video_clean.default_settings)، مش إعداد مكتوب هنا: الفحص اللي بيشغّل
tiny/argos مبيثبتش حاجة عن النسخة اللي المستخدم بياخدها.

والإعدادات اللي المستخدم بيغيّرها (الجهاز، demucs، denoise، تنقية الفيديو)
بتتطلب من هنا كمان: الفحص بيثبتها بقيمه هو، فأي قيمة تانية كانت بلا دليل من
أوله لآخره. اللي مينفعش يتفحص في المكان اللي الفحص بيشتغل فيه (كارت CUDA،
أو الخطوات الجاية مقفولة) بيتكتب في التقرير تحت "not covered here"، مش
بيتحسب متفحص.

ليه الفحص ده موجود: البناء في CI بيثبت إن المصدر بيتستورد وإن المثبّت
بيتسطّب، ومفيش حاجة بتثبت إن الملف اللي المستخدم بياخده بيقدر يفرّغ
ويدمج فعلاً. الفحص بيمشي على نفس مسار الواجهة بالظبط: `process_one`
للتفريغ، وبعده `auto_after` للترتيب والترجمة والحرق، فمفيش مسار تاني
مكتوب مخصوص للاختبار.

كل فحص بيرجع (اسم، نجح؟، تفصيل)، والنتيجة كلها بتتكتب JSON لو اتطلب
`--json`، وكود الخروج 1 لو أي فحص فشل.
"""
import argparse
import json
import os
import subprocess
import sys
import traceback


# ---------- الإعدادات اللي الفحص بيثبتها ----------

# القيم اللي الفحص بيشغّل بيها لما محدش يطلب غيرها. كل واحدة منها المستخدم
# بيغيّرها من الإعدادات، ولو الفحص فرض قيمة واحدة عليها تبقى القيمة التانية
# بلا دليل من أوله لآخره. طلب قيمة تانية من سطر الأوامر (--device/--demucs/
# --denoise/--clean-video) بيمشي على المسار الكامل ويقول "overridden".
BASELINE_SETTINGS = {"device": "cpu", "demucs": False, "denoise": False,
                     "clean_video": False, "auto_flow": True, "auto_burn": True}

# اللي التشغيل ده مش دليل عليه، وليه. بيتكتب في التقرير عشان محدش يحسبه
# متفحص: تشغيل بيفرض قيمة واحدة مش دليل على التانية.
NOT_COVERED_HERE = {
    "device=cuda": "there is no CUDA device where the e2e runs, so a GPU run "
                   "cannot be proved here; asking for it fails the device check "
                   "instead of quietly running on the processor",
    "auto_flow=off": "auto_flow is the switch that makes the translate and burn "
                     "steps run at all; with it off the run proves only the "
                     "transcript",
    "auto_burn=off": "with auto_burn off there is no burned video, so the burn "
                     "checks would have nothing to read",
}

# عدد الفحوص اللي تشغيل الـCI بيعمله بالظبط: نفس الوسائط اللي في
# build-windows.yml (--negative-control و--defaults-run، ومن غير أي تجاوز
# للإعدادات أو للموديل والمحرك). الرقم ده عقد مش حد أدنى: فحص اختفى - اتشال،
# أو اتخطّى لأن الشرط اللي بيشغّله اتغيّر - بيمين الرقم ده والتشغيل بيفشل،
# بدل ما يعدّي تحت رقم أصغر. الحد الأدنى كان بيسمح بالضبط بكده: 17 وهو بيعمل
# 25، فأي فحص يختفي بيسيب الرقم فوق الحد وما حدش بياخد باله.
EXPECTED_CHECKS = 25

# اللي الفحص بيفرضه على إعدادات الترجمة والحرق: مصدر وهدف وموضع وكلمات
# موقوتة. دي مش إعدادات البرنامج الافتراضية، والجهاز اللي بيشغّل الفحص
# مالوش إعداد محفوظ، فالتقرير بيسميها صريح بدل ما يسمّي التشغيل كله
# «افتراضيات».
FORCED_SETTINGS = {"language": "en", "audio_only": False,
                   "auto_translate_to": "ar", "position": "Bottom",
                   "word_times": True}


# ---------- أدوات صغيرة ----------

def _run(cmd, binary=False, **kwargs):
    """subprocess.run بصوت مسموع: بيرجع (code, stdout, stderr) ومش بيرمي.

    binary=True بيرجّع الـstdout بايتات زي ما هو: إطارات الفيديو الخام مش
    نص، وفكّها بـutf-8 كان بيخرّبها (كل بايت مش نص بيتحول U+FFFD) فالقياس
    كله يبقى على داتا غلط.
    """
    # الـexe بيتشغّل من غير كونسول (console=False)، فأي عملية بنناديها
    # كانت هتفتح شبّاك أسود يلمع في وش المستخدم لو الوضع ده اتشغّل بالغلط.
    kwargs.setdefault("creationflags", getattr(subprocess, "CREATE_NO_WINDOW", 0))
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          **kwargs)
    out = proc.stdout if binary else proc.stdout.decode("utf-8", "replace")
    return (proc.returncode, out, proc.stderr.decode("utf-8", "replace"))


def probe_video_stream(ffprobe, path):
    """كوديك الفيديو في الملف، أو "" لو مفيش مسار فيديو.

    بيتقرا من الملف المنتج نفسه: وجود ملف بحجم ما مش دليل إنه فيديو.
    """
    if not path or not os.path.exists(path):
        return ""
    # من `_run` مش من subprocess مباشرة: كل عملية من هنا بتتشغّل بلا كونسول،
    # والقاعدة إن مفيش مكان تاني بيفتح عملية بنفسه.
    code, out, _err = _run([ffprobe, "-v", "error", "-select_streams", "v:0",
                            "-show_entries", "stream=codec_name",
                            "-of", "default=nw=1:nk=1", path], timeout=60)
    text = (out or "").strip()
    return text.splitlines()[0].strip() if code == 0 and text else ""


def probe_duration(ffprobe, path):
    """طول الملف بالثواني، أو None لو ffprobe ما قدرش يقراه."""
    if not ffprobe or not path or not os.path.exists(path):
        return None
    code, out, _err = _run([ffprobe, "-v", "error", "-show_entries",
                            "format=duration", "-of",
                            "default=nw=1:nk=1", path])
    if code != 0:
        return None
    try:
        return float(out.strip())
    except ValueError:
        return None


def probe_size(ffprobe, path):
    """(العرض، الطول) بالبكسل، أو (0، 0) لو ما قدرناش نقراهم."""
    if not ffprobe or not path or not os.path.exists(path):
        return (0, 0)
    code, out, _err = _run([ffprobe, "-v", "error", "-select_streams", "v:0",
                            "-show_entries", "stream=width,height", "-of",
                            "csv=s=x:p=0", path])
    if code != 0:
        return (0, 0)
    try:
        width, height = out.strip().split("x")[:2]
        return (int(width), int(height))
    except ValueError:
        return (0, 0)


def gray_frame(ffmpeg, path, at):
    """إطار واحد رمادي (8-bit) عند اللحظة at، أو None.

    بنقرا البايتات الخام بدل ما نصدّر صورة: مفيش مكتبة صور في الـexe،
    وده أرخص وأدق من تحليل PNG.
    """
    if not ffmpeg or not path:
        return None
    code, out, _err = _run([ffmpeg, "-v", "error", "-ss", "%.3f" % at,
                            "-i", path, "-frames:v", "1", "-pix_fmt", "gray",
                            "-f", "rawvideo", "-"], binary=True)
    if code != 0 or not out:
        return None
    return out


def bright_fraction(frame, size, band=(0.68, 1.0), threshold=200):
    """نسبة البكسلات الفاتحة جدًا في شريط أسفل الكادر.

    الترجمة المحروقة بيضا على خلفية غامقة، فالشريط اللي فيه سطور بيبقى
    فيه بكسلات كتير فوق 200. الشريط اللي مفيهوش ترجمة بيبقى صفر تقريبًا
    مهما كانت الصورة، وده اللي بيخلّي الرقم ده دليل حقيقي على الحرق.
    """
    if not frame or not size:
        return None
    width, height = size
    if not width or not height or len(frame) != width * height:
        return None
    start = int(height * band[0])
    rows = frame[start * width:]
    if not rows:
        return None
    bright = sum(1 for byte in rows if byte >= threshold)
    return bright / float(len(rows))


def read_cues(path):
    """(عدد السطور، عدد الحروف) من SRT، بقراءة بسيطة من غير أي مكتبة."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    except OSError:
        return 0, 0
    cues, chars = 0, 0
    for block in text.replace("\r\n", "\n").split("\n\n"):
        lines = [line.strip() for line in block.split("\n") if line.strip()]
        if len(lines) >= 2 and "-->" in lines[1 if lines[0].isdigit() else 0]:
            body = lines[2:] if lines[0].isdigit() else lines[1:]
            body = [line for line in body if "-->" not in line]
            if body:
                cues += 1
                chars += sum(len(line) for line in body)
    return cues, chars


def has_arabic(text):
    return any("\u0600" <= ch <= "\u06ff" for ch in text or "")


def arabic_chars(text):
    return sum(1 for ch in text or "" if "\u0600" <= ch <= "\u06ff")


def latin_letters(text):
    return sum(1 for ch in text or "" if "a" <= ch.lower() <= "z")


def file_text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return ""


# ---------- الفحص ----------

class Report(object):
    def __init__(self):
        self.checks = []

    def add(self, name, passed, detail=""):
        self.checks.append({"check": name, "ok": bool(passed),
                            "detail": str(detail)[:400]})
        print("  %s  %-34s %s" % ("PASS" if passed else "FAIL", name, detail))
        return bool(passed)

    def skip(self, name, reason):
        """فحص مااتعملش، بسبب مكتوب: مش فحص ناجح، ومش فحص اختفى."""
        self.checks.append({"check": name, "ok": True, "skipped": str(reason)[:400],
                            "detail": "skipped: %s" % str(reason)[:360]})
        print("  SKIP  %-34s %s" % (name, reason))
        return True

    @property
    def ok(self):
        # all() على تقرير فاضي بترجع True: تشغيل ما عملش ولا فحص كان بيقول
        # «نجح». مفيش فحص معناه مفيش دليل، مش دليل على النجاح.
        return bool(self.checks) and all(item["ok"] for item in self.checks)


def resolve_settings(shipped, model=None, engine=None):
    """(الموديل، المحرك، مصدرهما) للتشغيل، من إعدادات البرنامج الافتراضية.

    ليه ده هنا وليس في main: الفحص لازم يشغّل اللي المستخدم بياخده. لما
    الموديل والمحرك كانوا مكتوبين في الفحص (tiny/argos) وبره في الـworkflow
    كمان، الـCI كان بيثبت إعدادات مفيش مستخدم بياخدها. دلوقتي القيمة
    الافتراضية بتتقرأ من `video_clean.default_settings`، فأي تغيير في
    الافتراضي بيوصل للفحص تلقائيًا.

    التجاوز (`--model`/`--engine`) مسموح لتشغيل محلي أرخص، وبيتسجل في
    التقرير كـ"overridden" عشان ما يعدّيش على إنه الفحص اللي في الـCI.

    الاسم "shipped model and engine only" بيقول اللي التشغيل بيثبته فعلًا:
    الموديل والمحرك من إعدادات البرنامج. باقي الإعدادات مفروضة في
    `forced_settings`، والتقرير بيسميها بدل ما يسمّي التشغيل كله «افتراضيات».
    """
    shipped = shipped or {}
    shipped_model = str(shipped.get("quality") or "")
    shipped_engine = str(shipped.get("translate_engine") or "")
    resolved_model = str(model or shipped_model)
    resolved_engine = str(engine or shipped_engine)
    source = ("shipped model and engine only"
              if (resolved_model, resolved_engine) == (shipped_model, shipped_engine)
              else "overridden")
    return resolved_model, resolved_engine, source


def requested_settings(args):
    """الإعدادات اللي الفحص بيشغّل بيها: قيمة الفحص، إلا اللي اللي بيشغّله
    طلبه صريح من سطر الأوامر.

    الستة دول هما اللي المستخدم بيغيّرهم والفحص كان بيفرضهم كلهم، فمكان
    الشكوى: التشغيل اللي بيطلب `--denoise` بقى بيثبت المسار ده فعلًا.
    """
    values = dict(BASELINE_SETTINGS)
    for key in BASELINE_SETTINGS:
        asked = getattr(args, key, None)
        if asked is not None:
            values[key] = asked
    return values


def expected_checks_for(args, values):
    """الرقم المتوقع للفحوص، أو None لتشغيل مش هو تشغيل الـCI.

    تشغيل محلي بوسائط أقل، أو بإعداد متجاوز، أو بموديل أو محرك مطلوب صراحة،
    بيعمل فحوص مختلفة - ومقارنته بالرقم ده مش قياس، فبنقول «مش ده التشغيل»
    بدل ما نفشل تشغيل سليم. الرقم بيتقارن في التشغيل اللي الـCI بيعمله بالظبط.
    """
    if not (getattr(args, "negative_control", None) and getattr(args, "defaults_run", False)):
        return None
    if getattr(args, "model", None) or getattr(args, "engine", None):
        return None
    if changed_settings(values):
        return None
    # الرقم بيوصف تشغيل الـCI بالظبط: عربي -> إنجليزي. تشغيل بلغتين تانيين
    # بيعمل فحوص مختلفة (فحوص المصدر العربي مش بتنطبق)، فمقارنته بالرقم ده
    # مش قياس - واللي بيحرس الاختفاء هو فحص "0 no check disappeared".
    if (str(getattr(args, "src", "") or "").lower() != "ar"
            or str(getattr(args, "dst", "") or "").lower() != "en"):
        return None
    return EXPECTED_CHECKS


def changed_settings(values):
    """أسماء الإعدادات اللي الفحص اتبنى بقيمة غير قيمته هو.

    دي اللي بتخلّي التشغيل مش تشغيل الافتراضيات، حتى لو الموديل والمحرك
    جايين من البرنامج.
    """
    return sorted(key for key in BASELINE_SETTINGS
                  if (values or {}).get(key) != BASELINE_SETTINGS[key])


def machine_profile_settings(loaded, defaults):
    """الإعدادات اللي جاية من ملف الجهاز وقيمتها مش القيمة الافتراضية.

    `build_settings` بتبدأ من `load_settings()`، فأي إعداد مش في القائمة
    المفروضة ومش مطلوب من سطر الأوامر بييجي من الجهاز. لو قيمته هي الافتراضي
    مفيش فرق، ولو مختلفة فالتشغيل ده مش تشغيل افتراضي في الحاجة دي، والتقرير
    لازم يقول كده بدل ما يسيب القارئ يفترض إن كل حاجة من البرنامج.

    المفاتيح اللي بتترجع هي مفاتيح `default_settings()` بس: ملف الجهاز فيه
    مفاتيح ومسارات وقوالب، وطبعها في تقرير بيتنشر مش مقصود.
    """
    found = {}
    for key in (defaults or {}):
        if key in (loaded or {}) and loaded[key] != defaults[key]:
            found[key] = loaded[key]
    return found


def expected_auto_engine(module, models_dir, src, dst):
    """أول محرك جاهز في AUTO_ORDER: الاختيار اللي «تلقائي» بيعمله فعلًا.

    «auto» مش أي محرك في السلسلة: السلسلة بتاخد أول واحد جاهز. فحص بيقبل أي
    عضو فيها بيقبل تشغيل اختار التاني وساب الأول جاهز، وده الفرق بين «المحرك
    اللي السلسلة اختارته» و«محرك من السلسلة».
    """
    ready = []
    for candidate in getattr(module, "AUTO_ORDER", ()):
        try:
            if module.engine_ready(candidate, models_dir, src, dst):
                ready.append(candidate)
        except Exception:
            continue
    return (ready[0] if ready else ""), ready


def add_engine_check(report, module, payload, engine_name, models_dir, src, dst):
    """7d: المحرك اللي اشتغل فعلًا، مقابل أول محرك جاهز في AUTO_ORDER.

    auto ممنوع يوصل لمحرك أونلاين أو غير رسمي (قاعدة المنتج)، فلازم يكون من
    AUTO_ORDER — وأول واحد جاهز تحديدًا، مش أي عضو في السلسلة.

    الحساب هنا مش في مسار التشغيل مباشرةً، عشان اختبار يقدر يشغّل نفس النداء
    اللي التشغيل بيشغّله. لما كان الحساب مكتوبًا جوّه مسار التشغيل، الاختبار
    الوحيد كان بيدّي `expected_auto_engine` مدخلات مصطنعة، فاستبدال النداء
    بثابت كان بيسيب كل الاختبارات خضرا.
    """
    expected, ready = expected_auto_engine(module, models_dir, src, dst)
    if engine_name == "auto":
        allowed = (expected,) if expected else tuple(getattr(module, "AUTO_ORDER", ()))
        wanted = ("the first ready engine in AUTO_ORDER" if expected
                  else "an engine from AUTO_ORDER, none reports ready here")
    else:
        allowed = (engine_name,)
        wanted = "the engine the run was told to use"
    return report.add("7d translation engine is %s" % wanted,
                      payload.get("engine_used") in allowed,
                      "used %s, expected %s (engine setting %s, ready: %s)"
                      % (payload.get("engine_used") or "nothing", expected or "none",
                         engine_name, ", ".join(ready) or "none"))


def report_source(shipped_source, changed):
    """سطر "settings:" في التقرير: تشغيل غيّر قيمة من إعدادات المستخدم مش
    تشغيل افتراضي، وبوابة الـCI اللي بتطلب "shipped model and engine only"
    ما بتقبلوش."""
    return "overridden" if changed else shipped_source


def forced_settings(src="en", dst="ar"):
    """الإعدادات اللي الفحص بيفرضها عشان الترجمة والحرق يشتغلوا أصلًا.

    مصدر وهدف وموضع وكلمات موقوتة، وaudio_only مقفول. المستخدم بيغيّر كل
    واحدة منهم من الإعدادات، والفحص مش بيقرا إعداداته، فالقيم دي بلا دليل
    على قيمته. التقرير بيسميها عشان سطر "settings:" يقول بالظبط اللي اشتغل.
    """
    values = dict(FORCED_SETTINGS)
    values.update({"language": src, "auto_translate_to": dst})
    return values


def build_settings(loaded, model, engine_name, values, src="en", dst="ar"):
    """الإعدادات اللي بتوصل للمحرك: المحفوظ على الجهاز، وفوقه اللي الفحص
    بيثبته، وفوقهم القيم اللي اتطلبت."""
    settings = dict(loaded or {})
    settings.update({"quality": model, "translate_engine": engine_name})
    settings.update(forced_settings(src, dst))
    settings.update(values or {})
    return settings


def device_check(requested, used):
    """(نجح؟، تفصيل): الجهاز اللي طلبناه هو اللي اشتغل فعلًا.

    "auto" معناها اللي الجهاز يختاره، فمقبول لو طلع cpu أو cuda. "cuda" على
    جهاز مفيهوش كارت بيرجع cpu من غير ما يقول - وده بالظبط اللي السطر ده
    بيمنعه.
    """
    requested, used = str(requested or ""), str(used or "")
    if not used:
        return False, "could not tell which device ran (asked for %s)" % (requested or "nothing")
    if requested == "auto":
        return used in ("cpu", "cuda"), "auto chose %s" % used
    return used == requested, "asked for %s, ran on %s" % (requested or "nothing", used)


def describe_settings(values):
    """سطر واحد يقول كل قيمة شغّل بيها الفحص."""
    parts = []
    for key in ("device", "demucs", "denoise", "clean_video", "auto_flow", "auto_burn"):
        value = (values or {}).get(key)
        if isinstance(value, bool):
            value = "on" if value else "off"
        parts.append("%s=%s" % (key, value))
    return ", ".join(parts)


def describe_values(values):
    """نفس الشكل، لأي قاموس: مفتاح=قيمة بترتيبه هو، والمفتاح المنطقي on/off."""
    parts = []
    for key, value in (values or {}).items():
        if isinstance(value, bool):
            value = "on" if value else "off"
        parts.append("%s=%s" % (key, value))
    return ", ".join(parts)


def not_covered(device_used=""):
    """اللي التشغيل ده مش دليل عليه. مش قايمة ثابتة: الجهاز اللي اشتغل فعلًا
    هو اللي بيقول إذا كان cuda اتغطّى ولا لأ."""
    missing = dict(NOT_COVERED_HERE)
    if str(device_used) == "cuda":
        missing.pop("device=cuda", None)
    return missing


def build_parser():
    """الوسائط: مفيش افتراضي مكتوب هنا للموديل أو المحرك.

    None معناها «اللي البرنامج بيبدأ بيه»، وبتتحوّل في `resolve_settings`.
    نفس الشيء لإعدادات المستخدم: None معناها «قيمة الفحص» (BASELINE_SETTINGS)،
    والتشغيل اللي بيطلب قيمة تانية بيتكتب "overridden".
    """
    parser = argparse.ArgumentParser(prog="SubFlow4.exe --e2e")
    parser.add_argument("--media", required=True, help="فيديو أو صوت قصير للفحص")
    parser.add_argument("--out", default="", help="مجلد تقرير الفحص")
    parser.add_argument("--src", default="en", help="لغة الكلام في الملف")
    parser.add_argument("--dst", default="ar", help="لغة الترجمة المطلوبة")
    # تشغيل تاني من غير أي إعداد مفروض: هو ده اللي المستخدم بياخده فعلًا،
    # والتشغيل المفروض لوحده بيثبت المسار مش الإعداد
    parser.add_argument("--defaults-run", action="store_true",
                        help="also run the pipeline once with nothing forced, from "
                             "default_settings(), and check it produces a file")
    parser.add_argument("--model", default=None,
                        help="حجم موديل التفريغ. الافتراضي: حجم البرنامج (مش tiny)")
    parser.add_argument("--engine", default=None,
                        help="محرك الترجمة. الافتراضي: محرك البرنامج (auto، مش argos)")
    # إعدادات المستخدم اللي الفحص كان بيثبتها بنفسه. الافتراضي (None) هو قيمة
    # الفحص نفسها، فتشغيل الـCI ما بيتغيّرش؛ واللي بيطلب قيمة تانية بيثبت إن
    # المسار شغال بيها كمان.
    parser.add_argument("--device", default=None, choices=("auto", "cpu", "cuda"),
                        help="جهاز التشغيل (video_clean.DEVICES). الافتراضي: %s"
                        % BASELINE_SETTINGS["device"])
    parser.add_argument("--demucs", action=argparse.BooleanOptionalAction, default=None,
                        help="فصل الموسيقى قبل التفريغ (محتاج حزمة demucs على الجهاز)")
    parser.add_argument("--denoise", action=argparse.BooleanOptionalAction, default=None,
                        help="تنقية الصوت قبل التفريغ")
    parser.add_argument("--clean-video", action=argparse.BooleanOptionalAction, default=None,
                        help="تنقية الفيديو قبل التفريغ")
    parser.add_argument("--media-source", default="unknown",
                        help="من فين الملف جه (المقطع الملتزم، أو SAPI) — بيتكتب في التقرير")
    parser.add_argument("--negative-control", default="",
                        help="مقطع إنجليزي: نفس كود الكشف لازم يقول en عليه")
    parser.add_argument("--json", action="store_true", help="اكتب التقرير JSON")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)

    media = os.path.abspath(args.media)
    out_dir = os.path.abspath(args.out or os.path.join(os.getcwd(), "e2e-report"))
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError:
        pass

    report = Report()
    payload = {"real_run": True, "media": media, "src": args.src, "dst": args.dst,
               "model": args.model, "engine": args.engine,
               "media_source": args.media_source, "checks": report.checks}

    if not report.add("1 media exists", os.path.exists(media), media):
        return _finish(report, payload, out_dir, args)

    # المحرك بيقفل بـSystemExit لو ملفاته ناقصة (مش Exception)، والفحص لازم
    # يطلّع تقرير في الحالة دي كمان بدل ما يموت من غير أثر.
    try:
        import engine
        import video_clean as vc
        import translate as tr
    except BaseException:
        report.add("2 engine loads", False, traceback.format_exc().splitlines()[-1])
        return _finish(report, payload, out_dir, args)

    # الـexe بيتشغّل من غير كونسول (console=False)، فالسجل هو المكان الوحيد اللي
    # التتبع الكامل بيتحفظ فيه. من غير start_log الدالة log() بترجع فورًا وما
    # بتكتبش أي حاجة، وساعتها تقرير فاشل بيبقى فيه آخر سطر بس.
    try:
        vc.start_log()
    except BaseException:
        pass

    ffmpeg = vc.tool_path("ffmpeg")
    ffprobe = vc.tool_path("ffprobe")
    report.add("2 ffmpeg found", bool(ffmpeg), ffmpeg or "not found")
    report.add("2b ffprobe found", bool(ffprobe), ffprobe or "not found")

    source_seconds = probe_duration(ffprobe, media)
    payload["source_seconds"] = source_seconds
    report.add("3 media readable", source_seconds is not None,
               "%.2fs" % source_seconds if source_seconds else "unreadable")

    # الترجمة الأوفلاين محتاجة موديل على القرص. بنسطّبه هنا صريح بدل ما
    # auto_after يتخطى الترجمة بهدوء ويفضل الفحص أخضر من غير ترجمة.
    #
    # الموديل والمحرك من إعدادات البرنامج الافتراضية (video_clean.default_settings)
    # مش من إعدادات محفوظة على الجهاز: الجهاز اللي بيشغّل الفحص مش هو اللي
    # المستخدم بيشغّل عليه، والفحص لازم يقول إن اللي بيشحنه شغال.
    shipped = vc.default_settings()
    model, engine_name, settings_source = resolve_settings(
        shipped, args.model, args.engine)
    payload.update({"model": model, "engine": engine_name,
                    "shipped_model": shipped.get("quality"),
                    "shipped_engine": shipped.get("translate_engine"),
                    "settings_source": settings_source})

    # إعدادات المستخدم: اللي الفحص بيثبته، وأي قيمة طلبها اللي بيشغّل الفحص
    # من سطر الأوامر. التشغيل اللي بيغيّر واحدة منهم بيتكتب "overridden"،
    # فبوابة الـCI (اللي بتطلب سطر "shipped model and engine only") ما بتقبلوش.
    values = requested_settings(args)
    changed = changed_settings(values)
    loaded = vc.load_settings()
    payload.update({"settings_source": report_source(settings_source, changed),
                    "run_settings": values, "settings_changed": changed,
                    "forced_settings": forced_settings(args.src, args.dst),
                    # اللي جاي من ملف الجهاز، مش من الافتراضي: من غير السطر ده
                    # تشغيل على جهاز فيه إعدادات محفوظة بيتقري كأنه افتراضي
                    "machine_settings": machine_profile_settings(
                        loaded, vc.default_settings())})
    settings = build_settings(loaded, model, engine_name, values,
                              src=args.src, dst=args.dst)

    # Argos هو احتياطي auto المضمون (AUTO_ORDER)، فوجوده لازم في الحالتين:
    # محرك صريح argos، أو auto اللي ممكن ينزل عليه لو Hy-MT3 مش جاهز.
    needs_argos = engine_name in ("argos", "auto")
    missing = tr.missing(vc.MODELS_DIR, args.src, args.dst) if needs_argos else []
    if missing:
        print("installing translation model(s): %s" % ", ".join(missing))
        for pair in missing:
            tr.install(vc.MODELS_DIR, pair,
                       progress=lambda *a, **k: None, cancel=None)
    report.add("4 translation model present", not tr.missing(
        vc.MODELS_DIR, args.src, args.dst) if needs_argos else True,
        ", ".join(tr.missing(vc.MODELS_DIR, args.src, args.dst)) or "ready")
    # Hy-MT3 مش بيتسطّب من هنا (نموذج 1.35 جيجا وخادم بيجيبه المستخدم)،
    # فالتقرير بيقول جاهز ولا لأ عشان اللي بيقرأ يعرف أي محرك auto اختار.
    try:
        hy_ready = bool(tr.engine_ready("hy-mt3", vc.MODELS_DIR, args.src, args.dst))
    except Exception:
        hy_ready = False
    payload["hy_mt3_ready"] = hy_ready

    # الجهاز اللي اشتغل فعلًا. "cuda" اللي بتنزل على المعالج بهدوء هي الفحص
    # اللي بيقول إنه جرب الكارت وهو ما جربهوش.
    try:
        device_used = str(vc.model_args(settings).get("device") or "")
    except Exception:
        device_used = ""
    payload["device_used"] = device_used
    payload["not_covered"] = not_covered(device_used)
    device_ok, device_detail = device_check(values.get("device"), device_used)
    report.add("4b the device that ran is the one asked for", device_ok, device_detail)

    def status(text):
        # المحرك بيبعت الرسائل مؤجلة (مفتاح + معاملات) مش نص جاهز، و"%s" % tuple
        # بيرمي TypeError، فبنمرّرها على vc.render اللي بيعرف الشكلين.
        print("status: %s" % vc.render(text))

    def progress(percent, eta=None, note="", busy=False):
        if percent is not None:
            print("progress: %s%%" % int(percent))

    def detect_language(path, label):
        """لغة الملف من الموديل نفسه، بـlanguage=auto ومن غير أي إجبار.

        ليه: المحرك بيمرّر اللغة المطلوبة لـfaster-whisper، واللي بيرجّعها زي
        ما هي باحتمال 1.0 — فالفحص اللي بيقرا الرقم ده بعد إجبار اللغة مش كشف،
        هو قراءة للقيمة اللي إحنا بعتناها. هنا بنشغّل نفس مسار التفريغ بالظبط
        بس من غير إجبار، فالرقم اللي بيرجع هو رأي الموديل.
        """
        probe = dict(settings)
        probe.update({"language": "auto", "auto_flow": False,
                      "auto_translate_to": "off"})
        try:
            engine.process_one(path, probe, engine.new_job(), lambda t: None,
                               lambda *a, **k: None)
            return str(engine.detected_language() or "")
        except Exception:
            vc.log("e2e: the %s detection pass failed\n%s"
                   % (label, traceback.format_exc()))
            return ""

    detected_language = detect_language(media, "clip")
    payload["detected_language"] = detected_language
    control_language = ""
    if args.negative_control:
        control_language = detect_language(os.path.abspath(args.negative_control),
                                           "control")
        payload["control_language"] = control_language

    job = engine.new_job()
    try:
        srt, txt, extras, rows = engine.process_one(media, settings, job,
                                                    status, progress)
    except Exception:
        vc.log("e2e: transcribe failed\n" + traceback.format_exc())
        report.add("5 transcribe", False, traceback.format_exc().splitlines()[-1])
        return _finish(report, payload, out_dir, args)

    payload["srt"] = srt
    cues, chars = read_cues(srt)
    payload["cues"] = cues
    report.add("5 transcribe", os.path.exists(srt) and cues >= 2 and chars >= 20,
               "%d cues, %d chars" % (cues, chars))

    # لما الملف عربي: اللغة المكتشفة لازم تبقى عربي، والنص لازم يبقى بحروف
    # عربية. الاتنين دول هما اللي بيثبتوا إن الموديل سمع عربي فعلاً، مش إن
    # الملف اتدخل عليه نص إنجليزي أو إن التفريغ رجع فاضي.
    arabic_source = str(args.src or "").lower().startswith("ar")
    declare_source_skips(report, args)
    if arabic_source:
        # 5a بيقرا نتيجة مرور الكشف (auto) مش القيمة اللي إحنا فرضناها
        report.add("5a detected language is Arabic",
                   payload.get("detected_language") == "ar",
                   "auto-detected: %s" % (payload.get("detected_language") or "nothing"))
        srt_text = file_text(srt)
        report.add("5b transcript is Arabic script", arabic_chars(srt_text) >= 20,
                   "%d Arabic characters" % arabic_chars(srt_text))
        if args.negative_control:
            # الدليل إن الفحص ده ممكن يفشل: نفس الكود على مقطع إنجليزي لازم
            # يقول en. من غير السطر ده الادعاء كله بلا سند.
            report.add("5c control: English clip is English",
                       control_language == "en",
                       "control auto-detected: %s" % (control_language or "nothing"))

    # المحرك اللي ترجم فعلًا: auto بيختار، والفحص لازم يقول أي واحد اشتغل
    # بدل ما يفترض. في CI Hy-MT3 مش مسطّب، فالمتوقع Argos؛ وعلى جهاز فيه
    # Hy-MT3 المتوقع هو. المهم إن اللي اشتغل يكون من AUTO_ORDER، مش أونلاين.
    used_engine = [""]

    def on_engine(name):
        used_engine[0] = str(name or "")

    try:
        auto = engine.auto_after(media, srt, settings, status, job,
                                 on_engine=on_engine)
    except Exception:
        vc.log("e2e: the automatic next steps failed\n" + traceback.format_exc())
        report.add("6 next steps", False, traceback.format_exc().splitlines()[-1])
        return _finish(report, payload, out_dir, args)

    payload["engine_used"] = used_engine[0] or str(auto.get("engine") or "")
    payload["auto"] = {key: auto.get(key) for key in
                       ("srt", "translated", "burned", "notes", "errors", "state")}
    report.add("6 next steps without errors", not auto.get("errors"),
               auto.get("errors") or "none")

    translated = auto.get("translated") or ""
    t_cues, t_chars = read_cues(translated) if translated else (0, 0)
    t_text = file_text(translated)
    payload["translated_cues"] = t_cues
    payload["translated_chars"] = t_chars
    report.add("7 translate produced a file",
               bool(translated) and os.path.exists(translated) and t_cues >= 2,
               "%d cues, %d chars" % (t_cues, t_chars))
    if args.dst == "ar":
        report.add("7b translation is Arabic", has_arabic(t_text),
                   "%.0f%% Arabic characters" % (
                       100.0 * arabic_chars(t_text) / max(1, len(t_text))))
    elif args.dst == "en":
        report.add("7b translation is English", latin_letters(t_text) >= 20,
                   "%d Latin letters" % latin_letters(t_text))
    report.add("7c translation is not the source text",
               bool(t_text) and t_text.strip() != file_text(srt).strip(),
               "compared with the source srt")
    add_engine_check(report, tr, payload, engine_name,
                     vc.MODELS_DIR, args.src, args.dst)

    burned = auto.get("burned") or ""
    payload["burned"] = burned
    # الحجم مش دليل: 100000 بايت رقم بيوصف المقطع اللي اتقاس عليه (20 ثانية)،
    # ومقطع 7 ثواني سليم بيطلع أصغر منه. الدليل إن الملف موجود، وفيه مسار
    # فيديو، وطوله زي طول المصدر - والتلاتة دول بيتقروا من الملف نفسه.
    burned_ok = bool(burned) and os.path.exists(burned) and os.path.getsize(burned) > 0
    report.add("8 burn produced a video", burned_ok,
               "%d bytes" % os.path.getsize(burned) if burned_ok else burned or "missing")
    if burned_ok:
        video_stream = probe_video_stream(ffprobe, burned)
        payload["burned_video_stream"] = video_stream
        report.add("8a the burned file has a video stream", bool(video_stream),
                   video_stream or "no video stream in the file")

    burned_seconds = probe_duration(ffprobe, burned)
    payload["burned_seconds"] = burned_seconds
    if burned_ok and source_seconds and burned_seconds:
        drift = abs(burned_seconds - source_seconds)
        report.add("8b burned length matches", drift <= 0.5,
                   "source %.2fs, burned %.2fs, drift %.2fs"
                   % (source_seconds, burned_seconds, drift))

    # الدليل الحقيقي على الحرق: شريط الترجمة في الكادر. بنقيس ثلاث لحظات
    # ونطلب واحدة على الأقل يبان فيها فرق واضح، عشان لحظة ساقطة في فراغ
    # بين سطرين ما تفشّلش الفحص من غير سبب.
    if burned_ok and source_seconds:
        marks = [max(0.2, source_seconds * f) for f in (0.25, 0.5, 0.75)]
        size = probe_size(ffprobe, media)
        payload["frame_size"] = size
        before, after = [], []
        for at in marks:
            before.append(bright_fraction(gray_frame(ffmpeg, media, at), size))
            after.append(bright_fraction(gray_frame(ffmpeg, burned, at), size))
        payload["bright_fraction"] = {"at": marks, "source": before, "burned": after}
        pairs = [(b, a) for b, a in zip(before, after) if a is not None and b is not None]
        gains = [a - b for b, a in pairs]
        best = max(gains) if gains else None
        report.add("9 subtitles are visible in the burned video",
                   best is not None and best >= 0.005,
                   "best bottom-band gain %.4f over %d sample(s)" % (best, len(gains))
                   if best is not None else "could not read frames")

    # 9f-9i: حرق الترجمة العربية نفسها، والقياس على الملف اللي اتسلّم.
    #
    # العيب: كل اللي فوق بيحرق ترجمة إنجليزي (ar -> en)، فالمنتج العربي ما
    # اتجربش فيه ولا مرة على البناء المسطّب: تشكيل الحروف، والخط، واتجاه
    # السطر، والنتيجة اللي المستخدم بيشوفها. الحرق هنا بالنص العربي اللي
    # التفريغ نفسه طلعه، والقياس على الكادر اللي في الملف الناتج - مش على
    # كود الخروج، لأن أمر بينجح وملف من غير حرف مش تسليم.
    # نفس اختبار اللغة اللي في البلوك اللي فوق: `--src AR` أو `ar-EG`
    # كانوا بيعدّوا من غير ما يشغلوا ولا فحص من الأربعة، والفحص يفضل أخضر.
    if str(args.src or "").lower().startswith("ar") and srt and os.path.exists(srt):
        transcript_text = file_text(srt)
        report.add("9f the transcript being burned is Arabic",
                   arabic_chars(transcript_text) >= 20,
                   "%d Arabic characters in the transcript" % arabic_chars(transcript_text))
        arabic_burned = ""
        try:
            arabic_burned = engine.burn(media, srt, engine.new_job(), status,
                                        engine.auto_style(dict(settings), srt))
        except Exception:
            vc.log("e2e: the Arabic burn failed\n" + traceback.format_exc())
            arabic_burned = ""
        payload["arabic_burned"] = arabic_burned
        arabic_ok = (bool(arabic_burned) and os.path.exists(arabic_burned)
                     and os.path.getsize(arabic_burned) > 100000)
        report.add("9g burning the Arabic transcript produced a video", arabic_ok,
                   "%d bytes" % os.path.getsize(arabic_burned) if arabic_ok
                   else (arabic_burned or "missing"))
        if arabic_ok:
            # 9h بتتضاف دايمًا لما يكون فيه ملف: مدة ما تتقريش معناها إن الملف
            # اللي اتسلّم مش مفهوم، مش إن الفحص مالوش لازمة. الفحص اللي بيختفي
            # لما القياس يفشل بيسيب أخضر على ملف مجهول.
            arabic_seconds = probe_duration(ffprobe, arabic_burned)
            if not source_seconds or not arabic_seconds:
                report.add("9h the Arabic burn matches the source length", False,
                           "could not read the length: source %r, burned %r"
                           % (source_seconds, arabic_seconds))
            else:
                drift = abs(arabic_seconds - source_seconds)
                report.add("9h the Arabic burn matches the source length", drift <= 0.5,
                           "source %.2fs, burned %.2fs, drift %.2fs"
                           % (source_seconds, arabic_seconds, drift))
            # النص العربي لازم يبان في الكادر، بنفس قياس الحرق الإنجليزي فوق.
            # من غير السطر ده "اتحرق" معناها إن الأمر نجح، مش إن حرف بان.
            if source_seconds:
                marks = [max(0.2, source_seconds * f) for f in (0.25, 0.5, 0.75)]
                size = probe_size(ffprobe, media)
                before, after = [], []
                for at in marks:
                    before.append(bright_fraction(gray_frame(ffmpeg, media, at), size))
                    after.append(bright_fraction(gray_frame(ffmpeg, arabic_burned, at), size))
                payload["arabic_bright_fraction"] = {"at": marks, "source": before,
                                                     "burned": after}
                pairs = [(b, a) for b, a in zip(before, after)
                         if a is not None and b is not None]
                gains = [a - b for b, a in pairs]
                best = max(gains) if gains else None
                report.add("9i the Arabic subtitle is visible in the burned video",
                           best is not None and best >= 0.005,
                           "best bottom-band gain %.4f over %d sample(s)"
                           % (best, len(gains)) if best is not None
                           else "could not read frames")

    # 10: تشغيل تاني بالإعدادات اللي المستخدم بياخدها فعلًا: مفيش إعداد مفروض،
    # والبداية من `default_settings()` مش من ملف الجهاز. التشغيل اللي فوق
    # بيثبت إن المسار شغال بإعدادات الفحص؛ ده بيثبت الإعداد اللي المستخدم
    # بياخده، والبوابة بتفشل لو ده وقف يشتغل.
    if args.defaults_run:
        defaults = dict(vc.default_settings())
        payload["defaults_run_settings"] = defaults
        try:
            srt2, _txt2, _extras2, _rows2 = engine.process_one(
                media, dict(defaults), engine.new_job(), status, progress)
            auto2 = engine.auto_after(media, srt2, dict(defaults), status,
                                      engine.new_job())
        except Exception:
            vc.log("e2e: the shipped-defaults run failed\n" + traceback.format_exc())
            report.add("10 shipped defaults run", False,
                       traceback.format_exc().splitlines()[-1])
        else:
            produced = bool(srt2) and os.path.exists(srt2) and os.path.getsize(srt2) > 0
            errors = list((auto2 or {}).get("errors") or [])
            payload["defaults_run_srt"] = srt2
            report.add("10 shipped defaults run", produced and not errors,
                       "%s (%d bytes), settings from default_settings()%s"
                       % (os.path.basename(srt2 or ""),
                          os.path.getsize(srt2) if produced else 0,
                          "" if not errors else ", errors: %s" % errors))
            # الافتراضي للمستخدم الجديد: تفريغ وبس - مفيش ترجمة ومفيش حرق،
            # وده مقصود: حد بيفتح البرنامج أول مرة ما ينفعش ياخد ترجمة وحرق
            # ما طلبهمش. السطور اللي تحت بتقيس اللي الافتراضي بيعمله فعلًا،
            # فاليوم اللي حد يغيّره فيه - بقرار أو بالغلط - الفحص بيقول
            # قبل ما المستخدم يشوف النتيجة.
            translated2 = (auto2 or {}).get("translated") or ""
            burned2 = (auto2 or {}).get("burned") or ""
            payload["defaults_run_translated"] = translated2
            payload["defaults_run_burned"] = burned2
            report.add("10b shipped defaults translate nothing", not translated2,
                       "translated file: %s" % (translated2 or "none"))
            report.add("10c shipped defaults burn nothing", not burned2,
                       "burned file: %s" % (burned2 or "none"))

    return _finish(report, payload, out_dir, args)


def declare_source_skips(report, args):
    """الفحوص اللي بتخص المصدر العربي بتتسجل مخطّاة لما المصدر مش عربي.

    مش بتختفي: التقرير لازم يقول إيه اللي اتفحص وإيه اللي لأ وليه.
    """
    if str(getattr(args, "src", "") or "").lower().startswith("ar"):
        return []
    reason = "the source language of this run is not Arabic"
    skipped = [report.skip("5a detected language is Arabic", reason),
               report.skip("5b transcript is Arabic script", reason)]
    if getattr(args, "negative_control", None):
        skipped.append(report.skip("5c control: English clip is English", reason))
    return skipped


def emittable_checks():
    """أسماء الفحوص اللي الملف ده يقدر يطلعها، من مصدره نفسه."""
    import io as _io
    import re
    with _io.open(__file__, encoding="utf-8") as handle:
        text = handle.read()
    names = set(re.findall(r'report\.add\(\s*"([^"]+)"', text))
    return sorted(name for name in names
                  if name and not name.startswith("0 ") and name.strip(".") != "")


def _finish(report, payload, out_dir, args):
    expected = expected_checks_for(args, requested_settings(args))

    # الفحص اللي اختفى مش رقم أصغر: كل فحص ممكن يطلع لازم يكون اتعمل أو
    # اتخطى بسبب مكتوب. الرقم لوحده وكيل، والوكيل بيكسر أول ما تبقى الفحوص
    # مشروطة. ده بيتنفذ في التشغيل الحقيقي (اللي بيملا payload بالوسائط)،
    # مش على تقرير متشيَّد في اختبار.
    if payload.get("real_run"):
        missing = [name for name in emittable_checks()
                   if name not in set(item["check"] for item in report.checks)
                   and name not in set(item["check"] for item in report.checks
                                      if item.get("skipped"))]
        payload["checks_missing_without_reason"] = missing
        if missing:
            report.add("0 no check disappeared without a reason", False,
                       "%d check(s) neither ran nor said why: %s"
                       % (len(missing), "; ".join(missing[:6])))
    payload["expected_checks"] = expected
    if expected is not None and len(report.checks) != expected:
        report.add("0 the run performed every check it expects", False,
                   "%d checks, expected %d: a check was removed or skipped"
                   % (len(report.checks), expected))
    payload["ok"] = report.ok
    payload["log"] = _log_path()
    summary = ("result: %s (%d checks, %d failed)"
               % ("PASS" if report.ok else "FAIL", len(report.checks),
                  sum(1 for item in report.checks if not item["ok"])))
    print("")
    print(summary)
    path = os.path.join(out_dir, "e2e-report.json")
    try:
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        print("report: %s" % path)
    except OSError as error:
        print("could not write the report: %s" % error)
    # الـexe من غير كونسول (console=False)، فطباعة الشاشة مش بتوصل لأي حد.
    # نفس السبب اللي خلّى selftest بيكتب ملف: CI بيقرا الملف ده ويطبعه.
    text_path = os.path.join(out_dir, "e2e-report.txt")
    try:
        with open(text_path, "w", encoding="utf-8") as handle:
            handle.write("SubFlow end-to-end\n")
            handle.write("media: %s\n" % payload.get("media", ""))
            handle.write("media source: %s\n" % payload.get("media_source", "unknown"))
            # إعدادات الفحص: السطر ده هو اللي الـworkflow بيتأكد منه، لأن
            # فحص بيشغّل tiny/argos مبيثبتش حاجة عن النسخة اللي المستخدم بياخدها.
            # السطر بيسمي بالظبط اللي اشتغل: الموديل والمحرك من إعدادات
            # البرنامج. باقي الإعدادات مفروضة، وبتتسمّى تحت صريح.
            handle.write("settings: %s (quality=%s, engine=%s)\n" % (
                payload.get("settings_source", "unknown"),
                payload.get("model", ""), payload.get("engine", "")))
            if payload.get("settings_source") != "shipped model and engine only":
                handle.write("shipped settings: quality=%s, engine=%s\n" % (
                    payload.get("shipped_model"), payload.get("shipped_engine")))
            # الإعدادات اللي الفحص بيفرضها على إعدادات المستخدم: الترجمة
            # والحرق محتاجينها، وهي مش إعدادات البرنامج. من غير السطر ده
            # "shipped model and engine only" بيسيب القارئ يخمّن اللغة
            # والموضع والكلمات الموقوتة.
            forced = payload.get("forced_settings") or {}
            if forced:
                handle.write("settings forced by the run: %s\n"
                             % describe_values(forced))
            # الإعدادات اللي المستخدم بيغيّرها: أي قيمة اشتغل بيها الفحص، واللي
            # التشغيل ده مش دليل عليه. من غير السطرين دول اللي بيقرا التقرير
            # ما يعرفش إذا كان denoise اتفحص ولا اتفرض مقفول.
            handle.write("settings exercised: %s\n"
                         % describe_settings(payload.get("run_settings")))
            # الإعدادات اللي جاية من ملف الجهاز: تشغيل على جهاز فيه إعداد
            # محفوظ مش تشغيل افتراضي، والسطر ده بيفرّق بينهم
            machine = payload.get("machine_settings") or {}
            handle.write("settings from the machine profile: %s\n"
                         % (describe_values(machine) if machine else "none"))
            not_run = payload.get("not_covered") or {}
            if not_run:
                handle.write("not covered here: %s\n" % "; ".join(
                    "%s (%s)" % (key, not_run[key]) for key in sorted(not_run)))
            handle.write("translation engine used: %s\n"
                         % (payload.get("engine_used") or "nothing"))
            handle.write("language by the model (auto): %s\n"
                         % (payload.get("detected_language") or "nothing"))
            if payload.get("control_language") is not None and args.negative_control:
                handle.write("language by the model on the control clip (auto): %s\n"
                             % (payload.get("control_language") or "nothing"))
            for item in report.checks:
                handle.write("%s  %-38s %s\n" % (
                    "PASS" if item["ok"] else "FAIL", item["check"], item["detail"]))
            handle.write("\n%s\n" % summary)
    except OSError as error:
        print("could not write the text report: %s" % error)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False))
    return 0 if report.ok else 1


def _log_path():
    """مسار اللوج، أو "" لو المحرك ما اتحمّلش. BaseException مش Exception:
    video_clean بيقفل بـSystemExit لما ملفاته تنقص، والفحص لازم يكتب تقريره
    حتى في الحالة دي بدل ما يموت من غير أثر."""
    engine = sys.modules.get("engine")
    if engine is None:
        return ""
    try:
        return engine.run_log_path()
    except BaseException:
        return ""


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
