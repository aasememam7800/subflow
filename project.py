# -*- coding: utf-8 -*-
"""ملف المشروع: كل شغل المستخدم في ملف واحد يفتحه تاني.

الملف JSON بإصدار، وفيه: قايمة الملفات (فيديو + ترجمة + سطور الترجمة بعد أي تعديل)،
وإعدادات المشروع، ومجلد الإخراج. الفكرة إن «افتح مشروع» يرجّع الشغل زي ما كان
بالظبط، و«حفظ تلقائي» يضمن إن انهيار البرنامج مش بيضيّع الشغل.

قواعد مقصودة:
- الكتابة ذرّية: بنكتب في ملف مؤقت جنبه وبعدين os.replace. انهيار في النص بيسيب
  الملف القديم سليم، مش ملف نصه مقطوع.
- الإصدار في أول الملف. ملف من إصدار أحدث بيتقال للمستخدم بصراحة بدل ما نقراه غلط.
- الحفظ التلقائي ملف جنب المشروع (`.autosave`) وبيتقارن بوقت آخر حفظ.
- الموديول ده مفيش فيه أي Qt: بيتقرا ويتكتب من الاختبارات ومن غير واجهة.
"""

import json
import os
import time

FORMAT = "subflow-project"
VERSION = 1
EXTENSION = ".subflow"
AUTOSAVE_SUFFIX = ".autosave"
STAMP_FORMAT = "%Y-%m-%dT%H:%M:%S"


class ProjectError(RuntimeError):
    """مشكلة في ملف المشروع، بجملة تتفهم من غير traceback."""


def _stamp():
    return time.strftime(STAMP_FORMAT)


def new(settings=None, output_dir=""):
    """مشروع جديد فاضي."""
    now = _stamp()
    return {
        "format": FORMAT,
        "version": VERSION,
        "created": now,
        "modified": now,
        "output_dir": str(output_dir or ""),
        "settings": dict(settings or {}),
        "files": [],
    }


def add_file(project, video, srt="", txt="", lines=None, mode=""):
    """بيضيف ملف للقائمة. بيرجع السطر اللي اتضاف."""
    entry = {
        "video": str(video or ""),
        "srt": str(srt or ""),
        "txt": str(txt or ""),
        "mode": str(mode or ""),
        "lines": [_clean_line(line) for line in (lines or [])],
    }
    project.setdefault("files", []).append(entry)
    return entry


def _clean_line(line):
    """السطر في الملف: [بداية, نهاية, نص]. الأرقام float والنص string دايمًا."""
    if not isinstance(line, (list, tuple)) or len(line) < 3:
        raise ProjectError("a subtitle line must be [start, end, text]")
    try:
        start = float(line[0])
        end = float(line[1])
    except (TypeError, ValueError):
        raise ProjectError("a subtitle line has a non-numeric time: %r" % (line,))
    return [start, end, str(line[2] if line[2] is not None else "")]


def set_lines(project, index, lines):
    """بيستبدل سطور ملف في المشروع (بعد تعديل في المحرر مثلًا)."""
    files = project.get("files") or []
    if not 0 <= int(index) < len(files):
        raise ProjectError("no file at position %d in the project" % int(index))
    files[int(index)]["lines"] = [_clean_line(line) for line in (lines or [])]
    return files[int(index)]


def line_count(project):
    return sum(len(entry.get("lines") or []) for entry in (project.get("files") or []))


def summary(project):
    """جملة قصيرة للواجهة: عدد الملفات والسطور."""
    files = len(project.get("files") or [])
    return "%d file(s), %d line(s)" % (files, line_count(project))


def _retry(action, attempts=5, pause=0.1):
    """إعادة محاولة على ويندوز: الملف ممكن يكون مفتوح لحظة (فاحص فيروسات/فهرس)."""
    last = None
    for attempt in range(attempts):
        try:
            return action()
        except OSError as error:
            last = error
            if attempt + 1 >= attempts:
                break
            time.sleep(pause * (attempt + 1))
    raise last


def save(project, path, atomic=True):
    """بيحفظ المشروع. الكتابة ذرّية: مؤقت في نفس المجلد وبعدين os.replace."""
    path = str(path or "")
    if not path:
        raise ProjectError("no path was given for the project file")
    project = dict(project or {})
    project["format"] = FORMAT
    project["version"] = VERSION
    project.setdefault("created", _stamp())
    project["modified"] = _stamp()
    project.setdefault("files", [])
    project.setdefault("settings", {})
    project.setdefault("output_dir", "")

    folder = os.path.dirname(os.path.abspath(path))
    if folder and not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    text = json.dumps(project, ensure_ascii=False, indent=1)
    if not atomic:
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        return path

    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        try:
            os.fsync(handle.fileno())
        except OSError:
            pass          # fsync مش متاح على كل أنظمة الملفات، والكتابة نفسها تمت
    try:
        _retry(lambda: os.replace(temp, path))
    except OSError as error:
        try:
            os.remove(temp)
        except OSError:
            pass
        raise ProjectError("could not replace the project file: %s" % error)
    return path


def load(path):
    """بيقرا مشروع ويتأكد من الصيغة والإصدار. بيرمي ProjectError بجملة مفهومة."""
    path = str(path or "")
    if not path or not os.path.isfile(path):
        raise ProjectError("the project file is not there: %s" % (path or "?"))
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except ValueError as error:
        raise ProjectError("the project file is not valid JSON: %s" % error)
    except OSError as error:
        raise ProjectError("could not read the project file: %s" % error)
    return validate(data, path)


def validate(data, path=""):
    """التحقق من المحتوى بعد القراءة (وبيتنادى في الاختبارات لوحدها كمان)."""
    if not isinstance(data, dict):
        raise ProjectError("the project file does not contain an object")
    if str(data.get("format") or "") != FORMAT:
        raise ProjectError("this is not a SubFlow project file: %s" % (path or "?"))
    try:
        version = int(data.get("version"))
    except (TypeError, ValueError):
        raise ProjectError("the project file has no version number")
    if version > VERSION:
        raise ProjectError("this project was made by a newer SubFlow (project version %d, "
                           "this build reads up to %d)" % (version, VERSION))
    files = data.get("files")
    if files is None:
        data["files"] = []
    elif not isinstance(files, list):
        raise ProjectError("the project file has a broken file list")
    else:
        for entry in files:
            if not isinstance(entry, dict):
                raise ProjectError("the project file has a broken entry in the file list")
            lines = entry.get("lines") or []
            if not isinstance(lines, list):
                raise ProjectError("the project file has a broken line list")
            entry["lines"] = [_clean_line(line) for line in lines]
    if not isinstance(data.get("settings"), dict):
        data["settings"] = {}
    data["version"] = version
    return data


def is_project_file(path):
    return str(path or "").lower().endswith(EXTENSION)


def autosave_path(path):
    return str(path or "") + AUTOSAVE_SUFFIX


def save_autosave(project, path):
    """حفظ تلقائي جنب المشروع نفسه، بنفس الكتابة الذرّية.

    بعد الكتابة بنتأكد إن وقت تعديل النسخة دي أحدث من المشروع اللي بتظلله.
    على ويندوز ساعة الملفات ممكن تسجّل نفس اللحظة للملفين، و«أحدث من» بترجّع
    لا، فالنسخة اللي فيها شغل المستخدم ما تتعرضش بعد انهيار. النسخة اللي
    كتبناها دلوقتي هي الأحدث فعلاً، فبنرفع وقتها لو اتساوى بس.
    """
    target = autosave_path(path)
    saved = save(project, target)
    _mark_newer_than(saved, path)
    return saved


def _mark_newer_than(target, other):
    """بيخلّي وقت تعديل target أحدث من other لما الساعة تسجّل نفس اللحظة."""
    try:
        if not target or not os.path.isfile(str(other or "")):
            return
        mine = os.path.getmtime(target)
        theirs = os.path.getmtime(str(other))
        if mine > theirs:
            return
        stamp = theirs + 1.0
        os.utime(target, (stamp, stamp))
    except OSError:
        pass          # لو الوقت ما اتغيّرش، newer_autosave هيرجع لا بدل ما يقع


def discard_autosave(path):
    """بعد حفظ ناجح أو بعد ما المستخدم يرفض الاسترجاع."""
    target = autosave_path(path)
    try:
        _retry(lambda: os.remove(target))
        return True
    except OSError:
        return False


def newer_autosave(path):
    """مسار الحفظ التلقائي لو فيه شغل أحدث من الملف نفسه، وإلا "".

    المشروع نفسه مش موجود (انهيار قبل أول حفظ): الحفظ التلقائي هو اللي يتعرض.
    """
    target = autosave_path(path)
    if not os.path.isfile(target):
        return ""
    if not os.path.isfile(str(path or "")):
        return target
    try:
        return target if os.path.getmtime(target) > os.path.getmtime(str(path)) else ""
    except OSError:
        return ""

