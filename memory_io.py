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
  بدليل من جيران البايتات مش بترتيب المحاولة، لأن نفس البايت بيطلع حرف مختلف
  في كل واحد. ولو الملف ما فيهوش دليل، الاستيراد بيترفض بدل ما يخمّن.
  سطر العناوين بيتخطى لو موجود.
- الكتابة UTF-8 بـBOM للملفات المفتوحة (CSV/TSV) عشان Excel على ويندوز
  يعرض العربي صح، وUTF-8 عادي لـTMX زي ما الستاندرد بيطلب.
- الاستيراد بيدمج مش بيستبدل: الأصل اللي موجود ما يتغيّرش، والجديد بس بيتضاف.
"""
import brand
import csv
import io
import os

from atomic_write import atomic_write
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


class EncodingNeeded(MemoryIOError):
    """الملف بيتقرا بترميزين ومفيش دليل يرجّح واحد: المستخدم هو اللي يختار.

    الرفض هنا مش حكم على الملف، هو دعوة لاختيار: الحالة دي بتوصل للواجهة،
    والواجهة بتعرض القراءتين جنب بعض. المسار غير التفاعلي (دفعة، سكربت) ما
    عندوش مين يختار، فبياخد نفس الخطأ بنص بيقول الترميز لازم يتحدد صريحًا.
    """

    def __init__(self, candidates, previews, path=""):
        self.candidates = list(candidates)
        self.previews = dict(previews or {})
        self.path = str(path or "")
        MemoryIOError.__init__(self, self._message())

    def _message(self):
        names = " / ".join(self.candidates)
        try:
            import i18n
            return i18n.t("This file can be read as %s. Choose one, or save it "
                          "as UTF-8.") % names
        except Exception:
            return ("This file can be read as %s. Choose one, or save it as "
                    "UTF-8." % names)


# حدود صريحة بدل ما التطبيق يفضل يحاول لحد ما يتعلّق أو يموت.
MAX_FILE_BYTES = 50 * 1024 * 1024     # أكبر ملف استيراد بنقراه
MAX_ROWS = 100000                     # أكبر عدد أزواج في ملف واحد
MAX_FIELD_BYTES = 1024 * 1024         # أكبر خلية واحدة
SAMPLE_BYTES = 256 * 1024             # عينة بنحكم منها على الترميز


# ---------- أدوات صغيرة ----------

def _text(value):
    return " ".join(str(value or "").split())


def _extension(path):
    return os.path.splitext(str(path or ""))[1].lower()


def _looks_binary(raw):
    """ملف صورة أو مستند متسمّى .csv: بايتات صفر أو حروف تحكم كتير.

    cp1256 بيفكّ أي بايت، فملف JPEG كان بيتستورد مئات مصطلحات زبالة بدل ما
    يترفض. وفايل UTF-16 من غير BOM بيطلع نص فيه NUL، وcsv بيرمي عليه خطأ
    إنجليزي خام على لينكس ويسكت عليه على ويندوز.
    """
    sample = raw[:SAMPLE_BYTES]
    # الصفر على كل البايتات (سكان سريع في C)، والكثافة على العينة بس: ملف
    # UTF-16 من غير BOM أو صورة صفرها في الآخر ما يعدّيش.
    if b"\x00" in raw:
        return True
    controls = sum(1 for byte in sample
                   if byte < 0x09 or 0x0E <= byte < 0x20)
    return controls > max(8, len(sample) // 100)


def _previews(raw, limit=5):
    """أول كام سطر من الملف بكل ترميز، عشان المستخدم يشوف الفرق بنفسه."""
    out = {}
    for candidate in ("cp1252", "cp1256"):
        try:
            text = raw.decode(candidate)
        except UnicodeError:
            continue
        lines = [line for line in text.splitlines() if line.strip()][:limit]
        out[candidate] = [line[:120] for line in lines]
    return out


def _decode_with(raw, encoding, path=""):
    try:
        return raw.decode(encoding)
    except (UnicodeError, LookupError) as error:
        raise MemoryIOError("تعذر فك الملف بترميز %s: %s" % (encoding, error)) from error


def _read_text(path, encoding=None, ask=None):
    """بيقرا الملف بترميز معقول: UTF-16 بـBOM، وبعده UTF-8، وبعده ترميز ويندوز.

    القراءة بحجم محدود (MAX_FILE_BYTES) وبمرة واحدة، والترميز بيتحدد من الملف
    كله مش من عيّنة: العيّنة كانت بتقول ASCII والباقي يتفك غلط في صمت. الفك
    النهائي مرة واحدة - مش ثلاث مرات، اللي كان بيضاعف الذاكرة 15 مرة.
    """
    try:
        # الحجم الأول، بعدين قراءة مرة واحدة بالحجم المضبوط: read(الحد) كان
        # بيحجز 50 ميجا فاضية في الذاكرة قبل ما يقرا حرف.
        size = os.path.getsize(path)
        if size > MAX_FILE_BYTES:
            raise MemoryIOError(
                "الملف أكبر من الحد المسموح (%d ميجا)؛ قسّمه لأجزاء أصغر "
                "واستوردها واحد ورا التاني" % (MAX_FILE_BYTES // (1024 * 1024)))
        with open(path, "rb") as handle:
            raw = handle.read()
    except OSError as error:
        raise MemoryIOError("تعذر قراءة الملف: %s" % error) from error
    if len(raw) > MAX_FILE_BYTES:
        raise MemoryIOError(
            "الملف أكبر من الحد المسموح (%d ميجا)؛ قسّمه لأجزاء أصغر "
            "واستوردها واحد ورا التاني" % (MAX_FILE_BYTES // (1024 * 1024)))
    if encoding:
        return _decode_with(raw, encoding, path)
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        try:
            return raw.decode("utf-16")
        except UnicodeError:
            pass
    # الحارس قبل أي فك، مش بعده: بايتات UTF-16 من غير BOM كلها أقل من 0x80،
    # ففك UTF-8 بينجح ويطلّع نص فيه NUL - والحارس اللي بعد الفك عمره ما
    # بيشتغل. الفحص على البايتات نفسها، على كل الأنظمة.
    if _looks_binary(raw):
        raise MemoryIOError(
            "الملف مش ملف نصي - ممكن يكون صورة أو مستند متسمّي CSV؛ "
            "استورد CSV أو TSV أو TMX")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeError:
        pass
    # ملفات ويندوز القديمة: عربي (cp1256) أو لاتيني (cp1252). الاتنين بيفكّوا
    # نفس البايتات لمعاني مختلفة، فبنختار اللي طلعه معقول مش اللي جه الأول.
    #
    # الحكم على كل البايتات، مش على أول جزء منها: ملف أول 256 كيلو منه ASCII
    # وحروفه المشكولة في الآخر كان الحكم عليه بيتاخد من الأول، فيتفك cp1256
    # والحروف تتشوّه في آخر الملف من غير أي خطأ - «Straße» بقت «Straكe».
    #
    # الفك للفحص اتنين والنتيجة واحدة، لكن كل نص مؤقت بيتحرر قبل اللي بعده،
    # فالذروة تفضل بايتات + نص واحد: المقاس على ملف 20.2 ميجا هو 4.00x
    # بعده و4.05x قبله، يعني مفيش حاجة اتدفعت مقابل التصليح.
    #
    # الأول: مين فيهم بيفك الملف كله فعلًا. cp1256 بيفك أي بايت، فالفك
    # الصارم هو اللي بيفرّق - ولو واحد بس نجح يبقى ده الترميز ومفيش غموض.
    # الرفض قبل كده كان بيحصل لما المرشح اللي اختاره الحكم يفشل، حتى لو
    # المرشح التاني بيفك الملف كله - يعني ملف عربي سليم يترفض.
    strict = []
    for candidate in ("cp1256", "cp1252"):
        try:
            raw.decode(candidate)
        except UnicodeError:
            continue
        strict.append(candidate)
    if len(strict) == 1:
        return raw.decode(strict[0])
    if not strict:
        raise MemoryIOError(
            "ترميز الملف غير معروف؛ الملف مش UTF-8 ولا عربي ولا لاتيني قديم، "
            "فاحفظه UTF-8 وحاول تاني")
    # الاتنين بيفكوا: الحكم البنيوي. لو ما حسمش بنسأل اللي قدام الشاشة -
    # ما بنخمّنش وما بنرفضش. الرفض للمسار اللي مفيهوش مين يختار.
    chosen = _pick_encoding(raw)
    if chosen is not None:
        return raw.decode(chosen)
    previews = _previews(raw)
    if ask is not None:
        chosen = ask(sorted(previews), previews)
        if chosen:
            return _decode_with(raw, chosen, path)
    raise EncodingNeeded(sorted(previews), previews, path)


# البايتات اللي ليها قراءتين حرفيتين مختلفتين: حرف عربي في cp1256 وحرف لاتيني
# في cp1252. اللي برّا القايمة دي (زي 0xA0 اللي بيطلع مسافة في الفكين) مش
# بيفرّق حرف، فمش بيدخل في الحكم ومش بيولّد رفض.
def _ambiguous_bytes():
    values = []
    for byte in range(0x80, 0x100):
        raw = bytes([byte])
        try:
            arabic = raw.decode("cp1256")
            latin = raw.decode("cp1252")
        except UnicodeError:
            continue
        if 0x0600 <= ord(arabic) <= 0x06FF and latin.isalpha() and ord(latin) < 0x0250:
            values.append(byte)
    return bytes(values)


AMBIGUOUS_BYTES = _ambiguous_bytes()
# نسخة من الملف بعلامتين: بايت غامض وحرف ASCII. العدّ على النسخة دي بسرعة C
# ومن غير قايمة ماتشات بحجم الملف.
MIN_EVIDENCE = 2          # أقل دليل يحسم الترميز؛ أقل من كده بيسأل المستخدم
_MARK_ARABIC = 0x01
_MARK_LATIN = 0x02
_AA = bytes([_MARK_ARABIC, _MARK_ARABIC])
_AL = bytes([_MARK_ARABIC, _MARK_LATIN])
_LA = bytes([_MARK_LATIN, _MARK_ARABIC])


def _evidence_table():
    table = bytearray(range(256))
    for byte in AMBIGUOUS_BYTES:
        table[byte] = _MARK_ARABIC
    for code in range(0x41, 0x5B):
        table[code] = _MARK_LATIN
    for code in range(0x61, 0x7B):
        table[code] = _MARK_LATIN
    return bytes(table)


_EVIDENCE_TABLE = _evidence_table()


def _script_evidence(marked):
    """(دليل عربي, دليل لاتيني) من جيران البايتات الغامضة في النسخة المعلّمة.

    العدّ لوحده ما بيفرّقش: كل حرف عربي في cp1256 بيطلع حرف لاتيني مشكول في
    cp1252، فالعدّان بيتحركوا مع بعض على نفس البايتات. اللي بيفرّق هو الجيران:
    الحرف في كلمة عربية جنبه بايت غامض، والحرف المشكول في كلمة لاتينية جنبه
    حرف ASCII.
    """
    arabic = marked.count(_AA)
    latin = marked.count(_AL) + marked.count(_LA)
    return arabic, latin


def _pick_encoding(raw):
    """الترميز الصح للملف كله، أو None لما الملف ما يقولش.

    None مش خطأ: معناها إن الملف بيقبل الفكين وبيقرا معقول في الاتنين، ومفيش
    دليل يرجّح واحد. المستدعي بيرفض الاستيراد بدل ما يخمّن، لأن نص معقول الشكل
    بس غلط أصعب في الاكتشاف من رسالة بتقول احفظه UTF-8.

    الحكم من جيران كل بايت غامض (شوف _script_evidence)، مش من عدد الحروف:
    ملف إسباني زي «España, niño, canción» عدّاد الحروف بيقول عربي، وجيرانه
    بيقولوا لاتيني. ولو مفيش بايت بيقرا حرف مختلف في الفكين (مسافة أو ترقيم
    بس) مفيش نص بيتشوّه، فبنمشي على cp1252 من غير رفض.
    """
    marked = raw.translate(_EVIDENCE_TABLE)
    if bytes([_MARK_ARABIC]) not in marked:
        # مفيش بايت بيقرا حرف مختلف في الفكين: مفيش نص بيتشوّه
        return "cp1252"
    arabic, latin = _script_evidence(marked)
    # الدليل لازم يبقى كافي ومش متساوي: «ÆØ» بايتين ورا بعض بيدّوا دليل عربي
    # واحد، وده مش كفاية لاختيار عربي - بيسأل. و«Straße» الدليل اللاتيني فيها
    # 2 (حرفين ASCII حوالين الحرف المشكول) فبتحسم.
    best = max(arabic, latin)
    if best < MIN_EVIDENCE or arabic == latin:
        return None
    return "cp1256" if arabic > latin else "cp1252"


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
    # حد الخلية في csv إعداد على مستوى العملية كلها، مش على القارئ. بنحطه
    # حوالين الفك وبس وبنرجّع اللي كان، عشان ما نغيّرش سلوك أي قارئ تاني.
    previous_limit = csv.field_size_limit()
    csv.field_size_limit(MAX_FIELD_BYTES)
    try:
        for row in reader:
            if not rows and _is_header(row):
                continue
            pair = _pair(row)
            if pair:
                rows.append(pair)
                if len(rows) > MAX_ROWS:
                    raise MemoryIOError(_too_many_rows(MAX_ROWS))
    except csv.Error as error:
        raise MemoryIOError(
            "الملف مش جدول مقروء (%s)؛ لو خلية واحدة أطول من %d كيلو أو الملف "
            "مش نص، احفظه UTF-8 وحاول تاني"
            % (error, MAX_FIELD_BYTES // 1024)) from error
    finally:
        csv.field_size_limit(previous_limit)
    return rows


def _too_many_rows(limit):
    return ("الملف فيه أكتر من %d زوج؛ قسّمه لأجزاء أصغر واستوردها واحد ورا "
            "التاني" % limit)


def _write_csv(path, pairs, delimiter):
    folder = os.path.dirname(os.path.abspath(path))
    if folder and not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    try:
        with atomic_write(path, encoding="utf-8-sig", newline="") as handle:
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


def _tmx_source_lang(root):
    for header in root.iter("header"):
        value = header.get("srclang") or ""
        if value:
            return str(value).strip().lower()
    return ""


def _rows_from_tmx(text):
    """صفوف (أصل، ترجمة) من TMX: كل وحدة على حدة.

    القاعدة بتتطبق على الوحدة، مش على الملف: ملف واحد ممكن يكون فيه وحدات
    بلغتين ووحدات تانية بلغات مختلفة، وكل وحدة بتتحاسب لوحدها. وحدة بلغتين
    مختلفة بتتقري، ووحدة فيها أكتر من لغتين أو لغتين بنفس الأساس بتترفض.
    """
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError as error:
        raise MemoryIOError("ملف TMX غير صالح: %s" % error) from error
    if str(root.tag).lower() != "tmx":
        raise MemoryIOError("الملف مش TMX: الجذر «%s»" % root.tag)
    source_lang = _tmx_source_lang(root)
    rows = []
    for position, unit in enumerate(root.iter("tu"), 1):
        found = []
        tagged = []
        # tuv الأبناء المباشرين بس: iter كان بينزل جوه الـtu المتداخلة كمان،
        # فملف 330 كيلو بـ4000 tu متداخلة كان بياخد 8.5 ثانية على واجهة واقفة.
        for variant in unit.findall("tuv"):
            segment = ""
            for node in variant.iter("seg"):
                segment = _text("".join(node.itertext()))
                break
            if not segment:
                continue
            tag = _lang_of(variant)
            found.append((tag, segment))
            # لغات مش معروفة: وسم فاضي، أو und، أو *all اللي بتكتبه أدوات
            # كتير. مش لغة، فمش بتدخل في عدّ اللغات.
            if tag and tag != TMX_UNDETERMINED and tag != "*all":
                tagged.append((tag, segment))
        if len(found) < 2:
            continue
        languages = []
        for tag, _segment in tagged:
            primary = _primary(tag)
            if primary not in languages:
                languages.append(primary)
        if len(languages) > 2:
            # وحدة فيها تلات لغات أو أكتر: أي اختيار اتنين هو تخمين بيكتب
            # بيانات غلط في الذاكرة، ومحدش هيعرف إنها غلط بعد كده.
            raise MemoryIOError(
                "الوحدة رقم %d في الملف فيها %d لغات (%s). ملف TMX للاستيراد "
                "لازم يكون فيه لغتين بس: خلّي لغة المصدر ولغة الهدف وامسح "
                "الباقي، أو صدّر الملف تاني بلغتين."
                % (position, len(languages), "، ".join(languages)))
        if len(languages) == 1 and len(tagged) >= 2:
            # لغة أساسية ولهجتها (ar وar-EG) زوج مشروع في TMX، بس المستورد
            # بيرجّع كل variant للغة الأساسية بـ_primary قبل ما يبني الزوج،
            # فالزوج ده مش هيتكوّن أصلًا. الذاكرة نفسها ملهاش بُعد لغة: مفتاحها
            # نص المصدر والمحرك والصيغة ونوع المحتوى، ومفيش عمود لغة في
            # project_memory. فالرفض هنا حكم على نموذج الأزواج في التطبيق مش
            # على الملف: لما المفتاح يتصلّح (P0-2، مفتاح لغة الذاكرة) الفرع ده
            # يتزار تاني.
            raise MemoryIOError(
                "الوحدة رقم %d فيها variantين بنفس اللغة الأساسية (%s). الاستيراد "
                "ده بيختصر كل variant للغته الأساسية قبل ما يبني الزوج، فاللغتين "
                "دول بيبقوا لغة واحدة عنده، ومش قادر يمثّل الزوج ده. الوحدة ما "
                "اتستوردتش، والملف زي ما هو، مفيش حاجة اتشالت منه."
                % (position, "، ".join(item[0] for item in tagged)))
        # لغتين مختلفتين معروفين: srclang هو اللي بيقول مين المصدر. لو بيسمّي
        # لغة مش موجودة، الاختيار بالتاني هيبقى تخمين بيقلب الترجمة في صمت.
        chosen = None
        if len(languages) == 2 and source_lang:
            wanted = _primary(source_lang)
            if wanted in languages:
                sources = [item for item in tagged if _primary(item[0]) == wanted]
                others = [item[1] for item in tagged if _primary(item[0]) != wanted]
                if len(sources) == 1 and others:
                    chosen = (sources[0][1], others[0])
            else:
                raise MemoryIOError(
                    "الوحدة رقم %d فيها اللغتين (%s) والملف بيقول إن المصدر %s، "
                    "وهي مش واحدة منهم. صحّح srclang في هيدر الملف، أو خلّي "
                    "اللغتين في الملف من ضمن اللي الهيدر بيقولها."
                    % (position, "، ".join(languages), source_lang))
        if chosen is None:
            # مفيش srclang، أو مفيش لغتين معروفتين: مفيش دليل على اتجاه
            # الترجمة غير ترتيب الملف.
            #
            # الفرع ده مقصود مش سهو: variants من غير وسم لغة (und، أو وسم
            # فاضي، أو *all) مش دليل على لغتين مختلفتين، فمفيش حاجة تتعد
            # وتترفض - ورفضها كان هيخترع قاعدة الملف مش بيخالفها، وكان كمان
            # هيكسر كتابتنا نفسها لأن write_tm بيكتب und افتراضيًا. الملف اللي
            # بيحمل وسوم حقيقية بيتحاسب على القاعدة كاملة: أكتر من لغتين
            # بيترفض، والاتنين اللي بنفس اللغة بيترفضوا.
            chosen = (found[0][1], found[1][1])
        if len(chosen[0]) > MAX_FIELD_BYTES or len(chosen[1]) > MAX_FIELD_BYTES:
            # نفس حد الخلية اللي في CSV: TMX كان محدود بعدد الأزواج بس،
            # فزوج واحد بنص 40 ميجا كان بيعدّي الحد كله.
            raise MemoryIOError(
                "خلية واحدة في الملف أطول من %d كيلو؛ قسّم الملف"
                % (MAX_FIELD_BYTES // 1024))
        rows.append(chosen)
        if len(rows) > MAX_ROWS:
            raise MemoryIOError(_too_many_rows(MAX_ROWS))
    return rows


def _write_tmx(path, pairs, source_lang=TMX_UNDETERMINED,
               target_lang=TMX_UNDETERMINED):
    root = ElementTree.Element("tmx", {"version": TMX_VERSION})
    header = ElementTree.SubElement(root, "header", {
        "creationtool": brand.say("{product}"), "creationtoolversion": "4",
        "datatype": "PlainText", "segtype": "sentence",
        "adminlang": "en", "srclang": source_lang or TMX_UNDETERMINED,
        "o-tmf": brand.say("{product}"),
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
        with atomic_write(path, encoding="utf-8") as handle:
            handle.write('<?xml version="1.0" encoding="utf-8"?>\n')
            handle.write(ElementTree.tostring(root, encoding="unicode"))
            handle.write("\n")
    except OSError as error:
        raise MemoryIOError("تعذر كتابة الملف: %s" % error) from error


# ---------- الواجهة العامة ----------

def read_pairs(path, encoding=None, ask=None):
    """بيقرا أزواج (أصل، ترجمة) من CSV أو TSV أو TMX.

    encoding: اختيار المستخدم الصريح، وبيتخطى الحكم كله.
    ask: دالة بتتندَه لما الترميز ما يتحسمش، وبتاخد (المرشحين, القراءات) وبترجّع
    الترميز اللي المستخدم اختاره. من غيرها الحالة بترفع EncodingNeeded.
    """
    if not path:
        raise MemoryIOError("مفيش ملف محدد")
    if not os.path.isfile(path):
        raise MemoryIOError("الملف مش موجود: %s" % path)
    text = _read_text(path, encoding, ask)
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


def read_glossary(path, encoding=None, ask=None):
    return read_pairs(path, encoding, ask)


def write_glossary(path, pairs):
    return write_pairs(path, pairs)


def read_tm(path, encoding=None, ask=None):
    return read_pairs(path, encoding, ask)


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
