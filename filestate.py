# -*- coding: utf-8 -*-
"""حالة الملف بعد خط الأنابيب: تم / تم من غير ترجمة / تم من غير حرق / فشل.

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
FAILED = "failed"

# رموز الخطوات في notes (نفس AUTO_NOTE_* في المحرك)
NOTE_TRANSLATE = "translate"
NOTE_MODEL = "model"
NOTE_BURN = "burn"

ALL = (DONE, DONE_WITHOUT_TRANSLATION, DONE_WITHOUT_BURN,
       DONE_WITHOUT_TRANSLATION_AND_BURN, FAILED)
PARTIAL = (DONE_WITHOUT_TRANSLATION, DONE_WITHOUT_BURN,
           DONE_WITHOUT_TRANSLATION_AND_BURN)


def state_for(notes=(), failed=False):
    """الحالة من ملاحظات الخطوات التلقائية، أو فشل صريح في التفريغ نفسه.

    «الموديل مش منزّل» معناها الترجمة اتخطّت، فالحالة «من غير ترجمة».
    «ملف صوت» معناه مفيش حرق أصلاً، فمش عيب: الحالة تفضل «تم».
    """
    if failed:
        return FAILED
    notes = set(notes or ())
    no_translation = NOTE_TRANSLATE in notes or NOTE_MODEL in notes
    no_burn = NOTE_BURN in notes
    if no_translation and no_burn:
        return DONE_WITHOUT_TRANSLATION_AND_BURN
    if no_translation:
        return DONE_WITHOUT_TRANSLATION
    if no_burn:
        return DONE_WITHOUT_BURN
    return DONE


def is_partial(state):
    return str(state or "") in PARTIAL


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
