# -*- coding: utf-8 -*-
"""بوابة «السطر رجع غير مترجم»: نصوص حقيقية من FLORES-200 devtest، en→ar.

البيانات تحت مش أمثلة مصنوعة: هي مخرجات أرجوس الحقيقية على كل عاشر سطر من
devtest (الفهارس 0، 10، ...، 990)، اتشغلت بنفس مسار البرنامج
(translate.translate_texts مع حزم /tmp/models). أرجوس رجّع نص إنجليزي زي ما
هو في 8 سطور، وقريب منه في 3، والباقي ترجمة عربية سليمة.

المقارنة بالسجل في DECISIONS.md: نفس الفهارس الثمانية (20، 40، 150، 210، 230،
350، 540، 770) ونفس الثلاثة القريبة (70، 190، 570).
"""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import translation_qa as qa  # noqa: E402
import translate  # noqa: E402


ARGOS_VERBATIM = [
    (20, 'The movie, featuring Ryan Gosling and Emma Stone, received nominations in all major categories.', 'The movie, featuring Ryan Gosling and Emma Stone, received nominations in all major categories.'),
    (40, 'He was robbed by pirates, attacked in Tibet by a rabid dog, escaped marriage in Nepal and was arrested in India.', 'He was robbed by pirates, attacked in Tibet by a rabid dog, escaped marriage in Nepal and was arrested in India.'),
    (150, 'The medical charity Mangola, Medecines Sans Frontieres and the World Health Organisation say it is the worst outbreak recorded in the country.', 'The medical charity Mangola, Medecines Sans Frontieres and the World Health Organisation say it is the worst outbreak recorded in the country.'),
    (210, 'The patient had been to Nigeria, where some cases of the Ebola virus have occurred.', 'The patient had been to Nigeria, where some cases of the Ebola virus have occurred.'),
    (230, 'The program started at 8:30 p.m. local time (15.00 UTC).', 'The program started at 8:30 p.m. local time (15.00 UTC).'),
    (350, 'The cities of Harappa and Mohenjo-daro had a flush toilet in almost every house, attached to a sophisticated sewage system.', 'The cities of Harappa and Mohenjo-daro had a flush toilet in almost every house, attached to a sophisticated sewage system.'),
    (540, 'The Tibetan Buddhism is based on the teachings of Buddha, but were extended by the mahayana path of love and by a lot of techniques from Indian Yoga.', 'The Tibetan Buddhism is based on the teachings of Buddha, but were extended by the mahayana path of love and by a lot of techniques from Indian Yoga.'),
    (770, 'The harbor was the site of an infamous naval standoff in 1889 when seven ships from Germany, the US, and Britain refused to leave the harbor.', 'The harbor was the site of an infamous naval standoff in 1889 when seven ships from Germany, the US, and Britain refused to leave the harbor.'),
]

ARGOS_NEAR = [
    (70, 'After a week of losses in the midterm election, Bush told an audience about the expansion of trade in Asia.', 'After a week of losses in the Mid election, Bush told an audience about the expansion of trade in Asia.'),
    (190, 'As a result, the performers smoke cannabis joints on stage, and the theatre itself is encouraging the audience to join in.', 'As a result, the performers smoke cannabis joints on stage, and the scene itself is encouraging the audience to join in.'),
    (570, 'The first public reading of the document was by John Nixon in the yard of Independence Hall on July 8.', 'The first public reading of the document was by John Nixon in theyard of Independence Hall on July 8.'),
]

ARGOS_CLEAN = [
    (0, '"We now have 4-month-old mice that are non-diabetic that used to be diabetic," he added.', '"لدينا الآن فئران عمرها 4 أشهر" "التي كانت غير تشخيصيّة والتي كانت مصابة بالسكري" أضافها'),
    (10, 'While one experimental vaccine appears able to reduce Ebola mortality, up until now, no drugs have been clearly demonstrated suitable for treating existing infection.', 'وفي حين يبدو أن أحد اللقاحات التجريبية قادر على الحد من وفيات الإيبولا، حتى الآن، لم يثبت بوضوح أن أي أدوية مناسبة لعلاج العدوى القائمة.'),
    (30, 'Because the dinosaur feathers do not have a well-developed shaft, called a rachis, but do have other features of feathers — barbs and barbules — the researchers inferred the rachis was likely a later evolutionary development that these other features.', 'ونظرا لأن ريش الديناصور ليس له منحدر متطور جيدا، يُدعى راتشيز، ولكن لديه سمات أخرى من الريش - الحانات والثلاجات - فإن الباحثين قد استنتجوا أن الراشات من المحتمل أن تكون تطورا تطوريا فيما بعد وهذه الملامح الأخرى.'),
    (50, 'The Iraq Study Group presented its report at 12.00 GMT today.', 'وقدم الفريق الدراسي العراقي تقريره في الساعة 00/12 من اليوم.'),
    (60, "The number of people present was so large that it was not possible for everybody to gain access to the funeral in St. Peter's Square.", 'عدد الأشخاص الحاضرين كان كبيراً جداً لدرجة أنه لم يكن من الممكن للجميع الوصول إلى الجنازة في ساحة القديس بيتر'),
    (80, 'The tenth named storm of the Atlantic Hurricane season, Subtropical Storm Jerry, formed in the Atlantic Ocean today.', 'العاصفة العاشرة المسماة في موسم الأعاصير المحيط الأطلسي، العاصفة الفرعية جيري، التي تم تشكيلها في المحيط الأطلسي اليوم.'),
    (90, 'Just like the moon exerts a pull on the earth, causing tides, so does the Milky Way exert a force on the Sagittarius galaxy.', 'مثل القمر يُمارسُ a سحب على الأرضِ، يُسبّبُ المدّاتَ، كذلك طريقِ ميلكي يَضْربُ a قوة على مجرةِ ساغيتاريوس.'),
    (100, "In one year's time, an infected person may infect 10 to 15 close contacts.", 'خلال عام واحد، شخص مصاب قد يصيب 10 إلى 15 اتصالاً وثيقاً'),
]


class TheGateFlagsRealUntranslatedOutput(unittest.TestCase):
    """أرجوس على سطور حقيقية: 11 سطرًا فيهم النص الإنجليزي، والباقي ترجمة."""

    def test_every_verbatim_line_is_flagged(self):
        for index, source, target in ARGOS_VERBATIM:
            self.assertEqual(qa.untranslated_reason(source, target, "en", "ar"),
                             "untranslated_copy", "line %d" % index)

    def test_every_near_identical_line_is_flagged(self):
        for index, source, target in ARGOS_NEAR:
            self.assertEqual(qa.untranslated_reason(source, target, "en", "ar"),
                             "untranslated_near", "line %d" % index)

    def test_real_arabic_translations_are_not_flagged(self):
        for index, source, target in ARGOS_CLEAN:
            self.assertEqual(qa.untranslated_reason(source, target, "en", "ar"), "",
                             "line %d was flagged: %r" % (index, target))

    def test_the_flagged_count_is_eleven_of_the_hundred(self):
        flagged = [index for index, source, target in ARGOS_VERBATIM + ARGOS_NEAR
                   if qa.untranslated_reason(source, target, "en", "ar")]
        self.assertEqual(len(flagged), 11)


class TheGateAlsoCatchesShortAndEmpty(unittest.TestCase):
    def test_an_empty_candidate_is_flagged(self):
        self.assertEqual(qa.untranslated_reason("This is a sentence.", "", "en", "ar"),
                         "empty")

    def test_a_suspiciously_short_candidate_is_flagged(self):
        self.assertEqual(qa.untranslated_reason(
            "The committee will publish the full report tomorrow morning.",
            "غدًا", "en", "ar"), "too_short")

    def test_a_legitimately_short_line_is_not_flagged(self):
        # "Yes, sir." → "نعم": تقصير مشروع، مش ترجمة ناقصة
        self.assertEqual(qa.untranslated_reason("Yes, sir.", "نعم", "en", "ar"), "")

    def test_same_script_identity_is_not_flagged(self):
        # نفس الكتابة: الاسم العلم بيفضل زي ما هو، والمطلوب هنا الفاضي والقصر بس
        self.assertEqual(qa.untranslated_reason("New York", "New York", "en", "en"), "")

    def test_same_script_deletion_is_still_flagged(self):
        self.assertEqual(qa.untranslated_reason(
            "The committee will publish the full report tomorrow morning.", "", "en", "en"),
            "empty")

    def test_the_qa_report_counts_a_flagged_line_as_an_error(self):
        rows = [[0.0, 1.0, ARGOS_VERBATIM[0][1]], [1.0, 2.0, ARGOS_CLEAN[0][1]]]
        out = [[0.0, 1.0, ARGOS_VERBATIM[0][2]], [1.0, 2.0, ARGOS_CLEAN[0][2]]]
        report = qa.check_rows(rows, out, src="en", dst="ar")
        self.assertGreaterEqual(report["summary"]["errors"], 1)
        self.assertTrue(report["lines"][0]["quarantine"], report["lines"][0])
        self.assertFalse(report["lines"][1]["quarantine"], report["lines"][1])


class TheChainDoesNotAcceptIt(unittest.TestCase):
    """السلسلة بتجرّب المحرك اللي بعده، ولو الكل فشل بتسلّم السطر معلَّمًا."""

    def _run(self, engines):
        # تلات سطور: واحد بيرجع زي ما هو واتنين ترجمة سليمة، عشان فحص
        # المحرك كوحدة (validate_output) يعدّي، والبوابة هي اللي تحكم على السطر
        rows = [[0.0, 1.0, ARGOS_VERBATIM[0][1]],
                [1.0, 2.0, ARGOS_CLEAN[0][1]],
                [2.0, 3.0, ARGOS_CLEAN[1][1]]]
        original_calls = dict(translate.ENGINE_CALLS)
        original_ready = translate.engine_ready
        original_order = translate.AUTO_ORDER
        qa_out = {}
        try:
            translate.engine_ready = lambda name, *_args: name in engines
            # المحرك بياخد نصوص مش صفوف: اللي رجع نص المصدر بيرجع زي ما هو،
            # وأي سطر تاني بيرجع ترجمة عربية سليمة
            for name, answer in engines.items():
                translate.ENGINE_CALLS[name] = (
                    lambda chunk, context, _answer=answer: [
                        _answer if str(text).strip() == ARGOS_VERBATIM[0][1].strip()
                        else ARGOS_CLEAN[0][2] for text in chunk])
            translate.AUTO_ORDER = tuple(engines)
            result, used, failures = translate.translate_rows_with_fallback(
                "", "en", "ar", rows, engine="auto", qa_out=qa_out)
        finally:
            translate.ENGINE_CALLS.clear()
            translate.ENGINE_CALLS.update(original_calls)
            translate.engine_ready = original_ready
            translate.AUTO_ORDER = original_order
        return result, used, failures, qa_out

    def test_an_untranslated_answer_is_not_accepted_and_the_next_engine_is_tried(self):
        result, used, failures, qa_out = self._run({
            "hymt": ARGOS_VERBATIM[0][1],          # بيرجّع المصدر زي ما هو
            "argos": ARGOS_CLEAN[0][2],            # ترجمة عربية سليمة
        })
        self.assertEqual(used, "argos")
        self.assertEqual(result[0][2], ARGOS_CLEAN[0][2])
        self.assertEqual(len(result), 3)
        self.assertTrue(any("untranslated" in reason for _name, reason in failures), failures)

    def test_when_every_engine_flags_the_line_stays_marked_for_review(self):
        result, used, failures, qa_out = self._run({
            "hymt": ARGOS_VERBATIM[0][1],
            "argos": ARGOS_VERBATIM[0][1],
        })
        self.assertEqual(len(result), 3)
        self.assertTrue(failures)
        self.assertGreaterEqual(qa_out.get("summary", {}).get("errors", 0), 1, qa_out)
        self.assertTrue(qa_out["lines"][0]["quarantine"], qa_out["lines"][0])


if __name__ == "__main__":
    unittest.main()
