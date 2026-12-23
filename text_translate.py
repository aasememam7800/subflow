# -*- coding: utf-8 -*-
"""ترجمة ملف نصي: سطر بسطر، من غير أي توقيتات.

الملف النصي مالوش توقيتات، فالناتج **نص** مش ترجمة. القاعدة اللي الموديول ده
بيحافظ عليها: ما بنخترعش توقيتات، وما بنلمّش الملف كله في سطر واحد، وما
بنكتبش فوق الملف الأصلي.

الأسطر الفاضية بتفضل في مكانها، فشكل الفقرات بيفضل زي ما هو؛ الترجمة بتحصل
على الأسطر اللي فيها كلام بس، على دفعات، عشان ملف كبير ما يتحولش لمية ألف
طلب منفصل ولا يقعد من غير أي تقدم مدة طويلة.
"""
import os

from atomic_write import atomic_write

# ويندوز: Notepad القديم بيقرا UTF-8 من غير BOM كأنه ANSI، فالعربي بيطلع رموز
ENCODING_OUT = "utf-8-sig"
_ENCODINGS = ("utf-8-sig", "utf-16", "cp1256", "latin-1")
BATCH = 50


def read_text(path):
    """نقرا الملف بأول ترميز ينفع. cp1256 قبل latin-1 لأن العربي مش لاتيني.

    UTF-16 بنجرّبه بس لو فيه BOM: من غير BOM أي بايتين بيتقروا كحرف، فملف
    عربي cp1256 كان بيتقري كورى بدل ما يترفض ويوصل لـcp1256.
    """
    with open(path, "rb") as handle:
        raw = handle.read()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return raw.decode("utf-16")
        except (UnicodeDecodeError, LookupError):
            pass
    for encoding in ("utf-8-sig", "cp1256", "latin-1"):
        try:
            return raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", "replace")


def output_path(source, dst, folder=None):
    """مسار الناتج، ومستحيل يساوي مسار الأصل.

    لو الاسم اللي طلع هو نفس اسم الأصل (ترجمة لملف اسمه بالفعل باللغة دي)،
    بنحط لاحقة واضحة بدل ما نكتب فوق الأصل.
    """
    source = str(source or "")
    folder = folder or os.path.dirname(os.path.abspath(source))
    stem, extension = os.path.splitext(os.path.basename(source))
    code = str(dst or "").strip().lower() or "out"
    target = os.path.join(folder, "%s.%s.txt" % (stem, code))
    if stem.lower().endswith("." + code) or os.path.abspath(target) == os.path.abspath(source):
        # الاسم طالع باللغة مرتين (notes.ar.txt -> notes.ar.ar.txt) أو هو نفسه
        # مسار الأصل: لاحقة واضحة بدل اسم ملخبط أو كتابة فوق الأصل
        target = os.path.join(folder, "%s.translated.txt" % stem)
    return target


def _lines_to_translate(lines):
    return [index for index, line in enumerate(lines) if line.strip()]


def translate_lines(lines, dst, translate, progress=None, cancel=None, batch=BATCH):
    """قلب العملية: بيترجم الأسطر اللي فيها كلام في نفس القايمة ويرجّع العدد.

    مشترك بين الملف النصي والمستند، عشان القواعد (الأسطر الفاضية، الدفعات،
    خطأ لو الرد أقصر) تبقى واحدة في المكانين.
    """
    lines = list(lines)
    wanted = _lines_to_translate(lines)
    if not wanted:
        raise ValueError("مفيش كلام يترجم")
    total = len(wanted)
    done = 0
    for start in range(0, total, max(1, int(batch))):
        if cancel is not None and cancel():
            raise RuntimeError("اتلغى")
        chunk = wanted[start:start + max(1, int(batch))]
        result = list(translate([lines[index] for index in chunk]) or [])
        if len(result) != len(chunk):
            raise RuntimeError("الترجمة رجّعت %d سطر بدل %d" % (len(result), len(chunk)))
        for index, value in zip(chunk, result):
            lines[index] = value
        done += len(chunk)
        if progress is not None:
            progress(done, total)
    return lines, total


def write_lines(target, lines, trailing_newline=True):
    """كتابة الناتج بترميز يفهمه Notepad، وسطر جديد في الآخر زي الأصل."""
    with atomic_write(target, encoding=ENCODING_OUT, newline="\n") as handle:
        handle.write("\n".join(lines))
        if trailing_newline:
            handle.write("\n")
    return target


def translate_document(path, src, dst, translate, progress=None, cancel=None,
                       batch=BATCH, folder=None):
    """مستند (docx/xlsx/odt/epub/csv): بنستخرج نصه ونترجمه، والناتج .txt.

    الاسم بياخد صيغة الأصل (report.docx -> report.ar.txt) عشان مستندين مختلفين
    ما يكتبوش فوق ترجمة بعض.
    """
    import documents
    lines = documents.extract_text(path)
    translated, count = translate_lines(lines, dst, translate,
                                        progress=progress, cancel=cancel, batch=batch)
    target = output_path(path, dst, folder)
    return write_lines(target, translated), count


def translate_text_file(path, src, dst, translate, progress=None, cancel=None,
                        batch=BATCH, folder=None):
    """بيترجم الأسطر اللي فيها كلام ويرجّع (مسار الناتج، عدد الأسطر المترجمة).

    `translate` دالة بتاخد ليست نصوص وبترجع ليست تراجم بنفس الطول — المحرك
    الحقيقي بيتحط من برّه، فالاختبار ما بيحتاجش موديل ولا شبكة.
    """
    if not path or not os.path.isfile(path):
        raise IOError("مفيش ملف نصي: %s" % path)
    text = read_text(path)
    translated, count = translate_lines(text.splitlines(), dst, translate,
                                        progress=progress, cancel=cancel, batch=batch)
    target = output_path(path, dst, folder)
    return write_lines(target, translated, trailing_newline=text.endswith("\n")), count
