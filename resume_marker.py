# -*- coding: utf-8 -*-
"""علامة الاستكمال: فهرس على المخرج، مش مصدر حقيقة.

المخرج (.srt) هو الحقيقة: عدد السطور اللي فيه هو اللي اتعمل فعلًا. العلامة
بتقول المحرك وقف فين، وبتتحفظ في مجلد حالة التطبيق — مش جنب ملفات المستخدم
اللي بيبعتهم لحد تاني.

قواعد ثابتة:
* العلامة بتتكتب ذرّيًا (ملف مؤقت ثم os.replace)، فمفيش علامة نصها مكتوب.
* علامة مقروءش أو ناقصة = مش موجودة. علامة تالفة ما توقفش شغل، بس بتضيّع
  الاستكمال.
* الهوية (بصمة المصدر + إعداداته + مسار المخرج) جزء من العلامة: أي اختلاف
  معناها ابدأ من الأول، والعلامة القديمة تتشال.
* العلامة لو ادّعت أكتر من اللي في المخرج، بتتصحّح هي لتحت — المخرج ما
  بيتنطش لفوق عشان علامة بتقول كده.
"""
import hashlib
import json
import logging
import os
import uuid

SCHEMA = "subflow.resume/v1"

LOGGER = logging.getLogger("subflow.resume_marker")


def _same_path(path):
    """المسار اللي بيتقارن وبيتكتب في اسم العلامة: مطلق، وبحروف موحّدة.

    على ويندوز الملف واحد مهما اختلفت حالة الحروف، و`abspath` ما بتوحّدهاش،
    فمسارين لنفس الملف كانوا بيتقروا كشغلين مختلفين والعلامة تتوه. على POSIX
    `normcase` ما بتغيّرش حاجة.
    """
    return os.path.normcase(os.path.abspath(str(path)))


# الإعدادات اللي بتغيّر النص نفسه. لو أي واحدة اتغيرت، الشغل ده مش نفس الشغل.
# القايمة دي واحدة في مكان واحد، وعندها حارس (tests/test_transcription_checkpoint)
# بيفشل لما إعداد جديد يتضاف للبرنامج ومايتحطش هنا أو في قايمة «مالوش علاقة
# بالنص». الإعداد اللي بيتضاف من غير ما حد ياخد باله هو اللي بيسيب نقطة
# استكمال تعمل على شغل تاني.
FINGERPRINT_SETTINGS = ("language", "timing", "denoise",
                        "clean_video", "model", "engine")


def fingerprint(source_path, output_path=None, settings=None):
    """هوية الشغل: المصدر (حجمه ووقته) + المخرج + الإعدادات اللي بتغيّر النص.

    المخرج اختياري: التفريغ بيختار اسم مخرجه في كل محاولة (unique_base)، فاللي
    بيكتب علامة تفريغ بيمسكها بالمصدر وإعداداته بس. علامة مفتاحها اسم مخرج
    بيتغيّر كانت بتضيع بالظبط في الحالة اللي محتاجاها.
    """
    try:
        info = os.stat(source_path)
        size, mtime = int(info.st_size), int(info.st_mtime_ns)
    except OSError:
        size, mtime = -1, -1
    chosen = {}
    for key in FINGERPRINT_SETTINGS:
        value = (settings or {}).get(key)
        if isinstance(value, bool) or value is None:
            chosen[key] = value
        else:
            chosen[key] = str(value)
    identity = {"source": _same_path(source_path),
                "size": size, "mtime": mtime,
                "settings": chosen}
    if output_path is not None:
        identity["output"] = _same_path(output_path)
    return identity


def key_for(output_path):
    """اسم العلامة من مسار المخرج نفسه: ملف واحد لكل مخرج."""
    digest = hashlib.sha1(_same_path(output_path).encode("utf-8")).hexdigest()
    return digest[:24] + ".json"


def path_for(state_dir, output_path):
    return os.path.join(str(state_dir), key_for(output_path))


def clear(state_dir, output_path):
    try:
        os.remove(path_for(state_dir, output_path))
    except OSError:
        pass


def write(state_dir, output_path, data):
    """كتابة ذرّية: تمب في نفس المجلد، ثم replace. نصف علامة مش موجودة."""
    target = path_for(state_dir, output_path)
    folder = os.path.dirname(target) or "."
    try:
        os.makedirs(folder, exist_ok=True)
        temp = "%s.%d.%s.tmp" % (target, os.getpid(), uuid.uuid4().hex[:12])
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump(dict(data, schema=SCHEMA), handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, target)
        return True
    except OSError:
        return False


def read(state_dir, output_path):
    """العلامة، أو {} لو مش موجودة أو تالفة أو ناقصة حاجة أساسية."""
    try:
        with open(path_for(state_dir, output_path), "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        return {}
    if not isinstance(data.get("fingerprint"), dict):
        return {}
    cues = data.get("cues")
    if isinstance(cues, bool) or not isinstance(cues, int) or cues < 0:
        return {}
    return data


def matches(marker, expected):
    """نفس الشغل؟ (مصدر بنفس الحجم والوقت، نفس المخرج، نفس الإعدادات)."""
    return bool(marker) and marker.get("fingerprint") == expected


def settle(state_dir, output_path, marker, actual_cues, expected):
    """كم سطر نكمّل منه، بعد ما نخلّي العلامة تطابق المخرج.

    المخرج هو الحكم: لو العلامة ادّعت أكتر (٦٢ والملف فيه ٤٠) بترجع ٤٠
    والعلامة تتصحّح لتحت. ولو العلامة أقل، المخرج فيه أكتر، فبنكمّل من
    اللي في المخرج. لو الهوية اتغيرت، العلامة تتشال ونبدأ من الأول.
    """
    actual = max(0, int(actual_cues or 0))
    if not marker:
        # مفيش علامة: السطور اللي في المخرج مصدرها مش معروف، فمش بنكمّل عليها
        return 0
    if not matches(marker, expected):
        clear(state_dir, output_path)
        return 0
    claimed = int(marker.get("cues") or 0)
    if claimed != actual:
        if not write(state_dir, output_path, dict(marker, cues=actual)):
            LOGGER.warning("the resume marker could not be corrected for %s",
                           output_path)
    return actual


SIGNAL_KEYS = ("avg_logprob", "no_speech_prob", "compression_ratio")


def mark(state_dir, output_path, expected, cues, complete=False, rows=None, signals=None):
    """تقدّم العلامة. السطور نفسها بتتحفظ معاها، مش عدد بس.

    العدد اللي من غير سطوره دعوى: العلامة كانت بتقول «١٢٠ سطر» والمخرج بيتكتب
    في الآخر، فمحاولة وقفت في النص كانت بتسيب رقم من غير أي نص وراه. اللي
    بيكتب علامة بيكتب السطور اللي اتفرّغت، واللي بيقراها بيكمّل منها.
    """
    data = {"fingerprint": expected, "cues": int(cues or 0),
            "complete": bool(complete)}
    if rows is not None:
        data["rows"] = [[float(row[0]), float(row[1]), str(row[2])] for row in rows]
    if signals is not None:
        # إشارات الثقة بتتكتب مع السطور: من غيرها محاولة مكمّلة بتفقد القياس
        # اللي المحاولة الأولى عملته، والتقرير بيطلع من غير قياس - أو ما بيطلعش
        # خالص (شوف tests/test_the_report_survives_a_resume.py).
        data["signals"] = [None if signal is None else
                           {key: signal.get(key) for key in SIGNAL_KEYS}
                           for signal in signals]
    return write(state_dir, output_path, data)


def signals(marker):
    """إشارات الثقة المحفوظة مع السطور، أو [] لو مفيش أو مش مقروءة.

    عنصر None معناه «الصف ده اتكتب قبل ما الإشارات تتكتب» - مش صفر ولا «سليم».
    """
    saved = marker.get("signals") if isinstance(marker, dict) else None
    if not isinstance(saved, list):
        return []
    out = []
    for item in saved:
        if item is None:
            out.append(None)
        elif isinstance(item, dict):
            out.append({key: item.get(key) for key in SIGNAL_KEYS})
        else:
            return []
    return out


def rows(marker):
    """السطور المحفوظة في العلامة، أو [] لو مفيش أو مش مقروءة."""
    saved = marker.get("rows") if isinstance(marker, dict) else None
    if not isinstance(saved, list):
        return []
    clean = []
    for row in saved:
        if not isinstance(row, list) or len(row) != 3:
            return []
        try:
            start, end = float(row[0]), float(row[1])
        except (TypeError, ValueError):
            return []
        if end <= start:
            return []
        clean.append((start, end, str(row[2])))
    return clean
