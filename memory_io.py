# -*- coding: utf-8 -*-
"""تصدير واستيراد القاموس وذاكرة الترجمة كملفات.

المستخدم بيقدر يكتب قاموسه في خانة نص، لكن ما كانش يقدر يطلّعه منها ولا
يستورد قاموس جاهز، وذاكرة الترجمة كان بيشوف عددها بس ويصفّرها. الملف ده
بيدّي الاتنين مسار ملف: CSV أو TSV للقاموس والذاكرة، وTMX لتبادل الذاكرة
مع أدوات الترجمة التانية.

قواعد ثابتة:
- مفيش أي شبكة ولا محرّك هنا: قراءة وكتابة ملفات نصية بس.
- القراءة متسامحة: UTF-8 (بـBOM أو من غيره)، وUTF-16 (تصدير Excel)،
  وترميز ويندوز القديم عربي (cp1256) أو لاتيني (cp1252) - والاتنين بيتفرّقوا
  بالعدد مش بترتيب المحاولة، لأن نفس البايت بيطلع حرف مختلف في كل واحد.
  سطر العناوين بيتخطى لو موجود.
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
    try:
        return raw.decode("utf-8-sig")
    except UnicodeError:
        pass
    # ملفات ويندوز القديمة: عربي (cp1256) أو لاتيني (cp1252). الاتنين بيفكّوا
    # نفس البايتات لمعاني مختلفة، فبنختار اللي طلعه معقول مش اللي جه الأول.
    try:
        arabic = raw.decode("cp1256")
    except UnicodeError:
        arabic = None
    try:
        latin = raw.decode("cp1252")
    except UnicodeError:
        latin = None
    if arabic is None and latin is None:
        raise MemoryIOError("ترميز الملف غير معروف؛ احفظه UTF-8 وحاول تاني")
    if arabic is None:
        return latin
    if latin is None:
        return arabic
    return _pick_encoding(arabic, latin)


ARABIC_RANGE = (0x0600, 0x06FF)
# علامات بتطلع عربي في cp1256 وهي في الأصل لاتيني في cp1252
LATIN_TELLS = set("\u00c0\u00c1\u00c2\u00c3\u00c4\u00c5\u00c7\u00c8\u00c9\u00ca"
                  "\u00cb\u00cc\u00cd\u00ce\u00cf\u00d1\u00d2\u00d3\u00d4\u00d5"
                  "\u00d6\u00d9\u00da\u00db\u00dc\u00dd\u00e0\u00e1\u00e2\u00e3"
                  "\u00e4\u00e5\u00e7\u00e8\u00e9\u00ea\u00eb\u00ec\u00ed\u00ee"
                  "\u00ef\u00f1\u00f2\u00f3\u00f4\u00f5\u00f6\u00f9\u00fa\u00fb"
                  "\u00fc\u00fd\u20ac\u2018\u2019\u201c\u201d\u2013\u2014")


def _count(text, low, high):
    return sum(1 for ch in text if low <= ord(ch) <= high)


def _pick_encoding(arabic_text, latin_text):
    """أي فك للبايتات هو الصح: عربي ولا لاتيني.

    نفس البايت (0xE1) بيطلع «á» في cp1252 و«ل» في cp1256، فملف إسباني فيه
    حرف مشكول كان بيتقرا عربي. الحكم بالعدد: ملف عربي حقيقي فيه حروف عربية
    كتير، وملف لاتيني فيه حروف لاتينية مشكولة كتير. القليل الغامض يفضل لاتيني،
    لأن الملف العربي دايمًا فيه أكتر من حرفين.
    """
    arabic = _count(arabic_text, ARABIC_RANGE[0], ARABIC_RANGE[1])
    latin = _count(latin_text, 0x00C0, 0x00FF)
    if arabic >= 3 or latin == 0:
        return arabic_text
    return latin_text


# خلية بتبدأ بواحد من الحروف دي Excel وLibreOffice بيعتبروها معادلة وبيشغّلوها
# لما الملف يتفتح - وده بيحصل لواحد استورد ملف من حد تاني وصدّر ذاكرته بعدين.
# بنحط قدامها علامة اقتباس واحدة، والاستيراد بيشيلها، فالملف بيرجع زي ما دخل
# بالظبط و«-ish» و«+ve» بتفضل زي ما هي للمستخدم.
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")
FORMULA_QUOTE = "'"


def _escaped_cell(value):
    """الخلية زي ما تتكتب في CSV/TSV: نص، مش معادلة."""
    text = str(value if value is not None else "")
    if text[:1] in FORMULA_STARTS:
        return FORMULA_QUOTE + text
    if text[:1] == FORMULA_QUOTE and text[1:2] in FORMULA_STARTS:
        # علامة اقتباس أصلية قدام حرف خطر: بنضاعفها عشان ترجع زي ما هي
        return FORMULA_QUOTE + text
    return text


def _unescaped_cell(text):
    """عكس _escaped_cell: بتشيل علامة الاقتباس اللي حطّها التصدير."""
    text = str(text if text is not None else "")
    if text[:1] == FORMULA_QUOTE:
        rest = text[1:]
        if rest[:1] in FORMULA_STARTS:
            return rest
        if rest[:1] == FORMULA_QUOTE and rest[1:2] in FORMULA_STARTS:
            return rest
    return text


def _is_header(row):
    if not row:
        return False
    words = [_text(cell).casefold() for cell in row]
    return sum(1 for word in words if word in HEADER_WORDS) >= max(1, len(words) // 2)


def _pair(row):
    """أول خليتين غير فاضيتين: (الأصل، الترجمة) زي ما مكتوبين بالظبط.

    مش بنلمس المسافات ولا سطر جديد جوه الخلية: الملف بيتبادل مع أدوات تانية،
    وأي تطبيع هنا معناه إن اللي رجع مش اللي اتصدّر. التطبيع للمفتاح بس.
    """
    cells = [str(cell) for cell in (row or []) if str(cell).strip()]
    if len(cells) < 2:
        return None
    return _unescaped_cell(cells[0]), _unescaped_cell(cells[1])


def _dedupe(pairs):
    """بيرجّع القوايم من غير تكرار في الأصل، وبيرجع الأول زي ما هو."""
    seen = set()
    out = []
    for source, target in pairs or []:
        key = _text(source).casefold()
        if not key or not _text(target) or key in seen:
            continue
        seen.add(key)
        out.append((str(source), str(target)))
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
                writer.writerow([_escaped_cell(source), _escaped_cell(target)])
    except OSError as error:
        raise MemoryIOError("تعذر كتابة الملف: %s" % error) from error


# ---------- TMX ----------

XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"


def _lang_of(variant):
    """لغة الـtuv: xml:lang زي الستاندرد، وlang كمان لأن أدوات بتكتبها كده."""
    return str(variant.get(XML_LANG) or variant.get("lang") or "").strip().lower()


def _primary(tag):
    """ar-EG وar واحد عندنا: المقارنة على الجزء الأول."""
    return str(tag or "").split("-")[0].split("_")[0]


def is_unknown_lang(tag):
    """لغة مش معروفة: فاضية، أو und، أو ? اللي tm بيحطها لما الملف ما يقولش.

    «مش معروفة» مش معناها إنها لغتين زي بعض: الملف اللي ما قالش لغته لازم
    يتقبل ويتستنى مراجعة، مش يترفض.
    """
    text = str(tag or "").strip().lower().split("-")[0].split("_")[0]
    return text in ("", "und", "unknown", "auto", "?", "??")


def same_known_language(source, target):
    """نفس اللغة مرتين والاتنين معروفين — ده اللي بيتوقف.

    und/und أو ?/? مش رفض: ده ملف ما قالش لغته، ومكانه المراجعة.
    """
    if is_unknown_lang(source) or is_unknown_lang(target):
        return False
    return _primary(source) == _primary(target)


def _tmx_source_lang(root):
    for header in root.iter("header"):
        value = header.get("srclang") or ""
        if value:
            return str(value).strip().lower()
    return ""


def _tmx_rows_and_langs(text):
    """بيرجّع (الصفوف، لغة الأصل، لغة الهدف) زي ما الملف نفسه بيقولهم."""
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError as error:
        raise MemoryIOError("ملف TMX غير صالح: %s" % error) from error
    if str(root.tag).lower() != "tmx":
        raise MemoryIOError("الملف مش TMX: الجذر «%s»" % root.tag)
    header_source = _tmx_source_lang(root)
    if header_source == "*all*" or is_unknown_lang(header_source):
        header_source = ""
    rows = []
    first_pair = None

    def pair_key(pair):
        return tuple("" if is_unknown_lang(tag) else tag.replace("_", "-")
                     for tag in pair)

    for unit in root.iter("tu"):
        found = []
        for variant in unit.iter("tuv"):
            segment = ""
            for node in variant.iter("seg"):
                segment = _text("".join(node.itertext()))
                break
            if segment:
                found.append((_lang_of(variant), segment))
        if len(found) < 2:
            continue
        if header_source:
            exact = [index for index, (tag, _segment) in enumerate(found)
                     if tag.replace("_", "-") == header_source.replace("_", "-")]
            candidates = exact or [index for index, (tag, _segment) in enumerate(found)
                                   if _primary(tag) == _primary(header_source)]
            if len(candidates) != 1:
                raise MemoryIOError(
                    "ملف TMX: لغة الأصل %s مش محددة بوضوح في كل سطر." % header_source)
            source_index = candidates[0]
            source = found[source_index]
            others = [item for index, item in enumerate(found) if index != source_index]
            target = next((item for item in others if _primary(item[0]) != _primary(source[0])),
                          others[0])
        else:
            source, target = found[:2]
        pair = (source[0], target[0])
        if first_pair is None:
            first_pair = pair
        elif pair_key(pair) != pair_key(first_pair):
            pair_name = lambda tags: "-".join(tag or "?" for tag in tags)
            raise MemoryIOError(
                "ملف TMX فيه أكتر من زوج لغة (%s، %s). افصل كل زوج في ملف لوحده."
                % (pair_name(first_pair), pair_name(pair)))
        rows.append((source[1], target[1]))
    source_lang, target_lang = first_pair or ("", "")
    return rows, source_lang, target_lang


def _rows_from_tmx(text):
    return _tmx_rows_and_langs(text)[0]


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


def read_pairs_with_langs(path):
    """زي read_pairs، ومعاها زوج اللغات اللي الملف نفسه بيقوله.

    TMX بيقول لغته في الهيدر، وCSV/TSV مابيقولوش حاجة - بيرجعوا فاضيين،
    والواجهة بتسأل المستخدم وقت الاستيراد.
    """
    if not path:
        raise MemoryIOError("مفيش ملف محدد")
    if not os.path.isfile(path):
        raise MemoryIOError("الملف مش موجود: %s" % path)
    text = _read_text(path)
    if _extension(path) == ".tmx":
        rows, source, target = _tmx_rows_and_langs(text)
        return _dedupe(rows), source, target
    return _dedupe(_rows_from_csv(text, path)), "", ""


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
        # القاموس سطر لكل مصطلح، فالسطر الجديد جوه المصطلح بيتحوّل مسافة هنا
        # بس - مش في القراءة والكتابة، اللي بتحفظ الملف زي ما هو.
        source = " ".join(str(source).split())
        target = " ".join(str(target).split())
        key = source.casefold()
        if key in known:
            continue
        known[key] = target
        lines.append("%s=%s" % (source, target))
        added += 1
    return "\n".join(lines).strip("\n"), added
