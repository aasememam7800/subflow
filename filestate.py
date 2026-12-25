# -*- coding: utf-8 -*-
"""حالة الملف بعد خط الأنابيب: تم / تم من غير ترجمة / تم من غير حرق /
تم بس راجع آخر الملف / فشل.

المشكلة اللي الملف ده بيقفلها: الخطوات التلقائية بعد التفريغ (ترتيب السطور،
ترجمة، حرق) بتمسك أي خطأ وتكتبه في notes، فالعملية كانت بترجع عادي والملف
بيتحسب ناجح و«تم» حتى لو الترجمة أو الحرق فشلوا فعلاً — يعني المستخدم بيسلّم
فيديو من غير حرق وهو فاكر إنه خلص.

الحالة بتتحسب من نفس الـnotes، وبتتحفظ مع الملف، فالواجهة تقول الحقيقة بدل
ما تسيب الخطأ مدفون في السجل. الملف ده نقي (من غير واجهة ولا محرك) عشان
الحساب ده يتختبر لوحده.
"""

DONE = "done"
DONE_WITHOUT_TRANSLATION = "done_without_translation"
DONE_WITHOUT_BURN = "done_without_burn"
DONE_WITHOUT_TRANSLATION_AND_BURN = "done_without_translation_and_burn"
# التفريغ نفسه مش مضمون: آخر سطر بيخلص قبل نهاية الملف بكتير. الملف اتكتب،
# فهو مش فشل، بس «تم» لوحدها بتوهم المستخدم إن الشغل كامل.
DONE_CHECK_TAIL = "done_check_tail"
NO_SPEECH = "no_speech"
FAILED = "failed"

# رموز الخطوات في notes (نفس AUTO_NOTE_* في المحرك)
NOTE_TRANSLATE = "translate"
# الترجمة اتجرّبت ووقعت في النص - مش زي إنها اتخطّت لأن المحرك أو الموديل مش
# موجود. الاتنين بيسيبوا الملف من غير ترجمة، بس واحد عيب في التشغيل والتاني
# اختيار ناقص، واللي بيقرا التقرير لازم يفرّق بينهم.
NOTE_TRANSLATE_FAILED = "translate_failed"
NOTE_MODEL = "model"
NOTE_BURN = "burn"
# الملف أصلًا باللغة المطلوبة: الترجمة مش محتاجة، مش متخطّية ولا فاشلة.
# الرمز ده بيوصل للواجهة كسبب للصف، ومش بيغيّر الحالة: المخرج فعلًا باللغة
# المطلوبة، فـ«تم» صح هنا و«تم من غير ترجمة» كذب.
NOTE_ALREADY = "already"

ALL = (DONE, DONE_WITHOUT_TRANSLATION, DONE_WITHOUT_BURN,
       DONE_WITHOUT_TRANSLATION_AND_BURN, DONE_CHECK_TAIL, NO_SPEECH, FAILED)
PARTIAL = (DONE_WITHOUT_TRANSLATION, DONE_WITHOUT_BURN,
           DONE_WITHOUT_TRANSLATION_AND_BURN)
REVIEW = (DONE_CHECK_TAIL,)


def state_for(notes=(), failed=False, check_tail=False):
    """الحالة من ملاحظات الخطوات التلقائية، أو فشل صريح في التفريغ نفسه.

    «الموديل مش منزّل» معناها الترجمة اتخطّت، فالحالة «من غير ترجمة».
    «ملف صوت» معناه مفيش حرق أصلاً، فمش عيب: الحالة تفضل «تم».
    """
    if failed:
        return FAILED
    if check_tail:
        # التفريغ مش مضمون: أي خطوة بعده بتبقى على أساس نص ممكن يكون مبتور،
        # فالحالة تقول «راجع آخر الملف» حتى لو الترجمة أو الحرق عدّوا.
        return DONE_CHECK_TAIL
    notes = set(notes or ())
    no_translation = (NOTE_TRANSLATE in notes or NOTE_MODEL in notes
                      or NOTE_TRANSLATE_FAILED in notes)
    no_burn = NOTE_BURN in notes
    if no_translation and no_burn:
        return DONE_WITHOUT_TRANSLATION_AND_BURN
    if no_translation:
        return DONE_WITHOUT_TRANSLATION
    if no_burn:
        return DONE_WITHOUT_BURN
    return DONE


def translation_reason(notes=()):
    """ليه الملف من غير ترجمة: "failed" ولا "skipped" ولا "" (اتترجم أو مش مطلوب).

    الحالة واحدة في الحالتين، والسبب لازم يتفرّق: «الترجمة وقعت» عيب في
    التشغيل، و«الموديل مش موجود» نقص في التجهيز، واللي بيصلّح واحد مش زي
    اللي بيصلّح التاني.
    """
    notes = set(notes or ())
    if NOTE_TRANSLATE_FAILED in notes:
        return "failed"
    if NOTE_TRANSLATE in notes or NOTE_MODEL in notes:
        return "skipped"
    return ""


def is_partial(state):
    return str(state or "") in PARTIAL


def is_review(state):
    """الملف اتكتب بس محتاج مراجعة: التفريغ ممكن يكون ناقص."""
    return str(state or "") in REVIEW


def is_complete(state):
    return str(state or "") == DONE


def summarize(states):
    """عدد الملفات في كل حالة: {"done": 2, "failed": 1, ...} — كل المفاتيح موجودة."""
    counts = dict((state, 0) for state in ALL)
    for state in states or ():
        state = str(state or DONE)
        if state not in counts:
            state = DONE
        counts[state] += 1
    return counts
