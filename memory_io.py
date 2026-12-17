# -*- coding: utf-8 -*-
"""تصدير واستيراد القاموس وذاكرة الترجمة كملفات.

المستخدم بيقدر يكتب قاموسه في خانة نص، لكن ما كانش يقدر يطلّعه منها ولا
يستورد قاموس جاهز، وذاكرة الترجمة كان بيشوف عددها بس ويصفّرها. الملف ده
بيدّي الاتنين مسار ملف: CSV أو TSV للقاموس والذاكرة، وTMX لتبادل الذاكرة
مع أدوات الترجمة التانية.

قواعد ثابتة:
- مفيش أي شبكة ولا محرّك هنا: قراءة وكتابة ملفات نصية بس.
- القراءة متسامحة: UTF-8 (بـBOM أو من غيره)، ولو الملف عربي بترميز ويندوز
  القديم (cp1256) بيتقرا برضه، وسطر العناوين بيتخطى لو موجود.
- الكتابة UTF-8 بـBOM للملفات المفتوحة (CSV/TSV) عشان Excel على ويندوز
  يعرض العربي صح، وUTF-8 عادي لـTMX زي ما الستاندرد بيطلب.
- الاستيراد بيدمج مش بيستبدل: الأصل اللي موجود ما يتغيّرش، والجديد بس بيتضاف.
"""
import csv
import io
import os
import xml.etree.ElementTree as ElementTree

GLOSSARY_EXTS = (".csv", ".tsv", ".txt")
TM_EXTS = (".csv", ".tsv", ".tmx")

CSV_EXTS = (".csv", ".tsv", ".txt")

# سطور العناوين اللي بتكتبها الأدوات التانية فوق الجدول
HEADER_WORDS = {
    "source", "target", "src", "dst", "from", "to", "term", "translation",
    "المصدر", "الهدف", "الأصل", "الترجمة", "من", "إلى", "الكلمة", "المعنى",
}

TMX_VERSION = "1.4"
TMX_UNDETERMINED = "und"


class MemoryIOError(RuntimeError):
    """خطأ مقروء للمستخدم: الملف مش موجود، أو مش بالشكل المتوقع."""


# ---------- أدوات صغيرة ----------

def _text(value):
    return " ".join(str(value or "").split())


def _extension(path):
    return os.path.splitext(str(path or ""))[1].lower()


def _read_text(path):
    """بيقرا الملف بترميز معقول: UTF-8، وبعده عربي ويندوز القديم، وبعده UTF-16."""
    try:
        with open(path, "rb") as handle:
            raw = handle.read()
    except OSError as error:
        raise MemoryIOError("تعذر قراءة الملف: %s" % error) from error
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        for encoding in ("utf-16", "utf-16-le", "utf-16-be"):
            try:
                return raw.decode(encoding)
            except UnicodeError:
                continue
    for encoding in ("utf-8-sig", "cp1256", "utf-8"):
        try:
            return raw.decode(encoding)
        except UnicodeError:
            continue
    raise MemoryIOError("ترميز الملف غير معروف؛ احفظه UTF-8 وحاول تاني")


def _is_header(row):
    if not row:
        return False
    words = [_text(cell).casefold() for cell in row]
    return sum(1 for word in words if word in HEADER_WORDS) >= max(1, len(words) // 2)


def _pair(row):
    """أول خليتين غير فاضيتين: (الأصل، الترجمة). أي حاجة زيادة بتتساب."""
    cells = [_text(cell) for cell in row or []]
    cells = [cell for cell in cells if cell]
    if len(cells) < 2:
        return None
    return cells[0], cells[1]


def _dedupe(pairs):
    """بيرجّع القوايم من غير تكرار في الأصل، وبيرجع الأول زي ما هو."""
    seen = set()
    out = []
    for source, target in pairs or []:
        key = _text(source).casefold()
        if not key or not _text(target) or key in seen:
            continue
        seen.add(key)
        out.append((_text(source), _text(target)))
    return out


# ---------- CSV / TSV ----------

def _sniff_delimiter(text, path):
    if _extension(path) == ".tsv":
        return "\t"
    first = ""
    for line in str(text or "").splitlines():
        if line.strip():
            first = line
            break
    counts = {",": first.count(","), ";": first.count(";"), "\t": first.count("\t")}
    best = max(counts, key=lambda key: counts[key])
    return best if counts[best] else ","


def _rows_from_csv(text, path):
    delimiter = _sniff_delimiter(text, path)
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = []
    for row in reader:
        if not rows and _is_header(row):
            continue
        pair = _pair(row)
        if pair:
            rows.append(pair)
    return rows


def _write_csv(path, pairs, delimiter):
    folder = os.path.dirname(os.path.abspath(path))
    if folder and not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    try:
        with open(path, "w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle, delimiter=delimiter)
            writer.writerow(["source", "target"])
            for source, target in pairs:
                writer.writerow([source, target])
    except OSError as error:
        raise MemoryIOError("تعذر كتابة الملف: %s" % error) from error


# ---------- TMX ----------

def _rows_from_tmx(text):
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError as error:
        raise MemoryIOError("ملف TMX غير صالح: %s" % error) from error
    if str(root.tag).lower() != "tmx":
        raise MemoryIOError("الملف مش TMX: الجذر «%s»" % root.tag)
    rows = []
    for unit in root.iter("tu"):
        segments = []
        for variant in unit.iter("tuv"):
            for segment in variant.iter("seg"):
                segments.append(_text("".join(segment.itertext())))
        pair = _pair(segments)
        if pair:
            rows.append(pair)
    return rows


def _write_tmx(path, pairs, source_lang=TMX_UNDETERMINED,
               target_lang=TMX_UNDETERMINED):
    root = ElementTree.Element("tmx", {"version": TMX_VERSION})
    header = ElementTree.SubElement(root, "header", {
        "creationtool": "SubFlow", "creationtoolversion": "4",
        "datatype": "PlainText", "segtype": "sentence",
        "adminlang": "en", "srclang": source_lang or TMX_UNDETERMINED,
        "o-tmf": "SubFlow",
    })
    header.text = "\n"
    body = ElementTree.SubElement(root, "body")
    body.text = "\n"
    for source, target in pairs:
        unit = ElementTree.SubElement(body, "tu")
        for lang, value in ((source_lang, source), (target_lang, target)):
            variant = ElementTree.SubElement(unit, "tuv",
                                             {"{http://www.w3.org/XML/1998/namespace}lang":
                                              lang or TMX_UNDETERMINED})
            segment = ElementTree.SubElement(variant, "seg")
            segment.text = value
    ElementTree.indent(root, space=" ")
    folder = os.path.dirname(os.path.abspath(path))
    if folder and not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write('<?xml version="1.0" encoding="utf-8"?>\n')
            handle.write(ElementTree.tostring(root, encoding="unicode"))
            handle.write("\n")
    except OSError as error:
        raise MemoryIOError("تعذر كتابة الملف: %s" % error) from error


# ---------- الواجهة العامة ----------

def read_pairs(path):
    """بيقرا أزواج (أصل، ترجمة) من CSV أو TSV أو TMX."""
    if not path:
        raise MemoryIOError("مفيش ملف محدد")
    if not os.path.isfile(path):
        raise MemoryIOError("الملف مش موجود: %s" % path)
    text = _read_text(path)
    if _extension(path) == ".tmx":
        return _dedupe(_rows_from_tmx(text))
    return _dedupe(_rows_from_csv(text, path))


def write_pairs(path, pairs, source_lang=TMX_UNDETERMINED,
                target_lang=TMX_UNDETERMINED):
    """بيكتب الأزواج في CSV أو TSV أو TMX حسب امتداد الملف، وبيرجّع العدد."""
    if not path:
        raise MemoryIOError("مفيش ملف محدد")
    clean = _dedupe(pairs)
    extension = _extension(path)
    if extension == ".tmx":
        _write_tmx(path, clean, source_lang, target_lang)
    else:
        _write_csv(path, clean, "\t" if extension == ".tsv" else ",")
    return len(clean)


def read_glossary(path):
    return read_pairs(path)


def write_glossary(path, pairs):
    return write_pairs(path, pairs)


def read_tm(path):
    return read_pairs(path)


def write_tm(path, pairs, source_lang=TMX_UNDETERMINED,
             target_lang=TMX_UNDETERMINED):
    return write_pairs(path, pairs, source_lang, target_lang)


def merge_glossary_text(text, pairs):
    """بيدمج أزواج جديدة في نص القاموس اللي المستخدم شايفه.

    بيرجّع (النص الجديد، عدد اللي اتضاف). الأصل الموجود ما بيتغيّرش: لو الكلمة
    موجودة بالفعل بترجمتها، سطرها بيفضل زي ما هو ومفيش تكرار.
    """
    lines = [line for line in str(text or "").splitlines()]
    known = {}
    for line in lines:
        body = line.strip()
        if not body or body.startswith("#") or "=" not in body:
            continue
        source, _, target = body.partition("=")
        source = _text(source)
        if source and _text(target):
            known.setdefault(source.casefold(), _text(target))
    added = 0
    for source, target in _dedupe(pairs):
        key = source.casefold()
        if key in known:
            continue
        known[key] = target
        lines.append("%s=%s" % (source, target))
        added += 1
    return "\n".join(lines).strip("\n"), added
