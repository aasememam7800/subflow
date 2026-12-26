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

كل فحص مسجّل في `CHECKS` بمعرّف ثابت وشرط بيقول إمتى ينفع يشتغل. التشغيل
بيمشي على السجل: كل فحص بيتنفذ أو بيتخطى بسبب مكتوب في التقرير، والفحص
المسجّل اللي محدش بلّغ عنه بيفشّل التشغيل. مفيش عدّاد: العدّاد كان بيقيس
رقم في تشغيل واحد بعينه، وما بيفرقش بين فحص ما اشتغلش وفحص اتشال.
والنتيجة كلها بتتكتب JSON لو اتطلب `--json`، وكود الخروج 1 لو أي فحص فشل.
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


def probe_streams(ffprobe, path):
    """(فيه فيديو؟، فيه صوت؟) من الملف نفسه، أو None لو مقدرناش نقراه.

    الحجم مش دليل على إن الملف فيديو: ملف نصي 200 كيلوبايت كان بيعدّي
    فحص الحرق لأن الفحص كان بيقيس البايتات. اللي بيثبت الحرق هو إن الملف
    اللي اتسلّم فيه ستريم فيديو وطوله بيتقري منه.
    """
    if not ffprobe or not path or not os.path.exists(path):
        return None
    code, out, _err = _run([ffprobe, "-v", "error", "-show_entries",
                            "stream=codec_type", "-of",
                            "default=nw=1:nk=1", path])
    if code != 0:
        return None
    kinds = [line.strip() for line in out.splitlines() if line.strip()]
    if not kinds:
        return None
    return ("video" in kinds, "audio" in kinds)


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
        self.skipped = []
        self.unreported = []

    def add(self, name, passed, detail=""):
        self.checks.append({"check": name, "ok": bool(passed),
                            "detail": str(detail)[:400]})
        print("  %s  %-34s %s" % ("PASS" if passed else "FAIL", name, detail))
        return bool(passed)

    def skip(self, name, reason):
        """فحص مش داخل التشغيل ده، بسبب مكتوب: مش فحص اختفى."""
        self.skipped.append({"check": name, "reason": str(reason)[:400]})
        print("  SKIP  %-34s %s" % (name, str(reason)[:400]))

    @property
    def failed(self):
        return [item for item in self.checks if not item["ok"]]

    @property
    def ok(self):
        # all() على تقرير فاضي بترجع True: تشغيل ما عملش ولا فحص كان بيقول
        # «نجح». مفيش فحص معناه مفيش دليل، مش دليل على النجاح. والفحص
        # المسجّل اللي محدش بلّغ عنه دليل ناقص، مش فحص ناجح.
        return bool(self.checks) and not self.failed and not self.unreported


# ---------- سجل الفحوص ----------

# السجل هو المصدر الوحيد للفحوص: لكل فحص معرّف ثابت، واسم، وشرط بيقول
# إمتى ينفع يشتغل. التشغيل بيمشي عليه بالترتيب، فمفيش فحص بيختفي لما
# الشرط اللي حواليه في الكود يتغيّر: اللي شرطه مش متحقق بيتكتب SKIP مع
# السبب، واللي في السجل ومحدش بلّغ عنه بيتكتب FAIL في آخر التشغيل.
#
# ليه ده بدل عدّاد: العدّاد كان بيقارن رقم في تشغيل واحد بعينه (تشغيل
# الـCI)، فأي تشغيل تاني كان بيعدّي بأي عدد، والفحص اللي بيختفي ما كانش
# بيفرق عن فحص ما اشتغلش - الاتنين كانوا «رقم أقل»، والرقم ده ما كانش
# بيتقاس في مكان تاني. المعرّف الثابت هو اللي بيفرّق.
CHECKS = []


def check(check_id, name, run, when=None, why_not=None):
    """يسجّل فحص: معرّف ثابت، اسم، والشرط اللي بيخلّيه ينفع يشتغل."""
    CHECKS.append({"id": check_id, "name": name, "run": run,
                   "when": when, "why_not": why_not})


def _skip_reason(entry, context):
    why_not = entry.get("why_not")
    if callable(why_not):
        try:
            return why_not(context)
        except BaseException:
            pass
    elif why_not:
        return why_not
    return "the run did not reach this check"


class Harness(object):
    """بيمشي على السجل: كل فحص بيتنفذ أو بيتخطى بسبب مكتوب، ومفيش تالت.

    الفحص نفسه دالة على الحقائق اللي التشغيل جمعها، مش سطر بينده `add` في
    نص المسار: السطر اللي في نص المسار هو اللي كان بيختفي لما الشرط حواليه
    يتغيّر، ومحدش كان بياخد باله.
    """

    def __init__(self, context, registry=None, report=None):
        self.context = context
        self.registry = list(CHECKS if registry is None else registry)
        self.report = report if report is not None else Report()
        self.reported = []

    def run_all(self):
        for entry in self.registry:
            self.run_one(entry)
        self._every_check_reported()
        return self.report

    def run_one(self, entry):
        try:
            name = (entry["name"](self.context)
                    if callable(entry["name"]) else entry["name"])
        except BaseException:
            name = entry["id"]
        when = entry.get("when")
        try:
            ready = True if when is None else bool(when(self.context))
        except BaseException:
            ready = False
        if not ready:
            self.report.skip(name, _skip_reason(entry, self.context))
        else:
            try:
                passed, detail = entry["run"](self.context)
            except BaseException:
                # المحرك بيقفل بـSystemExit مش Exception، والفحص لازم يسجّل
                # الفشل بدل ما يموت من غير سطر.
                passed, detail = False, traceback.format_exc().splitlines()[-1]
            self.report.add(name, passed, detail)
        self.reported.append(entry["id"])

    def _every_check_reported(self):
        """الفحص المسجّل اللي محدش بلّغ عنه: فحص اختفى، مش فحص ناجح."""
        missing = [entry["id"] for entry in self.registry
                   if entry["id"] not in self.reported]
        if missing:
            self.report.unreported = missing
            self.report.add("registry: every registered check reported", False,
                            "never reported: %s" % ", ".join(missing))


def is_arabic_source(src):
    """المصدر عربي؟ البوابة اللي بتشغّل الفحوص العربية.

    `--src AR` و`--src ar-EG` كانوا بيعدّوا من غير ما يشغّلوا ولا فحص من
    الفحوص العربية، والتشغيل يفضل أخضر. القيمة بتتطبّع هنا مرة واحدة،
    والاختبارات بتقيسها على الحالات اللي المستخدم بيكتبها.
    """
    text = str(src or "").strip().lower().replace("_", "-")
    return text.split("-")[0] == "ar"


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


def engine_check_result(module, payload, engine_name, models_dir, src, dst):
    """7d: (الاسم، نجح؟، تفصيل) للمحرك اللي اشتغل فعلًا، مقابل أول جاهز.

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
    return ("7d translation engine is %s" % wanted,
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


# ---------- الفحوص ----------
#
# كل دالة هنا بتقرا الحقائق اللي `collect` جمعها وترجّع (نجح؟، تفصيل). مفيش
# واحدة فيهم بتعمل شغل أو بتضيف سطر بنفسها: الـHarness هو اللي بيسجّل، فسطر
# الفحص مش ممكن يختفي من نص المسار.

def _arg(context, name, default=None):
    return getattr(context.get("args"), name, default)


def _stopped(context):
    """سبب إن التشغيل ما وصلش للخطوة دي، بيتكتب في سطر التخطّي."""
    return context.get("stop") or "the run did not reach this step"


def _because_source_is_not_arabic(context):
    return ("the source is %r, not Arabic, so there is no Arabic transcript "
            "to check" % str(_arg(context, "src") or ""))


def _because_no_transcript(context):
    return "the run produced no transcript: %s" % _stopped(context)


def _because_no_auto(context):
    return ("the automatic steps did not finish: %s"
            % (context.get("stop") or "auto_after produced nothing"))


def _because_no_burn(context):
    return ("the run produced no burned video to measure: %s"
            % (context.get("stop") or "the burn produced nothing"))


def _because_no_arabic_burn(context):
    return ("the Arabic burn produced no file to measure: %s"
            % (context.get("stop") or "the burn produced nothing"))


def _because_no_defaults_run(context):
    return "this run did not ask for the shipped-defaults pass (--defaults-run)"


def _because_defaults_pass_failed(context):
    return ("the shipped-defaults pass produced no transcript: %s"
            % (context.get("defaults_error") or "the pass did not finish"))


def _because_dst_is_not_a_language_we_check(context):
    return ("the target is %r: the language line only reads Arabic and English"
            % str(_arg(context, "dst") or ""))


def _because_no_control_clip(context):
    return "this run passed no --negative-control clip"


def _check_media_exists(context):
    media = context.get("media") or ""
    return os.path.exists(media), media


def _check_engine_loads(context):
    error = context.get("load_error")
    return not error, error or "engine, video_clean, translate imported"


def _check_ffmpeg(context):
    ffmpeg = context.get("ffmpeg") or ""
    return bool(ffmpeg), ffmpeg or "not found"


def _check_ffprobe(context):
    ffprobe = context.get("ffprobe") or ""
    return bool(ffprobe), ffprobe or "not found"


def _check_media_readable(context):
    seconds = context.get("source_seconds")
    return seconds is not None, ("%.2fs" % seconds if seconds else "unreadable")


def _check_model_present(context):
    missing = context.get("model_missing")
    if missing is None:
        return True, "ready (this engine needs no offline model)"
    return not missing, ", ".join(missing) or "ready"


def _check_device(context):
    return device_check((context.get("values") or {}).get("device"),
                        context.get("device_used"))


def _check_transcribe(context):
    srt = context.get("srt") or ""
    cues, chars = context.get("cues") or 0, context.get("chars") or 0
    return (bool(srt) and os.path.exists(srt) and cues >= 2 and chars >= 20,
            "%d cues, %d chars" % (cues, chars))


def _check_detected_arabic(context):
    detected = context.get("detected_language") or ""
    return detected == "ar", "auto-detected: %s" % (detected or "nothing")


def _check_transcript_arabic(context):
    count = arabic_chars(context.get("srt_text") or "")
    return count >= 20, "%d Arabic characters" % count


def _check_control_language(context):
    control = context.get("control_language") or ""
    return control == "en", "control auto-detected: %s" % (control or "nothing")


def _check_next_steps(context):
    errors = context.get("auto_errors") or []
    return not errors, errors or "none"


def _check_translate(context):
    translated = context.get("translated") or ""
    cues = context.get("translated_cues") or 0
    return (bool(translated) and os.path.exists(translated) and cues >= 2,
            "%d cues, %d chars" % (cues, context.get("translated_chars") or 0))


def _name_translation_language(context):
    return ("7b translation is Arabic" if str(_arg(context, "dst") or "").lower() == "ar"
            else "7b translation is English")


def _check_translation_language(context):
    text = context.get("translated_text") or ""
    if str(_arg(context, "dst") or "").lower() == "ar":
        return (has_arabic(text),
                "%.0f%% Arabic characters" % (100.0 * arabic_chars(text) / max(1, len(text))))
    return latin_letters(text) >= 20, "%d Latin letters" % latin_letters(text)


def _check_translation_differs(context):
    text = context.get("translated_text") or ""
    source = context.get("srt_text") or ""
    return bool(text) and text.strip() != source.strip(), "compared with the source srt"


def _engine_result(context):
    return engine_check_result(context["tr"], context["payload"],
                               context.get("engine_name") or "",
                               context["vc"].MODELS_DIR,
                               _arg(context, "src"), _arg(context, "dst"))


def _name_engine(context):
    name, _passed, _detail = _engine_result(context)
    return name


def _check_engine(context):
    _name, passed, detail = _engine_result(context)
    return passed, detail


def _check_burn(context):
    """الحرق بيتقاس بالملف نفسه: ستريم فيديو، وطوله بيتقري منه.

    الحجم كان الفحص: ملف 200 كيلوبايت بيعدّي، وفيديو ناقص كبير بيعدّي،
    وملف نصي بيعدّي. اللي بيثبت إن الملف ده فيديو متحرق هو اللي جوّاه.
    """
    burned = context.get("burned") or ""
    if not burned or not os.path.exists(burned):
        return False, burned or "missing"
    streams = context.get("burned_streams")
    seconds = context.get("burned_seconds")
    if not streams:
        return False, "the burned file could not be read: %s" % burned
    if not streams[0]:
        return False, "the burned file carries no video stream: %s" % burned
    if not seconds:
        return False, "the burned file's own duration does not read back: %s" % burned
    return True, "video stream, %.2fs, %d bytes" % (seconds, os.path.getsize(burned))


def _check_burn_length(context):
    source = context.get("source_seconds")
    burned = context.get("burned_seconds")
    if not burned:
        # ما تتقريش معناه إن الملف اللي اتسلّم مش مفهوم، مش إن الفحص مالوش
        # لازمة: الفحص اللي بيختفي لما القياس يفشل بيسيب أخضر على ملف مجهول.
        return False, "could not read the length: source %r, burned %r" % (source, burned)
    drift = abs(burned - source)
    return drift <= 0.5, "source %.2fs, burned %.2fs, drift %.2fs" % (source, burned, drift)


def _check_subtitles_visible(context):
    gains = context.get("bright_gains") or []
    best = max(gains) if gains else None
    if best is None:
        return False, "could not read frames"
    return best >= 0.005, "best bottom-band gain %.4f over %d sample(s)" % (best, len(gains))


def _check_arabic_transcript(context):
    count = arabic_chars(context.get("srt_text") or "")
    return count >= 20, "%d Arabic characters in the transcript" % count


def _check_arabic_burn_produced(context):
    path = context.get("arabic_burned") or ""
    if not path or not os.path.exists(path):
        return False, path or "missing"
    streams = context.get("arabic_streams")
    seconds = context.get("arabic_seconds")
    if not streams:
        return False, "the Arabic burn could not be read: %s" % path
    if not streams[0]:
        return False, "the Arabic burn carries no video stream: %s" % path
    if not seconds:
        return False, "the Arabic burn's own duration does not read back: %s" % path
    return True, "video stream, %.2fs, %d bytes" % (seconds, os.path.getsize(path))


def _check_arabic_burn_length(context):
    source = context.get("source_seconds")
    burned = context.get("arabic_seconds")
    if not burned:
        return False, "could not read the length: source %r, burned %r" % (source, burned)
    drift = abs(burned - source)
    return drift <= 0.5, "source %.2fs, burned %.2fs, drift %.2fs" % (source, burned, drift)


def _check_arabic_subtitle_visible(context):
    gains = context.get("arabic_bright_gains") or []
    best = max(gains) if gains else None
    if best is None:
        return False, "could not read frames"
    return best >= 0.005, "best bottom-band gain %.4f over %d sample(s)" % (best, len(gains))


def _check_defaults_run(context):
    error = context.get("defaults_error")
    if error:
        return False, error
    srt2 = context.get("defaults_srt") or ""
    produced = bool(srt2) and os.path.exists(srt2) and os.path.getsize(srt2) > 0
    errors = context.get("defaults_errors") or []
    return (produced and not errors,
            "%s (%d bytes), settings from default_settings()%s"
            % (os.path.basename(srt2 or ""),
               os.path.getsize(srt2) if produced else 0,
               "" if not errors else ", errors: %s" % errors))


def _check_defaults_translate_nothing(context):
    translated = context.get("defaults_translated") or ""
    return not translated, "translated file: %s" % (translated or "none")


def _check_defaults_burn_nothing(context):
    burned = context.get("defaults_burned") or ""
    return not burned, "burned file: %s" % (burned or "none")


# ---------- شروط الفحوص ----------
#
# الشرط بيقول إمتى الفحص ينفع يشتغل، والسبب بيقول ليه لأ. الاتنين مكتوبين
# في السجل، فالتخطّي بيبان في التقرير بسطر وسبب بدل ما يختفي.

def _reached_the_import(context):
    return bool(context.get("reached_import"))


def _arabic_source(context):
    return is_arabic_source(_arg(context, "src"))


def _arabic_source_with_transcript(context):
    return is_arabic_source(_arg(context, "src")) and bool(context.get("srt"))


def _arabic_source_with_control(context):
    return (is_arabic_source(_arg(context, "src"))
            and bool(_arg(context, "negative_control")))


def _has_transcript(context):
    return bool(context.get("srt"))


def _has_auto_result(context):
    return context.get("auto") is not None


def _has_burned_video(context):
    return bool(context.get("burned"))


def _has_burned_video_and_source_length(context):
    return bool(context.get("burned")) and bool(context.get("source_seconds"))


def _has_arabic_burn(context):
    return bool(context.get("arabic_burned"))


def _has_arabic_burn_and_source_length(context):
    return bool(context.get("arabic_burned")) and bool(context.get("source_seconds"))


def _asked_for_the_defaults_run(context):
    return bool(_arg(context, "defaults_run"))


def _defaults_pass_produced_a_transcript(context):
    return bool(_arg(context, "defaults_run")) and bool(context.get("defaults_srt"))


def _dst_is_a_language_we_check(context):
    return str(_arg(context, "dst") or "").lower() in ("ar", "en")


check("1", "1 media exists", _check_media_exists)
check("2-load", "2 engine loads", _check_engine_loads,
      when=_reached_the_import, why_not=_stopped)
check("2-ffmpeg", "2 ffmpeg found", _check_ffmpeg,
      when=_reached_the_import, why_not=_stopped)
check("2b", "2b ffprobe found", _check_ffprobe,
      when=_reached_the_import, why_not=_stopped)
check("3", "3 media readable", _check_media_readable,
      when=_reached_the_import, why_not=_stopped)
check("4", "4 translation model present", _check_model_present,
      when=_reached_the_import, why_not=_stopped)
check("4b", "4b the device that ran is the one asked for", _check_device,
      when=_reached_the_import, why_not=_stopped)
check("5", "5 transcribe", _check_transcribe,
      when=_reached_the_import, why_not=_stopped)
check("5a", "5a detected language is Arabic", _check_detected_arabic,
      when=_arabic_source_with_transcript, why_not=_because_source_is_not_arabic)
check("5b", "5b transcript is Arabic script", _check_transcript_arabic,
      when=_arabic_source_with_transcript, why_not=_because_source_is_not_arabic)
check("5c", "5c control: English clip is English", _check_control_language,
      when=_arabic_source_with_control, why_not=_because_no_control_clip)
check("6", "6 next steps without errors", _check_next_steps,
      when=_has_transcript, why_not=_because_no_transcript)
check("7", "7 translate produced a file", _check_translate,
      when=_has_auto_result, why_not=_because_no_auto)
check("7b", _name_translation_language, _check_translation_language,
      when=_dst_is_a_language_we_check, why_not=_because_dst_is_not_a_language_we_check)
check("7c", "7c translation is not the source text", _check_translation_differs,
      when=_has_auto_result, why_not=_because_no_auto)
check("7d", _name_engine, _check_engine,
      when=_has_auto_result, why_not=_because_no_auto)
check("8", "8 burn produced a video", _check_burn,
      when=_has_auto_result, why_not=_because_no_auto)
check("8b", "8b burned length matches", _check_burn_length,
      when=_has_burned_video_and_source_length, why_not=_because_no_burn)
check("9", "9 subtitles are visible in the burned video", _check_subtitles_visible,
      when=_has_burned_video_and_source_length, why_not=_because_no_burn)
check("9f", "9f the transcript being burned is Arabic", _check_arabic_transcript,
      when=_arabic_source_with_transcript, why_not=_because_source_is_not_arabic)
check("9g", "9g burning the Arabic transcript produced a video",
      _check_arabic_burn_produced,
      when=_arabic_source_with_transcript, why_not=_because_source_is_not_arabic)
check("9h", "9h the Arabic burn matches the source length", _check_arabic_burn_length,
      when=_has_arabic_burn, why_not=_because_no_arabic_burn)
check("9i", "9i the Arabic subtitle is visible in the burned video",
      _check_arabic_subtitle_visible,
      when=_has_arabic_burn_and_source_length, why_not=_because_no_arabic_burn)
check("10", "10 shipped defaults run", _check_defaults_run,
      when=_asked_for_the_defaults_run, why_not=_because_no_defaults_run)
check("10b", "10b shipped defaults translate nothing", _check_defaults_translate_nothing,
      when=_defaults_pass_produced_a_transcript, why_not=_because_defaults_pass_failed)
check("10c", "10c shipped defaults burn nothing", _check_defaults_burn_nothing,
      when=_defaults_pass_produced_a_transcript, why_not=_because_defaults_pass_failed)


# ---------- الشغل ----------

def collect(context):
    """اللي الفحص بيعمله فعلًا: تفريغ، ترجمة، حرق، والمرور التاني.

    الدالة دي بتجمع الحقائق في `context` ومش بتسجّل فحص: الـHarness بعدها
    بيمشي على السجل ويقرر كل فحص من الحقائق دي. لما التشغيل يوقف (فيديو
    مش موجود، المحرك ما اتحمّلش، التفريغ وقع) بيسجّل السبب في `stop`
    وبيرجع، والفحوص اللي بعده بتتخطى بالسبب ده مكتوب.
    """
    args = context["args"]
    media = context["media"]
    payload = context["payload"]

    if not os.path.exists(media):
        context["stop"] = "the media file does not exist"
        return

    context["reached_import"] = True
    # المحرك بيقفل بـSystemExit لو ملفاته ناقصة (مش Exception)، والفحص لازم
    # يطلّع تقرير في الحالة دي كمان بدل ما يموت من غير أثر.
    try:
        import engine
        import video_clean as vc
        import translate as tr
    except BaseException:
        context["load_error"] = traceback.format_exc().splitlines()[-1]
        context["stop"] = "the engine did not load"
        return
    context.update({"engine": engine, "vc": vc, "tr": tr})

    # الـexe بيتشغّل من غير كونسول (console=False)، فالسجل هو المكان الوحيد اللي
    # التتبع الكامل بيتحفظ فيه. من غير start_log الدالة log() بترجع فورًا وما
    # بتكتبش أي حاجة، وساعتها تقرير فاشل بيبقى فيه آخر سطر بس.
    try:
        vc.start_log()
    except BaseException:
        pass

    ffmpeg = vc.tool_path("ffmpeg")
    ffprobe = vc.tool_path("ffprobe")
    context.update({"ffmpeg": ffmpeg, "ffprobe": ffprobe})

    source_seconds = probe_duration(ffprobe, media)
    payload["source_seconds"] = source_seconds
    context["source_seconds"] = source_seconds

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
    context.update({"model": model, "engine_name": engine_name, "shipped": shipped})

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
    context["values"] = values
    settings = build_settings(loaded, model, engine_name, values,
                              src=args.src, dst=args.dst)
    context["settings"] = settings

    # Argos هو احتياطي auto المضمون (AUTO_ORDER)، فوجوده لازم في الحالتين:
    # محرك صريح argos، أو auto اللي ممكن ينزل عليه لو Hy-MT3 مش جاهز.
    needs_argos = engine_name in ("argos", "auto")
    context["model_missing"] = None
    if needs_argos:
        missing = tr.missing(vc.MODELS_DIR, args.src, args.dst)
        if missing:
            print("installing translation model(s): %s" % ", ".join(missing))
            for pair in missing:
                tr.install(vc.MODELS_DIR, pair,
                           progress=lambda *a, **k: None, cancel=None)
        context["model_missing"] = tr.missing(vc.MODELS_DIR, args.src, args.dst)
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
    context["device_used"] = device_used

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
    context["detected_language"] = detected_language
    control_language = ""
    if args.negative_control:
        control_language = detect_language(os.path.abspath(args.negative_control),
                                           "control")
        payload["control_language"] = control_language
    context["control_language"] = control_language

    job = engine.new_job()
    try:
        srt, txt, extras, rows = engine.process_one(media, settings, job,
                                                    status, progress)
    except Exception:
        vc.log("e2e: transcribe failed\n" + traceback.format_exc())
        context["stop"] = "the transcribe step failed"
        return

    payload["srt"] = srt
    cues, chars = read_cues(srt)
    payload["cues"] = cues
    context.update({"srt": srt, "cues": cues, "chars": chars,
                    "srt_text": file_text(srt)})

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
        context["stop"] = "the automatic next steps failed"
        return

    payload["engine_used"] = used_engine[0] or str(auto.get("engine") or "")
    payload["auto"] = {key: auto.get(key) for key in
                       ("srt", "translated", "burned", "notes", "errors", "state")}
    context.update({"engine_used": payload["engine_used"], "auto": auto,
                    "auto_errors": auto.get("errors") or []})

    translated = auto.get("translated") or ""
    t_cues, t_chars = read_cues(translated) if translated else (0, 0)
    t_text = file_text(translated)
    payload["translated_cues"] = t_cues
    payload["translated_chars"] = t_chars
    context.update({"translated": translated, "translated_cues": t_cues,
                    "translated_chars": t_chars, "translated_text": t_text})

    burned = auto.get("burned") or ""
    payload["burned"] = burned
    context["burned"] = burned
    burned_seconds = probe_duration(ffprobe, burned) if burned else None
    payload["burned_seconds"] = burned_seconds
    context.update({"burned_seconds": burned_seconds,
                    "burned_streams": probe_streams(ffprobe, burned) if burned else None})

    # الدليل الحقيقي على الحرق: شريط الترجمة في الكادر. بنقيس ثلاث لحظات
    # ونطلب واحدة على الأقل يبان فيها فرق واضح، عشان لحظة ساقطة في فراغ
    # بين سطرين ما تفشّلش الفحص من غير سبب.
    if burned and source_seconds:
        marks = [max(0.2, source_seconds * f) for f in (0.25, 0.5, 0.75)]
        size = probe_size(ffprobe, media)
        payload["frame_size"] = size
        before, after = [], []
        for at in marks:
            before.append(bright_fraction(gray_frame(ffmpeg, media, at), size))
            after.append(bright_fraction(gray_frame(ffmpeg, burned, at), size))
        payload["bright_fraction"] = {"at": marks, "source": before, "burned": after}
        context["bright_gains"] = [a - b for b, a in zip(before, after)
                                   if a is not None and b is not None]

    # 9f-9i: حرق الترجمة العربية نفسها، والقياس على الملف اللي اتسلّم.
    #
    # العيب: كل اللي فوق بيحرق ترجمة إنجليزي (ar -> en)، فالمنتج العربي ما
    # اتجربش فيه ولا مرة على البناء المسطّب: تشكيل الحروف، والخط، واتجاه
    # السطر، والنتيجة اللي المستخدم بيشوفها. الحرق هنا بالنص العربي اللي
    # التفريغ نفسه طلعه، والقياس على الكادر اللي في الملف الناتج - مش على
    # كود الخروج، لأن أمر بينجح وملف من غير حرف مش تسليم.
    if is_arabic_source(args.src) and srt and os.path.exists(srt):
        arabic_burned = ""
        try:
            arabic_burned = engine.burn(media, srt, engine.new_job(), status,
                                        engine.auto_style(dict(settings), srt))
        except Exception:
            vc.log("e2e: the Arabic burn failed\n" + traceback.format_exc())
            arabic_burned = ""
        payload["arabic_burned"] = arabic_burned
        context["arabic_burned"] = arabic_burned
        if arabic_burned and os.path.exists(arabic_burned):
            arabic_seconds = probe_duration(ffprobe, arabic_burned)
            context["arabic_seconds"] = arabic_seconds
            context["arabic_streams"] = probe_streams(ffprobe, arabic_burned)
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
                context["arabic_bright_gains"] = [
                    a - b for b, a in zip(before, after)
                    if a is not None and b is not None]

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
            context["defaults_error"] = traceback.format_exc().splitlines()[-1]
        else:
            payload["defaults_run_srt"] = srt2
            # الافتراضي للمستخدم الجديد: تفريغ وبس - مفيش ترجمة ومفيش حرق،
            # وده مقصود: حد بيفتح البرنامج أول مرة ما ينفعش ياخد ترجمة وحرق
            # ما طلبهمش. الفحوص 10b و10c بتقيس اللي الافتراضي بيعمله فعلًا،
            # فاليوم اللي حد يغيّره فيه - بقرار أو بالغلط - الفحص بيقول
            # قبل ما المستخدم يشوف النتيجة.
            context.update({"defaults_srt": srt2,
                            "defaults_errors": list((auto2 or {}).get("errors") or []),
                            "defaults_translated": (auto2 or {}).get("translated") or "",
                            "defaults_burned": (auto2 or {}).get("burned") or ""})
            payload["defaults_run_translated"] = context["defaults_translated"]
            payload["defaults_run_burned"] = context["defaults_burned"]


def main(argv=None):
    args = build_parser().parse_args(argv)

    media = os.path.abspath(args.media)
    out_dir = os.path.abspath(args.out or os.path.join(os.getcwd(), "e2e-report"))
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError:
        pass

    report = Report()
    payload = {"media": media, "src": args.src, "dst": args.dst,
               "model": args.model, "engine": args.engine,
               "media_source": args.media_source, "checks": report.checks}
    context = {"args": args, "media": media, "out_dir": out_dir,
               "payload": payload, "report": report}

    try:
        collect(context)
    except BaseException:
        # تقرير مكتوب دائمًا: اللي بيقرا لازم يعرف إن التشغيل ما خلصش، مش
        # يلاقي ملف ناقص أو حاجة صامتة.
        context["stop"] = traceback.format_exc().splitlines()[-1]

    Harness(context, report=report).run_all()
    return _finish(report, payload, out_dir, args)


def _finish(report, payload, out_dir, args):
    # الفحص اللي اختفى مش رقم أصغر: هو فحص ناقص. السجل بيمنع الاختفاء من
    # أوله (كل فحص مسجّل بيتنفذ أو بيتخطى بمكتوب)، والعداد اللي كان هنا
    # اتشال لأنه كان بيقيس رقم في تشغيل واحد بس، وما كانش بيفرّق بين فحص
    # ما اشتغلش وفحص اتشال.
    payload["ok"] = report.ok
    payload["skipped"] = report.skipped
    payload["unreported"] = report.unreported
    payload["registered"] = len(CHECKS)
    payload["log"] = _log_path()
    summary = ("result: %s (%d checks, %d failed, %d skipped)"
               % ("PASS" if report.ok else "FAIL", len(report.checks),
                  len(report.failed), len(report.skipped)))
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
            handle.write("registered checks: %d\n" % len(CHECKS))
            for item in report.checks:
                handle.write("%s  %-38s %s\n" % (
                    "PASS" if item["ok"] else "FAIL", item["check"], item["detail"]))
            # التخطّي سطر في التقرير زي النجاح والفشل: فحص مش داخل التشغيل ده
            # بسبب مكتوب، مش فحص اتشال من غير أثر.
            for item in report.skipped:
                handle.write("SKIP  %-38s %s\n" % (item["check"], item["reason"]))
            handle.write("skipped: %s\n" % (
                "none" if not report.skipped else
                "%d (%s)" % (len(report.skipped),
                             ", ".join(item["check"] for item in report.skipped))))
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
