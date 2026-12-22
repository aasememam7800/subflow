# -*- coding: utf-8 -*-
"""الخطوة التلقائية في واجهة Tk: لغة مااتعرفتش ما بتترجمش عربي.

`engine.auto_after` ليه اختباره في tests/test_auto_keeps_edits.py؛ ده نفس
العيب في `video_clean.after_transcribe`، وسympتومه أوحش: الملف اللي لغته
مااتعرفتش وهدفه عربي كان بيتخطّى بـ`target != source` من غير أي كلمة
للمستخدم، ولو الهدف أي لغة تانية كان بيتترجم من العربي المتخمّن.
"""
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import video_clean as vc


def write_srt(path, lines):
    with open(path, "w", encoding="utf-8") as handle:
        for position, text in enumerate(lines):
            handle.write("%d\n00:00:%02d,000 --> 00:00:%02d,000\n%s\n\n"
                         % (position + 1, position, position + 1, text))
    return path


class _Detail(object):
    """سطر التفاصيل تحت الشريط: التست بيسجّل اللي كان هيتكتب فيه."""

    def __init__(self, sink):
        self.sink = sink

    def configure(self, text=None):
        self.sink.append(str(text))


class _NoWindow(object):
    """اللي after_transcribe وfinish بيقروا من التطبيق، من غير نافذة Tk."""

    after_transcribe = vc.App.after_transcribe
    current_family = vc.App.current_family
    finish = vc.App.finish

    def __init__(self, settings):
        self.settings = settings
        self.job = {"cancel": threading.Event()}
        self.root = None
        self.statuses = []
        self.panels = []
        self.details = []
        self.detail = _Detail(self.details)
        self.busy = True
        self.cancelled = False
        self.failures = 0
        self._empty_files = 0
        self._transcribed_files = 1

    def ui(self, function):
        """النافذة بتحط الدالة في طابور بيتفضّى على الخيط الرئيسي؛ هنا فورًا."""
        function()

    def set_status(self, text, color=None):
        self.statuses.append(str(text))

    def sync_translate_pair(self, language):
        pass

    def _stop_clock(self):
        pass

    def reset_panel(self, text, color=None):
        self.panels.append(text)

    def maybe_open_output(self):
        pass


class TkUndetectedLanguageTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.out = os.path.join(self.folder, "out")
        os.makedirs(self.out)
        self.srt = write_srt(os.path.join(self.folder, "clip.srt"),
                             ["hello there", "world now"])
        self.logs = []
        patcher = mock.patch.multiple(
            vc, LAST_DETECTED="", OUT_DIR=self.out,
            log=lambda text: self.logs.append(str(text)),
            ui_call=lambda widget, function: function(),
            has_video_stream=lambda path: True,
            beep=lambda *args: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def app(self, **overrides):
        settings = {"auto_flow": True, "auto_burn": False, "language": "auto",
                    "auto_translate_to": "ar", "translate_engine": "google"}
        settings.update(overrides)
        return _NoWindow(settings)

    def test_an_undetected_language_is_not_translated_as_arabic(self):
        app = self.app()
        calls = []

        def fake_rows(*args, **kwargs):
            calls.append(args)
            return []

        with mock.patch.object(vc.translate, "translate_rows", fake_rows):
            returned = app.after_transcribe(os.path.join(self.folder, "clip.mp4"), self.srt)
        # مفيش ترجمة من لغة متخمّنة، والملف اللي بيتسلّم هو التفريغ نفسه
        self.assertEqual(calls, [], "the file was translated from a guessed language")
        self.assertEqual(os.path.abspath(returned), os.path.abspath(self.srt))
        # واللي المستخدم بيشوفه بيقول اللي حصل، مش «تم» وخلاص
        self.assertTrue(any("language of the file was not detected" in text
                            for text in app.statuses),
                        "the user was told nothing: %r" % (app.statuses,))
        self.assertTrue(any("stay as transcribed" in text for text in app.statuses),
                        "the message does not say what happened instead: %r" % (app.statuses,))
        self.assertTrue(any("not detected" in line for line in self.logs), self.logs)

    def test_an_undetected_language_is_not_translated_into_another_language(self):
        """ومع هدف مش عربي، الملف ما بيترجمش من «عربي» متخمّن."""
        app = self.app(auto_translate_to="en")
        calls = []

        def fake_rows(*args, **kwargs):
            calls.append(args)
            return []

        with mock.patch.object(vc.translate, "translate_rows", fake_rows):
            returned = app.after_transcribe(os.path.join(self.folder, "clip.mp4"), self.srt)
        self.assertEqual([(args[1], args[2]) for args in calls], [],
                         "the file was translated from a guessed language")
        self.assertEqual(os.path.abspath(returned), os.path.abspath(self.srt))

    def test_the_run_ends_by_saying_the_translation_was_skipped(self):
        """آخر سطر في التشغيل بيقولها: `finish` كان بيحط «تم» وخلاص."""
        app = self.app()
        app.after_transcribe(os.path.join(self.folder, "clip.mp4"), self.srt)
        app.finish()
        panel = app.panels[-1]
        key = panel[0] if isinstance(panel, tuple) else panel
        self.assertIn("Translation was skipped", key)
        self.assertIn("language of the file was not detected", key)
        self.assertIn(vc.t("The subtitles stay as transcribed and are not translated: "
                           "the language of the file could not be detected."),
                      app.details)

    def test_a_run_without_the_problem_ends_with_the_plain_done_line(self):
        """العلم مش بيتحط من غير سبب: التشغيل العادي لسه بينتهي بـ«تم»."""
        app = self.app(language="en")
        with mock.patch.object(vc.translate, "translate_rows", lambda *a, **k: []):
            app.after_transcribe(os.path.join(self.folder, "clip.mp4"), self.srt)
        app.finish()
        panel = app.panels[-1]
        key = panel[0] if isinstance(panel, tuple) else panel
        self.assertNotIn("Translation was skipped", key)

    def test_a_language_the_user_picked_still_translates(self):
        """الإصلاح ما وقفش الترجمة: اللغة اللي المستخدم حددها لسه بتترجم."""
        app = self.app(language="en")
        calls = []

        def fake_rows(*args, **kwargs):
            calls.append(args)
            return [[0.0, 1.0, "مرحبا"], [1.0, 2.0, "بالعالم"]]

        with mock.patch.object(vc.translate, "translate_rows", fake_rows):
            returned = app.after_transcribe(os.path.join(self.folder, "clip.mp4"), self.srt)
        self.assertEqual([(args[1], args[2]) for args in calls], [("en", "ar")])
        self.assertNotEqual(os.path.abspath(returned), os.path.abspath(self.srt))
        self.assertTrue(os.path.isfile(returned))


if __name__ == "__main__":
    unittest.main()
