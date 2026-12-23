# -*- coding: utf-8 -*-
"""حزمة جلسة واحدة: ملف واحد فيه اللي حصل، واللي اتقرر، واللي قبله.

بتاخد مجلد جلسة (اللي السجل بيكتبه)، وبتطلع zip فيه:
- events.jsonl: الأحداث زي ما هي.
- log.txt: السجل النصّي لو موجود.
- verdicts.json: نتيجة كل قدرة، لو اتقدمت.
- manifest.json: كل ملف في الحزمة، وحجمه، وهاشّه، وهل اتنضّف.
- failure-<id>.md: لكل فشل، مسار الكود والأحداث اللي قبله.

والقاعدة اللي الحزمة موجودة عشانها: أي ملف خام مش قادرين نضمن إنه اتنضّف
مايدخلش الحزمة خالص. مفيش «ندخّله ونقول إننا حاولنا»: الحزمة بتترفض كلها،
وبنقول أنهي ملف، عشان حد يشيله أو يمسحه بنفسه.

أداة تطوير، مش جزء من البرنامج اللي بيتسطّب: مكانها tools/ مع أدوات الشغل،
والبرنامج مابيستدعيهاش، ومش في قوايم setup_files.txt ولا uninstall.bat ولا
REQUIRED في check_release.py. اللي بيشغّلها شخص لما حاجة تبوظ، عشان يبعت حزمة
جلسة واحدة. ولو حد فكّر ينقلها للجذر «عشان تتبعت»، ده تغيير قرار مش تصليح سهو:
حزمة فيها سجلات بتطلع من جهاز حد لما تتبعت، ومجلد التسطيب مش مكانها.

وحدودها، مكتوبة هنا عشان محدش يكتشفها وهو بيشغّلها:
- الاختبارات بتشتغل على مجلدات جلسة مصنوعة، مش على جهاز حد. الفرق بينها وبين
  مجلد جلسة حقيقي لسه ما اتشافش.
- سقف الحجم بتاع السجل نفسه، مش على الحزمة: مفيش حد أقصى لحجم اللي بيطلع غير
  اللي السجل كتبه.
- مجلد فاضي بينجح، وبيطلع حزمة فيها manifest.json و verdicts.json وبس، من غير
  أي ملف جلسة. النجاح هنا مش معناه إن فيه حاجة اتبعتت.
- التصنيف بالاسم: events*.jsonl، و *.log، و run-*.txt، و log.txt، و fault.txt،
  و failed. أي اسم تاني بيترفض، وده عن قصد مش سهو.
"""
import hashlib
import io
import json
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import events  # noqa: E402


class BundleRefused(Exception):
    """ملف خام مش ممكن نضمن إنه اتنضّف، فالحزمة ما بتتبنيش."""

    def __init__(self, path, reason):
        self.path = path
        self.reason = reason
        Exception.__init__(self, "%s: %s" % (path, reason))


def _home_marks():
    home = os.path.expanduser("~")
    marks = [home, home.replace("\\", "/")] if home and len(home) > 3 else []
    return [mark for mark in marks if mark]


# أي مسار مطلق، مش بس مسارات البيت: الحزمة مالهاش دعوة بمسار على جهاز حد
# المسار ممكن يكون فيه مسافات (D:\Work\my file\a.mp4)، فالمطابقة بتمشي لحد
# آخر السطر أو لحد علامة تنصيص: بنمسح زيادة أحسن من إننا نسيب نص المسار
_PATH_SHAPES = (re.compile(r"(?<![\w<>])/[^\"'<>|\r\n]*"),
                re.compile(r"[A-Za-z]:[\\/][^\"'<>|\r\n]*"),
                re.compile(r"\\\\[^\"'<>|\r\n]*"))


# نفس الأشكال بس بحد أول مسافة: الفرق بينهم هو اللي بيقول إن السطر اتقطع
_STRICT_SHAPES = (re.compile(r"(?<![\w<>])/[^\s\"'<>|]+"),
                  re.compile(r"[A-Za-z]:[\\/][^\s\"'<>|]*"),
                  re.compile(r"\\\\[^\s\"'<>|]+"))


def truncated_lines(text):
    """عدد السطور اللي التنضيف شال منها أكتر من المسار نفسه."""
    total = 0
    for line in text.splitlines():
        loose = line
        strict = line
        for shape, narrow in zip(_PATH_SHAPES, _STRICT_SHAPES):
            loose = shape.sub("<path>", loose)
            strict = narrow.sub("<path>", strict)
        if loose != strict:
            total += 1
    return total


def scrub_for_bundle(text):
    """تنضيف أشد من تنضيف السجل: أي مسار مطلق بيبقى <path>."""
    text = events._scrub_text(text)
    for shape in _PATH_SHAPES:
        text = shape.sub("<path>", text)
    return text


def _surviving_paths(text):
    left = []
    for shape in _PATH_SHAPES:
        left.extend(match.group(0) for match in shape.finditer(text))
    return left


def _still_carries_a_path(text):
    """بعد التنضيف: فيه حاجة شكلها مسار مستخدم؟ لو أيوة، الملف مش آمن."""
    low = text.lower()
    for mark in _home_marks():
        if mark.lower() in low:
            return mark
    for shape in ("\\users\\", "/users/"):
        if shape in low:
            return shape
    return ""


def scrub_dump(path):
    """بيقرا ملف خام، بيرجّع (النص المنضّف، بايتات). بيرفض لو مش نص."""
    try:
        with open(path, "rb") as handle:
            raw = handle.read()
    except OSError as error:
        raise BundleRefused(path, "cannot be read: %s" % error)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        # مش نص: مفيش طريقة نقول إن اللي جواه اتنضّف
        raise BundleRefused(path, "not UTF-8 text, so its contents cannot be scrubbed")
    truncated = truncated_lines(text)
    cleaned = scrub_for_bundle(text)
    survivors = _surviving_paths(cleaned)
    if survivors:
        raise BundleRefused(path, "a path survived the scrub: %r" % survivors[:3])
    left = _still_carries_a_path(cleaned)
    if left:
        raise BundleRefused(path, "a user path survived the scrub: %r" % left)
    return cleaned, cleaned.encode("utf-8"), truncated


def _classify(name):
    """نوع الملف، أو رفض. اللي مش معروف مايتخطاش في صمت."""
    if name == "events.jsonl" or (name.startswith("events.") and name.endswith(".jsonl")):
        return "events"
    if name in ("failed", "fault.txt"):
        return "marker"
    if name.endswith(".log"):
        return "log"
    if name == "log.txt" or (name.startswith("run-") and name.endswith(".txt")):
        # السجل النصّي اللي البرنامج بيكتبه. أي .txt تاني ممكن يكون نص حر
        # لشخص، والسجل بيحوّل النص لأعداد، فالحزمة مش هتحمله بدل السجل
        return "log"
    return ""


def _collect(folder, prefix, found, with_stacks=True):
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            continue
        if name == "events.key":
            # المفتاح ده بيخلي كل توكن في السجل قابل للعكس، فمايدخلش حزمة أبدًا.
            # استثناء بالاسم، مش تصنيف: مايتحسبش ملف جلسة أصلًا
            continue
        if not _classify(name):
            raise BundleRefused(path, "not a file this bundle knows how to classify")
        found.append((prefix + name, path))
    # السجل بيكتب stacks جوا مجلد الجلسة، مش جنب المجلدات. المسار اللي فوق
    # بينده بـwith_stacks=False عن قصد: مجلد stacks جنب الجلسات مش من اللي
    # السجل بيكتبه، وضمّه كان هيدخّل ملفات من مكان مش جزء من العقد بتاع الحزمة.
    stacks = os.path.join(folder, "stacks")
    if with_stacks and os.path.isdir(stacks):
        for name in sorted(os.listdir(stacks)):
            path = os.path.join(stacks, name)
            if os.path.isfile(path):
                found.append((prefix + "stacks/" + name, path))
    return found


def _session_files(folder):
    """(اسم في الحزمة، المسار) لكل ملف الجلسة اللي بيدخل.

    السجل بيكتب كل جلسة في مجلد جوا المجلد العام، والسجل النصّي (run-*.txt)
    بيكتب جنب المجلدات مش جواها. الاتنين بيتقراوا، وكل ملف ليه اسم واحد في
    الحزمة، فمافيش مدخل مكرر.
    """
    found = []
    sessions = [os.path.join(folder, name) for name in sorted(os.listdir(folder))
                if os.path.isdir(os.path.join(folder, name)) and
                os.path.isfile(os.path.join(folder, name, "events.jsonl"))]
    if sessions:
        for session in sessions:
            _collect(session, os.path.basename(session) + "/", found)
        # نفس الدالة اللي بتقرا مجلد الجلسة، عن قصد: استثناء events.key لازم
        # يكون في مكان واحد، وإلا أول حد يعيد ترتيب المسار التاني بيفتح ثغرة
        _collect(folder, "root/", found, with_stacks=False)
        return found
    return _collect(folder, "", found)


def _events_before(lines, index, count=20):
    start = max(0, index - count)
    return lines[start:index]


def build(folder, out_path, verdicts=None):
    """بيبي الحزمة. بيرمي BundleRefused لو فيه ملف خام مش آمن، وما بيكتبش حاجة."""
    if not os.path.isdir(folder):
        raise BundleRefused(folder, "no such session folder")
    parts = []
    for name, path in _session_files(folder):
        cleaned, payload, truncated = scrub_dump(path)
        parts.append({"name": name, "bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest(),
                      "scrubbed": True, "truncated_lines": truncated,
                      "payload": payload})
    events_part = next((p for p in parts if p["name"].endswith("events.jsonl")), None)
    lines = []
    if events_part is not None:
        for raw in events_part["payload"].decode("utf-8").splitlines():
            raw = raw.strip()
            if raw:
                try:
                    lines.append(json.loads(raw))
                except ValueError:
                    continue
    # النتايج بتتنضّف زي أي حاجة تانية: صف بيشاور على مسار مايدخلش الحزمة زي ما هو
    verdicts_text = scrub_for_bundle(json.dumps(verdicts or {}, indent=2, ensure_ascii=False))
    survivors = _surviving_paths(verdicts_text)
    if survivors:
        raise BundleRefused("verdicts", "a path survived the scrub: %r" % survivors[:3])
    try:
        verdicts_clean = json.loads(verdicts_text)
    except ValueError as error:
        raise BundleRefused("verdicts", "the scrubbed verdicts are not JSON any more: %s" % error)
    manifest = {"files": [{key: p[key] for key in ("name", "bytes", "sha256", "scrubbed",
                                                    "truncated_lines")}
                          for p in parts],
                "truncated_lines": sum(p["truncated_lines"] for p in parts),
                "verdicts": verdicts_clean}
    failures = []
    for position, record in enumerate(lines):
        if record.get("lvl") != "error":
            continue
        failures.append({"ev": record.get("ev"), "ts": record.get("ts"),
                         "code": record.get("code"), "data": record.get("data") or {},
                         "before": _events_before(lines, position)})
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as bundle:
        for part in parts:
            bundle.writestr(part["name"], part["payload"])
        bundle.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
        bundle.writestr("verdicts.json", verdicts_text)
        for index, failure in enumerate(failures, 1):
            body = ["# %s at %s" % (failure["ev"], failure["ts"]),
                    "", "code: %s" % failure["code"]]
            data = failure.get("data") or {}
            if data.get("top_frame"):
                body.append("top_frame: %s" % data["top_frame"])
            if data:
                body.append("data: %s" % json.dumps(data, ensure_ascii=False, sort_keys=True))
            body += ["", "## before"]
            for record in failure["before"]:
                body.append("- %s %s %s" % (record.get("ts"), record.get("ev"), record.get("code")))
            bundle.writestr("failure-%d.md" % index, "\n".join(body) + "\n")
    with open(out_path, "wb") as handle:
        handle.write(buffer.getvalue())
    return {"path": out_path, "files": len(parts), "failures": len(failures),
            "bytes": len(buffer.getvalue())}


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="Build one self-contained session bundle.")
    parser.add_argument("--session", required=True, help="the session folder the log wrote")
    parser.add_argument("--out", required=True, help="the zip to write")
    parser.add_argument("--verdicts", default="", help="verdicts JSON from the self-check run")
    args = parser.parse_args(argv)
    verdicts = None
    if args.verdicts:
        with open(args.verdicts, encoding="utf-8") as handle:
            verdicts = json.load(handle)
    try:
        result = build(args.session, args.out, verdicts)
    except BundleRefused as refused:
        print("refused: %s" % refused, file=sys.stderr)
        return 3
    print("wrote %(path)s: %(files)d files, %(failures)d failures, %(bytes)d bytes" % result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
