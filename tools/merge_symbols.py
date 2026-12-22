# -*- coding: utf-8 -*-
"""بوّابة الرموز بعد الدمج: كل اسم عام في أي أب لازم يكون موجود في النتيجة.

الحكاية اللي الراجل ده اتعمل عشانها: دمج نزّل ملف من main كان فيه القارئ
(`KEY_STATE` و`engine_blocker`)، وضيّع الكاتب (`set_key_state`) اللي كان في
الفرع التاني. الاختبارات اللي مش بتنادي الكاتب عدّت، وبوّابة القدرات شافت
الشاشة سليمة، والنتيجة إن «المفتاح المخزّن ما اتقراش» بقت تتقري «مفيش مفتاح»
من غير أي خطأ. مفيش حاجة في المسار كانت هتقول.

القاعدة هنا: لكل ملف لمسه الدمج في الناحيتين، الأسماء العامة (دوال، أصناف،
ثوابت على مستوى الوحدة، مش اللي بادئة بـ_) اللي كانت في أي أب لازم تكون في
النتيجة، أو الغياب مكتوب في `tools/merge_symbols_allowlist.txt` بسبب.

    python tools/merge_symbols.py --repo . --base origin/main --head HEAD

بيخرج 0 لو مفيش غياب مش مكتوب، و1 لو فيه.

**مين بيشغّلها:** مفيش workflow بيشغّل الأداة دي. هي أداة للمطوّر، بتتشغّل
بالإيد قبل الدمج، واللي بيتشغّل في CI هو `tests/test_merge_symbols.py` اللي
بيقرا ملف الغياب ده: الاختبارات في CI، والبوّابة لأ.

**النطاق:** الدمجات اللي الفرع عملها، يعني `--base..--head`. نقطة البداية
المسجّلة (`--since` أو الملف) بتحجب الدمجات اللي قبلها، ومش بتحل محل
`--base`: لما كانت بتحل محله كان تاريخ main اللي بعد النقطة بيتحسب دمجات
فرع، وفي #143 طلّع ٣٠ غياب منهم ٢٩ من دمجات main نفسها.

**الغياب الموروث:** اسم كان موجود في نقطة تفرّع الناحيتين والناحية اللي جاية
من main شالته قبل الدمج — الدمج نزّل غياب main، ما ضيّعش حاجة. الاسم اللي
الفرع ضافه بعد التفرّع بيتقال دايمًا.

**إثبات ناحية main:** الدمج بيتحكم فيه بس لما نعرف أي أب جاي من main بدليل،
مش بحدس. الدليل حاجة واحدة: الأب على خط الأب الأول للمرجع اللي `--trusted-ref`
بيسميه — يعني main عمله، مش استوعبه بدمج. لو الأب ده هو نفسه اللي `--base`
بيحل له، الحالة بتتسمّى `exact`، وغير كده `chain`. `--trusted-ref` لازم يكون
مرجع (فرع أو مرجع تتبّع)، مش sha عريان: الـsha العريان مش مرجع موثوق،
فالبوّابة بتمتنع. أي دمج من غير أب على الخط بيتسمّى `blind` والبوّابة بتمتنع
عنه، والرسالة بتقول إيه اللي كان هيخليها تحكم.

**`--main-parent` ما بيقررش حاجة:** ليه نتيجتين بس — يوافق الدليل فما
بيغيّرش النتيجة، أو بيترفض. اسم مش أب في الدمج (`not-a-parent`)، أو اسم أب
والدليل بيثبت التاني (`conflict`)، أو اسم أب والدليل مش بيثبت ولا واحد
(`no-proof`). والأبوان الاتنين على الخط رفض (`both-main`) بالعلم ومن غير
العلم: الدليل بيشاور على اتنين، والمنادي ما بيكسرش التعادل.

ده تغيير في العقد: دمج كانت البوّابة بتحكم فيه زمان بقى مرفوض لما ناحية
main فيه مش مثبتة، ومنهم الحالة اللي كانت مقبولة («أب في تاريخ base أحدث»)
لما الأب ده مش على خط الأب الأول. التكلفة دي مكتوبة هنا مش مكتشفة بعدين.

**الاستيراد اسم:** الاسم اللي الوحدة بتستورده بيتحسب اسم بتعرّفه، في الاتجاهين:
اسم اتصدّر بالاستيراد ودمج شاله بيتشاف، واسم اتحفظ بالاستيراد بس مش بيتقال
عنه ضاع. الأسماء اللي بادئة بـ_ مستثناة زي العادة.

**الدمج اللي أكتر من أبوين:** البوّابة بتحكم على دمج بأبوين. الدمج اللي له
أكتر من أبوين بيتسمّى `octopus` وبتمتنع عنه، بدل ما تقرا أول أبوين وتسيب
التالت من غير ما تقول.

**الحد اللي البوّابة دي مش بتقيسه، مكتوب هنا عشان محدش يفترض إنها بتقيسه:**
البوّابة بتقارن أسماء عامة. مش بتشوف نداء على خاصية في صنف اتمسح. مثال من
الشغل نفسه: main شال `DropZone`، والفرع لسه بينادي عليه، فالنتيجة ظهرت
AttributeError وقت التشغيل — مش اسم ضاع في الدمج. الاسم اللي اختفى هو الصنف،
والنداء على `self.zone.something` مش اسم عام في أي أب.

تشوفها؟ نظريًا محتاجة معلومة أنواع: تعرف إن `self.zone` كان `DropZone` وإن
الصنف ده مابقاش موجود. النسخة اللي مش محتاجة أنواع بتزنّ على كل خاصية ديناميكية
في المشروع كله، وده بيخلي البوّابة تُتجاهل. فالحد ده مسجّل، مش مخفي، ومراجعة
الدمج لسه لازم تسأل السؤال التاني: مش «الاسم موجود؟» لكن «اللي بينادي عليه
لسه موجود؟».
"""
import argparse
import ast
import json
import os
import subprocess
import sys

DEFAULT_ALLOWLIST = "tools/merge_symbols_allowlist.txt"
DEFAULT_SINCE = "tools/merge_symbols_since.txt"


def git(repo, *args, check=True):
    # Windows: النص الافتراضي cp1252، وأي حرف عربي في المصدر بيقع في فك
    # الترميز ويرجّع None. المصدر UTF-8، والقراءة لازم تقوله.
    out = subprocess.run(["git", "-C", repo] + list(args), capture_output=True,
                         text=True, encoding="utf-8", errors="replace")
    if check and out.returncode != 0:
        raise SystemExit("git %s failed: %s" % (" ".join(args), out.stderr.strip()))
    return out.stdout


def public_names(source):
    """الأسماء العامة اللي الوحدة بتعرّفها: دوال، أصناف، وثوابت."""
    if not (source or "").strip():
        return set()
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    names = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
    return {name for name in names if not name.startswith("_")}


def imported_names(source):
    """الأسماء اللي الوحدة بتستوردها: مش سطح عام، بس بتحسب في الضياع.

    `public_names` بيعني «الأسماء اللي الوحدة بتعرّفها»، والاستيراد مش تعريف.
    لكن اسم اتصدّر بالاستيراد ودمج شاله لازم يتشاف، فالمجموعة دي بتتقرا في
    فحص الضياع لوحدها، وما بتنضمّش للسطح العام.

    المدعوم: `import a.b` (بيدخل a)، `import a as x` (x)، `from m import a`
    (a)، `from m import a as x` (x). مش مدعوم: `from m import *`، والاسم
    المستعار داخل الاستيراد المتسلسل مش بيتفك.
    """
    if not (source or "").strip():
        return set()
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    names = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name != "*":
                    names.add(alias.asname or alias.name)
    return {name for name in names if not name.startswith("_")}


def module_names(source):
    """كل اسم بيمثل سطح الوحدة في فحص الضياع: اللي بتعرّفه + اللي بتستورده."""
    return public_names(source) | imported_names(source)


def blob(repo, sha, path):
    out = subprocess.run(["git", "-C", repo, "show", "%s:%s" % (sha, path)],
                         capture_output=True, text=True, encoding="utf-8",
                         errors="replace")
    return out.stdout if out.returncode == 0 else ""


def changed_paths(repo, sha, parent):
    out = git(repo, "diff", "--name-only", parent, sha)
    return [line.strip() for line in out.splitlines() if line.strip()]


def merge_base(repo, first, second):
    out = subprocess.run(["git", "-C", repo, "merge-base", first, second],
                         capture_output=True, text=True, encoding="utf-8",
                         errors="replace")
    return out.stdout.strip()


def is_ancestor(repo, sha, ref):
    """هل الكوميت ده جزء من تاريخ `ref`؟ (يعني ناحية الـbase)"""
    if not (sha and ref):
        return False
    return subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor",
                           sha, ref], capture_output=True).returncode == 0


def merge_commits(repo, base, head, since=""):
    """الدمجات اللي الفرع عملها، مش اللي في تاريخ main.

    `base..head` بيستثني كل حاجة main وصلها، فدمجات main نفسها ما بتدخلش.
    `since` بتحجب اللي قبلها، مش بتحل محل `base`.
    """
    out = git(repo, "rev-list", "--merges", "%s..%s" % (base, head))
    merges = [line.strip() for line in out.splitlines() if line.strip()]
    if not since:
        return merges
    return [sha for sha in merges if not is_ancestor(repo, sha, since)]


def resolve_base(repo, base):
    """(المرجع، الـsha) للـbase. مرجع مش sha عريان: المرجع هو الموثوق."""
    ref = git(repo, "rev-parse", "--symbolic-full-name", base, check=False).strip()
    sha = git(repo, "rev-parse", "--verify", "%s^{commit}" % base,
              check=False).strip()
    return (ref or None), (sha or None)


def first_parent_line(repo, ref):
    """الكوميتات اللي main عملها بنفسه: خط الأب الأول للمرجع.

    الكوميت اللي main استوعبه بدمج بيوصل من المرجع برضه، بس مش على الخط ده:
    هو الأب التاني في الدمج اللي دخّل بيه. ده الفرق الحقيقي بين «main عمله»
    و«main دمجه»، ومش موجود في الرسم البياني بغير كده.
    """
    out = git(repo, "rev-list", "--first-parent", ref)
    return [line.strip() for line in out.splitlines() if line.strip()]


def base_side(base_sha, line, parents, main_parent=None):
    """(الأب، الحالة، الأبوان اللي على الخط).

    الحالة واحدة من: `exact` (الأب على خط المرجع وهو نفسه رأس المرجع)،
    `chain` (على الخط، مش الرأس)، `both-main` (الأبوان الاتنين على الخط،
    يعني الدمج مش دمج بين ناحيتين أصلاً — والمنادي ما بيكسرش التعادل ده)،
    `blind` (مفيش أب على الخط)، أو واحدة من حالات الرفض اللي `--main-parent`
    بيعملها: `conflict` (الدليل بيثبت أب والمنادي سمّى التاني)، `no-proof`
    (المنادي سمّى أب والدليل مش بيثبت ولا واحد)، و`not-a-parent` (المنادي
    سمّى كوميت مش أب في الدمج).

    الخط بيتقرا من المرجع الموثوق، مش من الدمج اللي بنحكم عليه. ولما الأبوان
    الاتنين على الخط مفيش ناحية تانية، فالضياع مالوش معنى هناك.
    """
    on_line = [parent for parent in parents if parent in line]
    if len(parents) > 1 and len(on_line) == len(parents):
        # الدليل بيشاور على اتنين ومابيثبتش ولا واحد، والمنادي ما بيكسرش
        # التعادل: نفس الرفض، بالعلم ومن غير العلم.
        return None, "both-main", on_line
    if main_parent and main_parent not in parents:
        return None, "not-a-parent", on_line
    if len(on_line) == 1:
        if main_parent and main_parent != on_line[0]:
            return None, "conflict", on_line
        return on_line[0], ("exact" if on_line[0] == base_sha else "chain"), on_line
    if main_parent:
        return None, "no-proof", on_line
    return None, "blind", on_line


def unattributable(repo, base_sha, trusted_sha, line, head, since="", main_parent=None):
    """الدمجات اللي البوّابة مش قادرة تثبت فيها ناحية main: بتسمّيها وبتمتنع.

    بترجع (kind, sha, parents): `blind` لما مفيش درجة من درجات الإثبات
    تنطبق، و`octopus` لما الدمج له أكتر من أبوين. مفيش حكم على أي واحد فيهم.
    """
    problems = []
    for sha in merge_commits(repo, base_sha, head, since):
        parents = git(repo, "rev-list", "--parents", "-n", "1", sha).split()[1:]
        if len(parents) < 2:
            continue
        if len(parents) > 2:
            problems.append(("octopus", sha, parents, []))
            continue
        side, kind, on_line = base_side(trusted_sha, line, parents, main_parent)
        if side is None:
            problems.append((kind, sha, parents, on_line))
    return problems


def find_losses(repo, base_sha, trusted_sha, line, head, since="", main_parent=None):
    """(module, name, merge sha) لكل اسم عام ضاع في دمج ولسه ضايع في النهاية.

    الاسم اللي ضاع في دمج ورجع بعدين مش غياب: البوّابة بتسأل عن اللي لسه
    ناقص على رأس الفرع، مش عن تاريخ الجروح.

    والاسم اللي كان في نقطة التفرّع والناحية اللي جاية من main شالته قبل
    الدمج مش ضياع: الدمج نزّل غياب main. الاسم اللي الفرع ضافه بعد التفرّع
    مش في نقطة التفرّع، فبيفضل يتقال.
    """
    losses = []
    head_blobs = {}
    for sha in merge_commits(repo, base_sha, head, since):
        parents = git(repo, "rev-list", "--parents", "-n", "1", sha).split()[1:]
        if len(parents) != 2:
            continue
        first, second = parents[0], parents[1]
        fork = merge_base(repo, first, second)
        # ناحية main في الدمج ده: الأب اللي إحنا قادرين نثبته. أي دمج من
        # غير دليل بيتمنع في main() قبل ما نوصل هنا.
        side, _kind, _on_line = base_side(trusted_sha, line, parents, main_parent)
        if side is None:
            continue  # دمج مش مثبت: بيتقال في problems، ومش بيتحكم عليه هنا
        base_sides = [side]
        touched = set(changed_paths(repo, sha, first)) | set(changed_paths(repo, sha, second))
        for path in sorted(touched):
            if not path.endswith(".py"):
                continue
            mine = module_names(blob(repo, first, path))
            theirs = module_names(blob(repo, second, path))
            result = module_names(blob(repo, sha, path))
            if not (mine or theirs):
                continue  # الملف نفسه مش موجود في الناحيتين
            lost = (mine | theirs) - result
            if not lost:
                continue
            before = module_names(blob(repo, fork, path))
            on_base = set()
            for parent, names in ((first, mine), (second, theirs)):
                if parent in base_sides:
                    on_base |= names
            for name in sorted(lost):
                if path not in head_blobs:
                    head_blobs[path] = module_names(blob(repo, head, path))
                if name in head_blobs[path]:
                    continue  # اتشال في الدمج ده ورجع بعدين: مش غياب دلوقتي
                if base_sides and name in before and name not in on_base:
                    continue  # main شاله قبل الدمج: الغياب ده جاي من main
                losses.append((path, name, sha))
    return losses


ALLOWLIST_KEYS = ("module", "name", "scope", "decision", "reason")
ALLOWLIST_DECISIONS = ("dropped", "renamed", "deleted")
ALLOWLIST_SCOPES = ("symbol", "module")


class AllowlistError(Exception):
    """صف في ملف الغياب مش مقروء زي ما هو مكتوب، والرسالة بتقول مساره وسطره.

    الفشل هنا مقصود: قارئ بيسكت على صف مش فاهمه بيسمح بغياب محدش كتب سببه،
    وده بالظبط اللي البوّابة دي موجودة عشانه.
    """


def parse_allowlist(path):
    """صفوف الغياب المتسجّلة: `key: value`، والسطر الفاضي بيقفل الصف.

    الصف اللي مش مقروء بيترفض بمساره وسطره، ومش بيتقرا ناقص:

    - سطر مش فاضي ومش تعليق ومن غير `:`؛
    - مفتاح مش من الخمسة اللي فوق، زي `reasn:` - السبب كان هيضيع في صمت؛
    - مفتاح اتكرر في نفس الصف: ده شكل السطر الفاضي اللي اتشال، لأن كل صف
      بيكتب `module:` مرة، فالصف اللي بعده بيتطبق على اللي قبله؛
    - صف من غير `module:` أو من غير `reason:`، أو `decision:` بره التلاتة؛
    - صف من غير `name:` أو بـ`name:` فاضي: الصف ده صف اسم، والنطاق الأوسع
      بيتكتب `scope: module`، وما بيتستنتجش من غياب الاسم - الغياب ده كان
      بيوّسّع السماح من اسم واحد للوحدة كلها من غير ما حد يكتب حاجة؛
    - `scope: module` مع `name:`، أو `scope:` بره الاتنين، أو `scope:` مكتوب
      وفاضي - السكوت عن السطر هو الافتراضي (صف اسم)، والسطر الفاضي مش سكوت؛
    - `module:` أو `decision:` أو `reason:` مكتوبين وفاضيين: ليهم رسالتهم
      بسطرهم، ومش زي السطر اللي مش موجود؛
    - صف تاني لنفس الوحدة والاسم (أو نفس الوحدة مرتين `scope: module`): قرار
      واحد لكل وحدة واسم، والرسالة بتسمّي سطرين الصفين؛
    - بايت بره UTF-8: الملف بيتقري UTF-8، وBOM واحد في أوله بيتشال، وأي بايت
      تاني بيرفض الملف في نفس المسار - مش traceback من قراءة الملف.

    اللي القارئ ده ما بيشوفهوش، ومكتوب في الملف نفسه: صف اتشال خالص (الغياب
    بيرجع LOST في أول تشغيل بيحكم على الدمج).
    """
    if not os.path.exists(path):
        return []
    entries, block, at, start = [], {}, {}, 0
    try:
        with open(path, "rb") as handle:
            text = handle.read().decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AllowlistError(
            "%s: not valid UTF-8 at byte %d (%s); the file is read as UTF-8, and a "
            "UTF-8 BOM at the start is dropped" % (path, exc.start, exc.reason))
    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped:
            if block:
                entries.append((start, block, at))
                block, at, start = {}, {}, 0
            continue
        if stripped.startswith("#"):
            continue
        if ":" not in stripped:
            raise AllowlistError("%s:%d: expected `key: value`, got %r"
                                 % (path, number, stripped))
        key, value = stripped.split(":", 1)
        key, value = key.strip(), value.strip()
        if key in block:
            raise AllowlistError(
                "%s:%d: `%s:` is already set at line %d of the same entry. An "
                "entry ends at a blank line, so this is a missing blank line: "
                "the entry that starts at line %d was folded into the one before it"
                % (path, number, key, at[key], start))
        if key not in ALLOWLIST_KEYS:
            raise AllowlistError("%s:%d: unknown key `%s:`; an entry's keys are %s"
                                 % (path, number, key, ", ".join(ALLOWLIST_KEYS)))
        if not block:
            start = number
        block[key] = value
        at[key] = number
    if block:
        entries.append((start, block, at))
    out, written = [], {}
    for start, entry, at in entries:
        where = "%s:%d" % (path, start)
        if "module" not in entry:
            raise AllowlistError("%s: the entry has no `module:` line" % where)
        if not entry["module"]:
            raise AllowlistError(
                "%s: `module:` at line %d is empty; the entry names the module the "
                "absence is in" % (where, at["module"]))
        if "reason" not in entry:
            raise AllowlistError("%s: the entry has no `reason:` line" % where)
        if not entry["reason"]:
            raise AllowlistError(
                "%s: `reason:` at line %d is empty; the entry says where the behaviour "
                "lives now, or why it is gone" % (where, at["reason"]))
        if "decision" not in entry:
            raise AllowlistError("%s: the entry has no `decision:` line" % where)
        if not entry["decision"]:
            raise AllowlistError(
                "%s: `decision:` at line %d is empty; it must be one of %s"
                % (where, at["decision"], ", ".join(ALLOWLIST_DECISIONS)))
        if entry["decision"] not in ALLOWLIST_DECISIONS:
            raise AllowlistError("%s: `decision:` must be one of %s, got %r"
                                 % (where, ", ".join(ALLOWLIST_DECISIONS),
                                    entry["decision"]))
        scope = entry.get("scope") or "symbol"
        if "scope" in entry and not entry["scope"]:
            raise AllowlistError(
                "%s: `scope:` at line %d is empty; write `symbol` or `module`, or leave "
                "the line out for a symbol entry" % (where, at["scope"]))
        if scope not in ALLOWLIST_SCOPES:
            raise AllowlistError("%s: `scope:` must be one of %s, got %r"
                                 % (where, ", ".join(ALLOWLIST_SCOPES),
                                    entry.get("scope")))
        if scope == "module":
            if "name" in entry:
                raise AllowlistError(
                    "%s: a `scope: module` entry covers the whole module and names no "
                    "symbol, but `name:` is set at line %d" % (where, at["name"]))
        elif "name" not in entry:
            raise AllowlistError(
                "%s: a symbol entry needs a `name:` line, and this one has none; a "
                "whole-module entry is written as `scope: module`" % where)
        elif not entry["name"]:
            raise AllowlistError(
                "%s: `name:` at line %d is empty; a symbol entry names the symbol it "
                "covers, and a whole-module entry is written as `scope: module`"
                % (where, at["name"]))
        key = (entry["module"], None if scope == "module" else entry["name"])
        if key in written:
            raise AllowlistError(
                "%s: this entry repeats `module: %s` %s, already written at line %d; "
                "one decision per module and symbol"
                % (where, entry["module"],
                   "(whole module)" if scope == "module"
                   else "with `name: %s`" % entry["name"], written[key]))
        written[key] = start
        out.append(entry)
    return out


def allowed(entries, module, name):
    """الغياب المتسجل: صف للاسم ده، أو صف `scope: module` للوحدة كلها.

    صف الوحدة معناه «الوحدة دي اتشالت»: كل اسم فيها ليه نفس السبب، وكتابة سبب
    واحد لكل اسم في ملف محذوف بتعمل مية سطر ماحدش بيقراها. والنطاق ما
    بيتستنتجش من غياب `name:`: الصف من غير `scope: module` صف اسم، والاسم لازم
    يكون مكتوب (القارئ بيرفض غيابه).
    """
    for entry in entries:
        if entry.get("module") != module:
            continue
        if entry.get("scope") == "module":
            return entry
        if entry.get("name") == name:
            return entry
    return None


def since_commit(repo, path):
    """آخر نقطة بدأنا منها: الدمجات اللي قبلها اتقالت قبل كده."""
    if not os.path.exists(path):
        return ""
    for raw in open(path, encoding="utf-8"):
        line = raw.split("#", 1)[0].strip()
        if line:
            return line
    return ""


def result_line(unnamed):
    """سطر النتيجة: أسماء مميزة، دمجات، ووقائع — تلات أرقام مختلفة.

    الوقائع بتتعدّ لكل (ملف، اسم، دمج)، فاسمين في دمج واحد في تلات ملفات
    بيدّوا ٢ و١ و٣. الأرقام التلاتة بتتطبع منفصلة عشان أي تبديل بينهم يبان.
    """
    symbols = sorted({(item["module"], item["name"]) for item in unnamed})
    merges_lost = sorted({item["merge"] for item in unnamed})
    lines = ["result: FAIL - %d symbol(s) lost across %d merge(s), %d occurrence(s), "
             "nothing says why:" % (len(symbols), len(merges_lost), len(unnamed))]
    lines.extend("  %s:%s" % (module, name) for module, name in symbols)
    return "\n".join(lines)


class UsageError(Exception):
    """خطأ في الوسائط: في وضع --json بيتقال كمستند على stdout، وغيره على stderr."""


class Parser(argparse.ArgumentParser):
    """مستخرِج الحجج اللي بيسيب الفشل لمين بيتصل، بدل ما يخرج هو بنفسه.

    الـargparse الافتراضي بيكتب الاستخدام على stderr وبيخرج 2، وده معناه إن
    stdout في وضع --json بيطلع فاضي: قارئ بيفكّ الـJSON ما بيلاقيش مستند
    أصلًا. الفشل هنا بيرجع لمين بيتصل، عشان يطلع مستند بردو.
    """

    def error(self, message):
        raise UsageError(message)


def main(argv=None):
    raw = list(sys.argv[1:] if argv is None else argv)
    # وضع --json بيتعرف من الحجج الخام: خطأ في الحجج بيحصل قبل ما args تتولد.
    wants_json = "--json" in raw
    parser = Parser(description=__doc__)
    parser.add_argument("--repo", default=".")
    parser.add_argument("--base", default="origin/main")
    parser.add_argument("--trusted-ref", default="origin/main",
                        help="the ref that identifies main; its first-parent line is what "
                             "proves which parent is main's side")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--allowlist", default=None)
    parser.add_argument("--since", default=None,
                        help="check merges after this commit only (default: the file below)")
    parser.add_argument("--since-file", default=None)
    parser.add_argument("--main-parent", default=None,
                        help="the merge's main-side parent; it never decides anything: it is "
                             "either refused, or it agrees with the proof and changes nothing")
    parser.add_argument("--json", action="store_true")
    try:
        args = parser.parse_args(raw)
    except UsageError as exc:
        message = str(exc)
        if wants_json:
            print(json.dumps({"ok": False, "reason": "usage", "message": message},
                             ensure_ascii=False))
        else:
            parser.print_usage(sys.stderr)
            print("error: %s" % message, file=sys.stderr)
        return 2

    # وضع --json: stdout فيه مستند واحد بس، وكل كلام إنساني بيروح stderr.
    human = sys.stderr if args.json else sys.stdout

    def say(text):
        print(text, file=human)

    report = {
        "ok": False,
        "reason": None,
        "judged": 0,
        "not_judged": 0,
        "empty_range": False,
        "main_parent": args.main_parent,
        "trusted": None,
        "range": {"base": args.base, "head": args.head, "base_sha": None, "head_sha": None},
        "merges": [],
        "merges_before_watermark": [],
        "unnamed": [],
        "named": [],
        "blind": [],
        "both_main": [],
        "octopus": [],
        "conflict": [],
        "no_proof": [],
        "not_a_parent": [],
    }

    def emit():
        if args.json:
            print(json.dumps(report, ensure_ascii=False))

    allowlist = args.allowlist or os.path.join(args.repo, DEFAULT_ALLOWLIST)
    try:
        entries = parse_allowlist(allowlist)
    except AllowlistError as exc:
        # الملف نفسه مش مقروء: ده مش غياب اتسجّل، ومفيش نطاق اتحكم عليه لسه.
        say("result: FAIL - %s" % exc)
        say("the allowlist is read as entries of `key: value` separated by blank "
            "lines; a file that does not read that way is refused rather than read "
            "as a decision nobody wrote")
        report["reason"] = "allowlist_malformed"
        report["allowlist_problem"] = str(exc)
        emit()
        return 1
    since = args.since or since_commit(args.repo, args.since_file or
                                       os.path.join(args.repo, DEFAULT_SINCE))
    if since and subprocess.run(["git", "-C", args.repo, "cat-file", "-e", since],
                                capture_output=True).returncode != 0:
        # مفيش نقطة بداية في المستودع ده: استنساخ سطحي، مثلًا. السكوت هنا
        # معناه إن البوّابة بتعدّي لأن معاها صفر دمجات، وده أسوأ من الفشل.
        say("result: FAIL - the watermark commit %s is not in this clone, so there are "
            "no merges to check. Fetch the history (fetch-depth: 0) rather than "
            "letting the gate pass on an empty range." % since)
        report["reason"] = "watermark_not_in_clone"
        emit()
        return 1
    # `--base` هو النطاق، ونقطة البداية بتحجب اللي قبلها بس. لو الـbase
    # نفسه مش في تاريخ نقطة البداية، النطاق اللي كان زمان بيتحسب كان مختلف،
    # وده يتقال بصوت عالي بدل ما يعدي.
    if since and not is_ancestor(args.repo, since, args.base):
        say("warning: the watermark %s is not in the history of --base %s; "
            "the scope is still %s..%s, so nothing on main's side is counted "
            "as a branch merge" % (since[:7], args.base, args.base, args.head))
    # المرجع الموثوق (اللي بيقول مين main) والنطاق (اللي بيتحكم عليه) حاجتين
    # مختلفين: الخط بيتقرا من المرجع، والنطاق بيتحدد بالـbase والـhead.
    trusted_ref, trusted_sha = resolve_base(args.repo, args.trusted_ref)
    report["trusted"] = {"ref": trusted_ref, "sha": trusted_sha}
    if trusted_sha is None:
        say("result: FAIL - --trusted-ref %s does not resolve to a commit in this clone."
            % args.trusted_ref)
        report["reason"] = "trusted_ref_unresolved"
        emit()
        return 1
    if trusted_ref is None:
        # الـsha العريان مش مرجع موثوق. المرجع هو اللي بنقرا منه الخط.
        say("result: FAIL - --trusted-ref %s is a bare commit, not a ref. The main side is "
            "established from a ref this tool can read the history of, so pass a branch "
            "or a remote-tracking ref such as origin/main." % args.trusted_ref)
        report["reason"] = "trusted_ref_not_a_ref"
        emit()
        return 1
    _base_ref, base_sha = resolve_base(args.repo, args.base)
    report["range"]["base_sha"] = base_sha
    if base_sha is None:
        say("result: FAIL - --base %s does not resolve to a commit in this clone."
            % args.base)
        report["reason"] = "base_unresolved"
        emit()
        return 1
    head_sha = git(args.repo, "rev-parse", "--verify", "%s^{commit}" % args.head,
                   check=False).strip()
    report["range"]["head_sha"] = head_sha or None
    if not head_sha:
        say("result: FAIL - --head %s does not resolve to a commit in this clone."
            % args.head)
        report["reason"] = "head_unresolved"
        emit()
        return 1
    # الإعلان بيتحل لـsha زي الأبوان، عشان المقارنة تبقى بين نفس النوع. اللي
    # مش بيتحل بيفضل زي ما هو، والرسالة بتقوله.
    declared = args.main_parent
    if declared:
        declared = (git(args.repo, "rev-parse", "--verify", "%s^{commit}" % declared,
                        check=False).strip() or declared)
    report["main_parent"] = declared
    # المرجع اللي اتسمّى والـsha اللي حل له بيتقالوا في كل تشغيل: القارئ
    # بيشوف أساس الثقة بدل ما ياخده على الإيمان. الأداة بتثبت الناحية
    # بالنسبة للمرجع ده، وما تقدرش تشهد إنه main.
    say("trusted: %s -> %s (the caller supplies this ref; the side is proved relative to "
        "it, and the tool cannot certify that it is main)" % (trusted_ref, trusted_sha[:7]))
    say("range: %s..%s" % (args.base, args.head))
    if base_sha == head_sha:
        say("result: FAIL - --base %s resolves to the audited head itself (%s), so there is "
            "nothing to judge it against." % (args.base, base_sha[:7]))
        report["reason"] = "base_is_the_head"
        emit()
        return 1
    if is_ancestor(args.repo, head_sha, base_sha):
        say("result: FAIL - --base %s (%s) contains the audited head %s, so it is the branch "
            "under review or ahead of it, not the base to judge against."
            % (args.base, base_sha[:7], head_sha[:7]))
        report["reason"] = "base_contains_head"
        emit()
        return 1
    line = first_parent_line(args.repo, trusted_ref)
    problems = unattributable(args.repo, base_sha, trusted_sha, line, args.head, since,
                              declared)
    if problems:
        # مش بنحكم على دمج ما نعرفش فيه مين main: الغياب الموروث كان هيتحسب
        # ضياع، والرقم اللي بيطلع من كده مش رقم.
        blind = [item for item in problems if item[0] == "blind"]
        both_main = [item for item in problems if item[0] == "both-main"]
        octopus = [item for item in problems if item[0] == "octopus"]
        conflict = [item for item in problems if item[0] == "conflict"]
        no_proof = [item for item in problems if item[0] == "no-proof"]
        not_a_parent = [item for item in problems if item[0] == "not-a-parent"]
        report["blind"] = [{"merge": sha, "parents": parents, "reason": "blind"}
                           for _k, sha, parents, _a in blind]
        report["both_main"] = [{"merge": sha, "parents": parents, "qualifying": on_line,
                                "reason": "both_main"}
                               for _k, sha, parents, on_line in both_main]
        report["octopus"] = [{"merge": sha, "parents": parents, "reason": "octopus"}
                             for _k, sha, parents, _a in octopus]
        report["conflict"] = [{"merge": sha, "proved": on_line[0], "declared": declared,
                               "reason": "conflict"}
                              for _k, sha, parents, on_line in conflict]
        report["no_proof"] = [{"merge": sha, "parents": parents, "declared": declared,
                               "reason": "no_proof"}
                              for _k, sha, parents, _a in no_proof]
        report["not_a_parent"] = [{"merge": sha, "parents": parents, "declared": declared,
                                   "reason": "not_a_parent"}
                                  for _k, sha, parents, _a in not_a_parent]
        for _kind, sha, parents, _amb in blind:
            say("blind %s  (parents %s; neither is %s and neither is on its "
                "first-parent line)" % (sha[:7], " and ".join(p[:7] for p in parents),
                                        trusted_ref))
        for _kind, sha, parents, on_line in both_main:
            say("both-main %s  (parents %s are both on %s's first-parent line, so both "
                "sides of this merge are main and a lost name is meaningless here; the "
                "evidence proves neither, and a declaration does not break the tie)"
                % (sha[:7], " and ".join(p[:7] for p in on_line), trusted_ref))
        for _kind, sha, parents, on_line in conflict:
            say("conflict %s  (%s's first-parent line proves %s as this merge's main "
                "side, but --main-parent names %s; the declaration and the evidence "
                "disagree, so nothing is judged here)"
                % (sha[:7], trusted_ref, on_line[0][:7], (declared or "")[:7]))
        for _kind, sha, parents, _amb in no_proof:
            say("no-proof %s  (parents %s; neither is on %s's first-parent line, and "
                "--main-parent names %s, which is a parent but not on that line: the "
                "graph proves no side here, so nothing is judged)"
                % (sha[:7], " and ".join(p[:7] for p in parents), trusted_ref,
                   (declared or "")[:7]))
        for _kind, sha, parents, _amb in not_a_parent:
            say("not-a-parent %s  (parents %s; --main-parent names %s, which is not a "
                "parent of this merge, so there is no side to declare)"
                % (sha[:7], " and ".join(p[:7] for p in parents), (declared or "")[:7]))
        for _kind, sha, parents, _amb in octopus:
            say("octopus %s  (%d parents: %s; this tool judges two-parent merges only)"
                % (sha[:7], len(parents), " ".join(p[:7] for p in parents)))
        counted = []
        for label, items in (
                ("blind", blind),
                ("with both parents on %s's first-parent line" % trusted_ref, both_main),
                ("with more than two parents", octopus),
                ("where the declaration and the evidence disagree", conflict),
                ("where a declaration was given but the graph proves no side", no_proof),
                ("where --main-parent names a commit that is not a parent", not_a_parent)):
            if items:
                counted.append("%d %s" % (len(items), label))
        say("result: FAIL - %d merge(s) in the range cannot be attributed: %s. "
            "The tool judges a merge when exactly one parent is on %s's "
            "first-parent line. Nothing else is proof, so these are not judged."
            % (len(problems), ", ".join(counted), trusted_ref))
        # مفيش رجوع هنا: الدمج اللي مش مثبت مابيخفيش باقي النطاق. البوّابة
        # بتحكم على اللي تقدر تثبته، وبتفشل في الآخر عشان فيه دمج ماتحكمش.
        say("the rest of the range is still judged; the run fails either way")
        report["reason"] = "unjudged_merges"
    checked = merge_commits(args.repo, base_sha, args.head, since)
    report["merges"] = checked
    if not checked:
        # نطاق مفيهوش دمج مش نطاق نضيف: مفيش حكم اتعمل، وده لازم يتقال بدل
        # ما سطر OK يوحي إن حاجة اتفحصت.
        report["empty_range"] = True
        report["reason"] = "empty_range"
        say("scope: 0 merge(s) in %s..%s; nothing was judged"
            % (args.base, args.head))
        say("result: FAIL - no merge in the range was judged, so nothing was checked")
        emit()
        return 1
    in_range = merge_commits(args.repo, base_sha, args.head)
    report["merges_before_watermark"] = [sha for sha in in_range if sha not in checked]
    judged = len(checked) - len(problems)
    report["judged"] = judged
    report["not_judged"] = len(problems)
    losses = find_losses(args.repo, base_sha, trusted_sha, line, args.head, since,
                         declared)

    unnamed, named = [], []
    for module, name, sha in losses:
        entry = allowed(entries, module, name)
        if entry is None:
            unnamed.append({"module": module, "name": name, "merge": sha})
        else:
            named.append({"module": module, "name": name, "merge": sha,
                          "reason": entry.get("reason", "")})
    report["unnamed"] = unnamed
    report["named"] = named
    report["ok"] = not unnamed and not problems and bool(checked)
    if unnamed:
        report["reason"] = "unnamed_losses"

    if since:
        say("scope: %d of %d merge(s) in %s..%s; %d judged, %d not judged, %d at or "
            "before the watermark %s not checked"
            % (len(checked), len(in_range), args.base, args.head, judged,
               len(problems), len(in_range) - len(checked), since[:7]))
    else:
        say("scope: %d merge(s) in %s..%s; %d judged, %d not judged"
            % (len(checked), args.base, args.head, judged, len(problems)))
    for item in unnamed:
        say("LOST  %s:%s  (merge %s)" % (item["module"], item["name"], item["merge"][:7]))
    for item in named:
        say("named %s:%s  - %s" % (item["module"], item["name"], item["reason"]))
    if unnamed:
        say(result_line(unnamed))
    elif problems:
        say("result: FAIL - %d merge(s) in the range were not judged, so the range was "
            "not fully checked" % len(problems))
    else:
        say("result: OK - every public name a merge parent defined is still there, "
            "or its absence is written down with a reason")
    emit()
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
