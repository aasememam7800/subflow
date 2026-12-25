# -*- coding: utf-8 -*-
"""معاينة الكادر من نفس مسار الحرق، مش رسم تاني بـQt.

الحرق في SubFlow أمر ffmpeg واحد:

    ffmpeg -i video -vf subtitles=subs.srt:force_style='<style>' ...

و`subs.srt` مش ملف المستخدم: video_clean.write_burnable_srt بيكتب نسخة UTF-8،
وبيحط {\an8} في أول السطر لو الحرق فوق، وRLM في آخر السطر العربي اللي بينتهي
برقم أو قوس. كل ده بيأثر على شكل النص، فمعاينة بتعديه كانت هتورّي حاجة تانية.

المعاينة هنا بتعمل نفس الحاجة لكارت واحد: نفس دالة كتابة نسخة الحرق، ونفس
سلسلة الفلاتر بالحرف، ونفس الـffmpeg (tool_path اللي الحرق بيستخدمه). الفرق
الوحيد إننا بنسأل ffmpeg عن كادر واحد (-frames:v 1) عند بداية الكارت وعند
نهايته، بدل ما نعيد ترميز الفيديو كله. يعني نفس الخط (libass + نفس الخط
المحلول من نفس الستايل)، ونفس تقسيم السطور، ونفس الهامش، ونفس اتجاه النص.

الرسم بـQt مش بديل: بيدّي شكل قريب، وممكن يطلع غلط في الحرق من غير ما حد ياخد
باله. عشان كده المحرر بيعرض كادر حقيقي أو بيقول إنه مش قادر، ومش بيرسم
تقريب.

حدود معروفة (مقصودة، ومكتوبة في الـPR):
- الكارت المعروض بيمتد على الشريط كله جوه نسخة المعاينة، عشان النص يبان في
  الكادرين مهما كانت ffmpeg بتحسب الوقت بعد -ss. الشكل مش معتمد على الوقت.
- الكارت اللي جنبه في نفس اللحظة (تداخل) بيتحسب بوقته الحقيقي، فالكادر بيطلع
  فيه الاتنين زي الحرق بالظبط.
- الصورة من الفيديو الأصلي من غير إعادة ترميز، والحرق بيعيد الترميز بـx264،
  فالفروق بينهم هي فروق ضغط الصورة بس.
"""
import os
import childproc
import subprocess
import tempfile
import time

SUB_NAME = "subs.srt"
FILTER_TEMPLATE = "subtitles=%s:force_style='%s'"
# نافذة السطر في نسخة المعاينة: بتغطي الشريط كله.
SPAN_START = 0.0
SPAN_END = 36000.0
# أقصى مدة لكادر واحد. ffmpeg بياخد أجزاء من الثانية على كادر واحد، والرقم
# ده حد أمان لملف على شبكة أو قرص بطيء، مش زمن متوقع.
FRAME_TIMEOUT = 60.0


class PreviewError(Exception):
    """فشل معروف في المعاينة: key نص في الكتالوج، وdetail للّوج."""

    def __init__(self, key, detail=""):
        self.key = str(key)
        self.detail = str(detail or "")
        Exception.__init__(self, "%s %s" % (self.key, self.detail))


# ---------- نسخة الحرق ----------

def filter_chain(style):
    """سلسلة الفلاتر زي ما الحرق بيبنيها بالحرف (نفس اسم الملف ونفس الستايل)."""
    return FILTER_TEMPLATE % (SUB_NAME, style)


def preview_rows(rows, index):
    """سطور نسخة المعاينة: الكارت المطلوب بيمتد على الشريط كله، والباقي بوقته.

    الباقي سايبه بوقته عشان كارت متداخل مع الكارت ده يبان في الكادر زي ما
    هيبان في الحرق، ومش بيبان في كادر تاني لأن وقته بره اللحظة اللي بنسأل عنها.
    """
    if not rows or index < 0 or index >= len(rows):
        raise PreviewError("cue_preview_no_cue")
    # فيديو أطول من عشر ساعات: النافذة بتكبر مع الكارت عشان اللحظتين يبقوا جواها
    span_end = max(SPAN_END, float(rows[index][1]) + 60.0)
    out = []
    for position, row in enumerate(rows):
        text = str(row[2] or "")
        if position == index:
            out.append([SPAN_START, span_end, text])
        else:
            out.append([float(row[0]), float(row[1]), text])
    out.sort(key=lambda item: (item[0], item[1]))
    return out


def frame_times(rows, index):
    """اللحظتان اللي بنصوّرهم: بداية الكارت ونهايته."""
    if not rows or index < 0 or index >= len(rows):
        raise PreviewError("cue_preview_no_cue")
    row = rows[index]
    return [round(max(0.0, float(row[0])), 3), round(max(0.0, float(row[1])), 3)]


def frame_command(ffmpeg, video, seconds, target, style):
    """أمر ffmpeg لكادر واحد: نفس الفلتر، ومن غير إعادة ترميز."""
    return [ffmpeg, "-y",
            "-ss", "%.3f" % max(0.0, float(seconds)),
            "-i", video,
            "-vf", filter_chain(style),
            "-frames:v", "1", "-an", target]


def _burn_helpers():
    """video_clean هو اللي بيكتب نسخة الحرق وبيعرّف الـffmpeg.

    بنستورده وقت الحاجة: استيراده بيسحب tkinter، والتطبيق بيسحبه أصلًا على
    الخيط الرئيسي قبل ما أي نافذة تفتح.
    """
    import video_clean
    return video_clean


def _write_preview_srt(rows, index, source, target, top):
    """بيكتب نسخة الحرق للمعاينة بنفس دالة الحرق."""
    import subtitles
    subtitles.write_srt(source, preview_rows(rows, index), newline="\n")
    _burn_helpers().write_burnable_srt(source, target, top=bool(top))


# ---------- التشغيل ----------

def _tail(text, limit=300):
    lines = [line.strip() for line in str(text or "").replace("\r", "\n").split("\n")
             if line.strip()]
    return " | ".join(lines[-3:])[:limit]


def still_current(previewed, current):
    """الكادرين اللي رجعوا بتوع الكارت اللي على الشاشة دلوقتي، ولا لكارت قبله؟

    المقارنة على الكارت كله - رقمه ووقتيه ونصه - مش على رقمه لوحده. إصلاح
    الجودة بيغيّر نص السطر ويسيبه بنفس الرقم، فمقارنة الرقم كانت بتقبل كادرين
    اترسموا للنص القديم وتوريهم على إنهم معاينة السطر الحالي: الشخص يصلّح
    السطر عشرين مرة ويشوف صورة أول مرة.

    `None` مش كارت: لو مفيش حاجة اتعرضت أو مفيش سطر مختار، الجواب لا.
    """
    if previewed is None or current is None:
        return False
    try:
        return tuple(previewed) == tuple(current)
    except TypeError:
        # اللي مش كارت (رقم قديم مثلاً) مش «حالي»: الحارس بيقفل على الخطأ بدل
        # ما يرمي استثناء جوه مسار الرسم.
        return False


def _stop(proc):
    """بيموّت ffmpeg وكل اللي طلّعه معاه.

    قبل كده كان terminate() وبعده kill() على العملية اللي شغّلناها بس، والطفل
    كان بيتولد في مجموعة العملية الأب، فمفيش شجرة تتقتل. المعاينة بتشغّل
    ffmpeg لكل كادر، فسيبان طفل واحد معناه عملية بتفضل بتاكل المعالج بعد ما
    المستخدم قفل أو غيّر الملف.
    """
    childproc.kill_tree(proc)


def run_frame(command, workdir, log_path, cancel=None, timeout=FRAME_TIMEOUT):
    """بيشغّل ffmpeg لكادر واحد، وبيقبل الإلغاء من غير ما يسيب عملية شغالة."""
    handle = open(log_path, "w", encoding="utf-8", errors="replace")
    try:
        proc = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                                stdout=handle, stderr=subprocess.STDOUT,
                                **childproc.spawn_kwargs(cwd=workdir))
    except Exception as error:
        handle.close()
        raise PreviewError("cue_preview_failed", str(error))
    deadline = time.time() + float(timeout)
    try:
        while proc.poll() is None:
            if cancel is not None and cancel.is_set():
                _stop(proc)
                raise PreviewError("cue_preview_cancelled")
            if time.time() > deadline:
                _stop(proc)
                raise PreviewError("cue_preview_failed", "ffmpeg took too long")
            time.sleep(0.05)
    finally:
        if proc.poll() is None:
            _stop(proc)
        try:
            handle.close()
        except Exception:
            pass
    if proc.returncode != 0:
        try:
            with open(log_path, encoding="utf-8", errors="replace") as reader:
                output = reader.read()
        except OSError:
            output = ""
        raise PreviewError("cue_preview_failed", _tail(output))


def render(video, rows, index, style, top=False, workdir=None, cancel=None, ffmpeg=None):
    """بيرسم الكادرين ويرجّع مساراتهم.

    بيرمي PreviewError بمفتاح معروف لكل حالة مش هينفع فيها العرض، عشان
    الواجهة تقول السبب الحقيقي بدل كادر فاضي أو كادر قديم.
    """
    video = str(video or "")
    times = frame_times(rows, index)
    if not video or not os.path.isfile(video):
        raise PreviewError("cue_preview_missing_video", video)
    helpers = _burn_helpers()
    if ffmpeg is None:
        ffmpeg = helpers.tool_path("ffmpeg")
    if not ffmpeg:
        raise PreviewError("cue_preview_no_ffmpeg")
    try:
        has_track = bool(helpers.has_video_stream(video))
    except Exception:
        # فحص المسار مش هو اللي يمنع المعاينة: لو ffprobe نفسه وقع، ffmpeg
        # هيقول إن مفيش فيديو في الخطوة اللي بعدها.
        has_track = True
    if not has_track:
        raise PreviewError("cue_preview_no_stream", os.path.basename(video))

    workdir = workdir or tempfile.mkdtemp(prefix="subflow-preview-")
    os.makedirs(workdir, exist_ok=True)
    source = os.path.join(workdir, "cue.srt")
    subs = os.path.join(workdir, SUB_NAME)
    _write_preview_srt(rows, index, source, subs, top)

    targets = []
    for name, seconds in zip(("start", "end"), times):
        target = os.path.join(workdir, "%s.png" % name)
        run_frame(frame_command(ffmpeg, video, seconds, target, style), workdir,
                  os.path.join(workdir, "%s.log" % name), cancel=cancel)
        if not os.path.isfile(target) or os.path.getsize(target) <= 0:
            raise PreviewError("cue_preview_failed", "ffmpeg wrote no image")
        targets.append(target)
    return {"start": targets[0], "end": targets[1], "times": times, "workdir": workdir}


def cleanup(workdir):
    """بيمسح مجلد المعاينة المؤقت. الفشل هنا مش مهم."""
    import shutil
    try:
        shutil.rmtree(workdir, ignore_errors=True)
    except Exception:
        pass
