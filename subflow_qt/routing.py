# -*- coding: utf-8 -*-
"""نوع الملف اللي اتسحب، عشان يروح للصفحة اللي بتشتغل عليه فعلاً.

صفحة التفريغ كانت بتستقبل أي حاجة، وبعدين تفلتر الفيديو والصوت وتسيب الباقي
من غير رد. الملف الترجمة (srt/ass) والملف النصي (txt) ليهم وجهة حقيقية في
التطبيق، والفرق بينهم هو اللي الموديول ده بيحدده:

- srt/ass: توقيتات جاهزة، فمكانهم المحرر.
- txt: مالوش توقيتات خالص، فمستحيل يبقى ترجمة. لو شكله أزواج (أصل، ترجمة)
  فهو قاموس، ومكانه استيراد القاموس في الإعدادات. غير كده هو نص عادي،
  والتطبيق ما عندوش طريق بياخد نص من غير توقيتات، فبيقولها للمستخدم بدل ما
  يخترع توقيتات أو يعتبره سطر واحد.
"""
import os

from subtitles import SUBTITLE_FORMATS as SUBTITLE_EXTS

MEDIA = "media"
SUBTITLE = "subtitle"
DOCUMENT = "document"
PDF = "pdf"
PAIRS = "pairs"
TEXT = "text"
UNKNOWN = "unknown"

TEXT_EXTS = (".txt",)
# الملف الأكبر من كده مش قاموس بيدوي: بنقرا أول جزء بس ونحكم عليه
PAIRS_SAMPLE_BYTES = 512 * 1024
PAIRS_SAMPLE_LINES = 200
_SEPARATORS = ("\t", "=", ",")


def _extension(path):
    return os.path.splitext(str(path or ""))[1].lower()


def _sample(path):
    """أول جزء من الملف كنص: القراءة الكاملة لملف 20MB عشان نعرف نوعه زيادة."""
    with open(path, "rb") as handle:
        raw = handle.read(PAIRS_SAMPLE_BYTES)
    for encoding in ("utf-8-sig", "utf-16", "cp1256", "latin-1"):
        try:
            return raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", "replace")


def looks_like_pairs(path):
    """كل سطر منطوق لازم يكون فيه فاصل واحد بنصين. سطر واحد شاذ = مش قاموس."""
    try:
        text = _sample(path)
    except OSError:
        return False
    seen = 0
    for line in text.splitlines()[:PAIRS_SAMPLE_LINES]:
        body = line.strip()
        if not body or body.startswith("#"):
            continue
        for separator in _SEPARATORS:
            if separator in body:
                left, _, right = body.partition(separator)
                if left.strip() and right.strip():
                    seen += 1
                    break
        else:
            # سطر من غير فاصل: مش قاموس، حتى لو اللي قبله كان
            return False
    return seen > 0


def _document_kind(path):
    """نوع المستند أو سبب رفضه، من documents نفسها عشان السبب يفضل واحد."""
    import documents
    return documents.kind_of(path)


def classify(path, media_exts=()):
    """نوع الملف من امتداده ومحتواه. بيرجّع واحد من الثوابت فوق."""
    path = str(path or "")
    if not path or not os.path.isfile(path):
        return UNKNOWN
    extension = _extension(path)
    if extension in tuple(media_exts):
        return MEDIA
    if extension in SUBTITLE_EXTS:
        return SUBTITLE
    if extension in TEXT_EXTS:
        return PAIRS if looks_like_pairs(path) else TEXT
    if extension == ".pdf":
        # PDF مالوش قرار بعد: بنقوله إنه مش مدعوم بدل ما نجرّب ونطلع نص مقلوب
        return PDF
    kind = _document_kind(path)
    if kind == "supported":
        # مستند Office مشفّر بيفضل بنفس الامتداد بس محتواه OLE: لازم يتقال
        # «محمي بكلمة سر» من أول لحظة، مش بعد ما نحاول نفتحه
        try:
            import documents
            with open(path, "rb") as handle:
                if handle.read(8).startswith(documents.OLE_MAGIC):
                    return "encrypted"
        except OSError:
            return "unreadable"
        return DOCUMENT
    if kind != "unsupported":
        # سبب رفض محدد (مشفّر، صيغة قديمة، عرض، ملف Apple) - بيرجع بنوعه
        return kind
    return UNKNOWN


def classify_many(paths, media_exts=()):
    """[(النوع، المسار)] بنفس الترتيب اللي اتحطّت بيه."""
    return [(classify(path, media_exts), str(path)) for path in paths]


def split(paths, media_exts=()):
    """قواميس نوع -> مسارات، عشان اللي بينادي يشتغل على كل نوع لوحده."""
    groups = {}
    for kind, path in classify_many(paths, media_exts):
        groups.setdefault(kind, []).append(path)
    return groups
