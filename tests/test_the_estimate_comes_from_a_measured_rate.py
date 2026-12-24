# -*- coding: utf-8 -*-
"""وقت الدفعة: رقم من معدل اتقاس فعلًا، أو «مش معروف» - مش رقم مخترع.

الرقم القديم كان ١٫٢٥ ساعة لكل ساعة فيديو (و٢ و٣ للموديلات الأكبر): مكتوب
بالإيد. تقرير Serag قاس ٢٩:٣٥ متوقع لتشغيل خلص في ٢٫٥ دقيقة، و٢٦:٣٨ لحلقة
٢١:١٨ - الشخص بيخطط على رقم زي ده، والرقم مش مبني على حاجة.

الاختبار بيدخل من نفس المكان اللي الشخص بيشوف منه الرقم: سطر ملخص الدفعة
تحت الطابور، والدالة اللي بتغذّيه. والاتنين اللي القرار بيطلبهم بيتحققوا:
مفيش رقم قبل القياس (بدل رقم مخترع)، والرقم بعد القياس جاي من المعدل المقاس
بالفعل - ملف ٦٠ ثانية خلص في ٣٠ يخلّي ملف ٦٠٠ ثانية متوقع ٣٠٠، مش ٧٥٠.

الهامش (±١٠٪) مش تسامح مع الغلط: التوقع نفسه حساب من المعدل، والهامش
بيغطي إن المعدل المقاس بيتغيّر من تشغيل لتشغيل بنفس الملف، وإن الحساب
بيقرّب لأربع أرقام. الفرق اللي بيتقاس هنا (٣٠٠ ضد ٧٥٠) أكبر من الهامش
بمرتين ونص، فالاختبار بيفرّق بين الرقم المقاس والرقم المخترع.
"""
import unittest

from test_qt import HAVE_QT, WorkspaceFixture, make_video


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class TheEstimateComesFromAMeasuredRate(WorkspaceFixture, unittest.TestCase):
    def test_there_is_no_number_before_anything_has_been_measured(self):
        """الباب: سطر الملخص اللي الشخص بيقرأه قبل ما يشغّل حاجة."""
        engine, window = self.make(lang="en")
        window.add_paths([make_video(None, "a.mp4")])
        entry = window.batch.files[0]
        entry.duration = 1800.0
        self.assertEqual(window.batch.estimate_from_hours(0.5), 0.0,
                         "the app still invents an estimate it never measured")
        window.batch.changed.emit()
        self.app.processEvents()
        line = window.workspace.queue.summary_line.text()
        self.assertIn("unknown", line.lower(),
                      "the batch summary shows a time it cannot know: %r" % line)
        self.assertNotIn("0:00:00", line,
                         "an empty estimate reads as 'finished': %r" % line)

    def test_the_summary_turns_into_a_time_once_a_rate_is_measured(self):
        """الباب: نفس السطر، بعد ما ملف خلص فعلًا في التشغيل."""
        engine, window = self.make(lang="en")
        window.add_paths([make_video(None, "a.mp4")])
        window.batch.files[0].duration = 600.0
        window.batch.files[0].expected = 0.0
        window.batch.record_rate(60.0, 30.0)
        window.batch.files[0].expected = window.batch.estimate_from_hours(600.0 / 3600.0)
        window.batch.changed.emit()
        self.app.processEvents()
        line = window.workspace.queue.summary_line.text()
        self.assertNotIn("unknown", line.lower(),
                         "the summary still says it cannot know after a measured "
                         "run: %r" % line)

    def test_the_number_after_a_run_comes_from_the_rate_it_measured(self):
        engine, window = self.make(lang="en")
        window.add_paths([make_video(None, "a.mp4")])
        # تشغيل حقيقي قصير: ٦٠ ثانية صوت خلصوا في ٣٠ ثانية شغل
        rate = window.batch.record_rate(60.0, 30.0)
        self.assertAlmostEqual(rate, 2.0, places=3)
        predicted = window.batch.estimate_from_hours(600.0 / 3600.0)
        self.assertAlmostEqual(predicted, 300.0, delta=30.0,
                               msg="a 600s file is not predicted from the measured "
                                   "rate: got %.1fs" % predicted)
        self.assertGreater(abs(predicted - 600.0 * 1.25), 100.0,
                           "the measured prediction is indistinguishable from the "
                           "number that was written by hand (%.1fs)" % predicted)
        # والحلقة الطويلة من التقرير: ٢١:١٨ صوت
        longer = (21 * 60 + 18)
        self.assertAlmostEqual(window.batch.estimate_from_hours(longer / 3600.0),
                               longer / 2.0, delta=longer / 20.0)

    def test_a_finished_file_teaches_the_estimate_its_rate(self):
        """الباب: ملف خلص فعلًا في التشغيل - منه بيتقاس المعدل."""
        engine, window = self.make(lang="en")
        window.add_paths([make_video(None, "a.mp4")])
        entry = window.batch.files[0]
        entry.duration = 120.0
        window._file_started_at = 1000.0
        import time as _time
        real = _time.time
        try:
            _time.time = lambda: 1060.0        # ٦٠ ثانية شغل لـ١٢٠ ثانية صوت
            window._record_measured_rate(entry.path)
        finally:
            _time.time = real
        self.assertAlmostEqual(window.batch.rate(), 2.0, places=3,
                               msg="a completed file did not leave a measured rate")
        self.assertAlmostEqual(window.batch.estimate_from_hours(1.0), 1800.0,
                               delta=60.0)

    def test_a_file_with_no_measured_length_teaches_nothing(self):
        """الحارس: ملف من غير طول (مش مقاس) ماينفعش يبقى معدل."""
        engine, window = self.make(lang="en")
        window.add_paths([make_video(None, "a.mp4")])
        window.batch.files[0].duration = 0.0
        window._file_started_at = 1000.0
        import time as _time
        real = _time.time
        try:
            _time.time = lambda: 1060.0
            window._record_measured_rate(window.batch.files[0].path)
        finally:
            _time.time = real
        self.assertEqual(window.batch.rate(), 0.0,
                         "a file whose length was never measured set a rate")

    def test_an_unknown_engine_and_settings_do_not_borrow_another_rate(self):
        """الحارس: المعدل لمحرك وموديل وجهاز معينين، مش رقم عام."""
        engine, window = self.make(lang="en")
        window.add_paths([make_video(None, "a.mp4")])
        window.batch.record_rate(60.0, 30.0)
        other = dict(window.batch.settings)
        other["quality"] = "large"
        other["device"] = "cuda"
        self.assertEqual(window.batch.estimate_from_hours(1.0, other), 0.0,
                         "a rate measured for one model and device was used for "
                         "another")


if __name__ == "__main__":
    unittest.main(verbosity=2)
