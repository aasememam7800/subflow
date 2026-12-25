# -*- coding: utf-8 -*-
"""كليك يمين والنافذة مفتوحة: الملف يوصل الطابور، والنافذة تيجي قدام المستخدم.

العيب اللي الاختبارات دي بتمسكه: النسخة اللي ماسكة الجلسة كانت بتاخد الملف
وتسيب نافذتها مخفية في شريط النظام أو مصغّرة، فالمستخدم ضغط كليك يمين وشاف
سطح المكتب. والنسخة اللي جاية من الضغطة ما كانتش بتبعت للمالك حق المقدمة،
فـSetForegroundWindow عنده بيفشل بصمت والنافذة تفضل ورا باقي النوافذ.

الاختبارات دي بتشتغل على نافذة حقيقية، واللفة الكاملة (بورت القفل ← الطابور ←
النافذة) بتشتغل على بورت مؤقت في المجلد المؤقت، زي tests/test_lock.py.
"""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, HERE)

import tkstub  # noqa: E402

tkstub.install()

try:
    from PySide6 import QtCore, QtWidgets
    HAVE_QT = True
except Exception:                                     # pragma: no cover
    HAVE_QT = False

import engine  # noqa: E402
import test_qt  # noqa: E402
import video_clean  # noqa: E402


def drain_handoffs():
    """بيفضي طابور التسليم اللي في المحرك.

    OPEN_PATHS موديول واحد مش لكل اختبار: اختبار بيسلّم ملف ومش بياخده بيسيبه
    للاختبار اللي بعده، والنتيجة ملفين بنفس الاسم في الطابور. الفضيان في
    setUp وفي التنظيف بيشيل السبب من أصله، مش الحالة اللي بان منها.
    """
    try:
        video_clean.take_open_paths()
    except Exception:
        pass


def cue_file(folder, name="lines.srt"):
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("1\n00:00:00,000 --> 00:00:01,000\nhello\n\n"
                     "2\n00:00:02,000 --> 00:00:03,000\nworld\n")
    return path


@unittest.skipUnless(HAVE_QT, "needs PySide6")
class _WindowTest(unittest.TestCase):
    """أساس مشترك لكل class في الملف ده بيفتح نافذة حقيقية.

    حاجتين بيتكرروا مع كل نافذة، ومكانهم هنا مرة واحدة عشان class جديد ما
    يعيدش العيب: النافذة بتجاوب على إغلاقها بنفسها (الإغلاق وفيه شغل بيفتح
    تأكيد خروج حقيقي، ومحدش بيقدر يجاوبه على مشغّل بلا شاشة)، وأي مودال
    بيتفتح في الاختبار بيفشل بالاسم بدل ما يعلّق.
    """

    @classmethod
    def setUpClass(cls):
        import i18n
        from subflow_qt import theme
        cls.i18n, cls.theme = i18n, theme
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    # كل مودال الملف ده ممكن يوصله: صناديق الرسائل، وحوارات الملفات اللي
    # النافذة بتفتحها (فتح، حفظ، فولدر)، وحوار نص القالب، وexec على أي حوار
    # مبني (نافذة الإعدادات والسجل بيفتحوا كده). QMenu.exec مش هنا: قياس
    # على الشجرة دي بيّن إن باتش على الكلاس بيتعدّى واللوب الحقيقي بيشتغل،
    # فالقايمة بتتقفل على النسخة نفسها في guard_menu. كلهم على مشغّل بلا شاشة
    # بيستنوا للأبد، وكلهم بيبانوا في السجل بنفس الشكل: وقفة بعد نقطة.
    MODAL_CALLS = (
        ("QMessageBox", "question"), ("QMessageBox", "warning"),
        ("QMessageBox", "information"), ("QMessageBox", "critical"),
        ("QFileDialog", "getOpenFileName"), ("QFileDialog", "getOpenFileNames"),
        ("QFileDialog", "getSaveFileName"), ("QFileDialog", "getExistingDirectory"),
        ("QInputDialog", "getText"), ("QDialog", "exec"),
    )

    def setUp(self):
        self.i18n.set_language("en")
        self.modals = []
        self.real_modals = {}
        for owner_name, attr in self.MODAL_CALLS:
            owner = getattr(QtWidgets, owner_name)
            real = getattr(owner, attr)
            self.real_modals[(owner_name, attr)] = real
            setattr(owner, attr, self._modal(owner_name, attr))
            self.addCleanup(setattr, owner, attr, real)
        # QMenu.exec مش بيتحط على الكلاس: الباتش بيتعدّى واللوب المودال الحقيقي
        # بيشتغل (متقاس). وحارس على النسخة لازم كل مكان يفتكر يناديه، وده مش
        # حارس: _open_menu و open_quality_menu و open_timing_menu بيبنوا
        # القايمة وينادوا عليها في نفس السطر. فبنستبدل الاسم اللي الكود بيدوّر
        # بيه، وكل قايمة بتتبني في التطبيق بتبقى من الصنف ده.
        self.real_menu = QtWidgets.QMenu
        modal = self._modal("QMenu", "exec")

        class _RefusingMenu(self.real_menu):
            refuses = True

            def exec(inner, *args, **kwargs):
                return modal(*args, **kwargs)

        QtWidgets.QMenu = _RefusingMenu
        self.addCleanup(setattr, QtWidgets, "QMenu", self.real_menu)

    def _modal(self, owner_name, attr):
        def opened(*args, **kwargs):
            self.modals.append(("%s.%s" % (owner_name, attr), args[1:2]))
            raise AssertionError(
                "a modal dialog (%s.%s) was opened in a headless test; nothing "
                "can answer it" % (owner_name, attr))
        return staticmethod(opened)

    def make_window(self, resize=None, ask_quit=None):
        from subflow_qt.window import MainWindow
        fake = test_qt.FakeEngine(folder=getattr(self, "home", None))
        values = fake.load_settings()
        values["ui_language"] = "en"
        self.theme.apply(self.app, True, 100)
        window = MainWindow(fake, values)
        if resize:
            window.resize(*resize)
        window.show()
        self.app.processEvents()
        # النافذة بتجاوب على نفسها: من غير كده نافذة لسه بتشتغل وقت التنظيف
        # بتفتح تأكيد خروج حقيقي، ومحدش بيقدر يجاوبه. اللي عايز التأكيد الحقيقي
        # بيمرّره بنفسه بدل ما يشيل الحارس.
        window.ask_quit = (lambda: True) if ask_quit is None else ask_quit
        self.addCleanup(window.close)
        return fake, window

    def make(self):
        return self.make_window()

    def take(self, window, paths, wait=True):
        window.engine.take_open_paths = lambda: list(paths)
        window._take_open_paths()
        self.app.processEvents()
        if wait:
            # الستايل والدفعة بيتغيّروا من خيط العامل: processEvents مرة واحدة
            # مش ضمان إنه خلّص. الانتظار محدود، فلو العامل اتأخر بنعرف بدل
            # ما الاختبار يقرا حالة نص الطريق.
            window.wait_for_thread()

    def hide_to_tray(self, window):
        """نفس حالة closeEvent لما المتابعة شغالة: النافذة بتختفي في الشريط."""
        window._previous_quit_policy = self.app.quitOnLastWindowClosed()
        window._tray_hidden = True
        self.app.setQuitOnLastWindowClosed(False)
        window.hide()
        self.app.processEvents()


@unittest.skipUnless(HAVE_QT, "needs PySide6")
class WindowComesForwardTest(_WindowTest):
    """النسخة اللي ماسكة الجلسة: النافذة بترجع والملف بيتحط في الطابور."""

    def make(self):
        return self.make_window(resize=(1440, 900))

    def test_a_handoff_brings_a_window_hidden_in_the_tray_back(self):
        fake, window = self.make()
        folder = tempfile.mkdtemp()
        clip = test_qt.make_video(folder, "clip.mp4")
        self.hide_to_tray(window)
        self.assertFalse(window.isVisible(), "the window was not hidden for the test")

        self.take(window, [clip])

        self.assertTrue(window.isVisible(), "the window stayed hidden after the hand-off")
        self.assertFalse(window.isMinimized())
        self.assertFalse(window._tray_hidden,
                         "the tray state was left on: closing would hide it again")
        self.assertTrue(self.app.quitOnLastWindowClosed(),
                        "quitting the window would leave the program in the tray")
        self.assertEqual([os.path.basename(clip)],
                         [os.path.basename(entry.path) for entry in window.batch.files])
        self.assertIn("brought forward", "\n".join(fake.logs),
                      "the log does not say the window came forward")

    def test_a_handoff_restores_a_minimized_window(self):
        fake, window = self.make()
        folder = tempfile.mkdtemp()
        clip = test_qt.make_video(folder, "clip.mp4")
        window.showMinimized()
        self.app.processEvents()
        self.assertTrue(window.isMinimized(), "the window was not minimized for the test")

        self.take(window, [clip])

        self.assertFalse(window.isMinimized(), "the window stayed minimized")
        self.assertTrue(window.isVisible())
        self.assertIn("brought forward", "\n".join(fake.logs))

    def test_the_window_logs_the_file_it_took(self):
        """من غير السطر ده، ملف كليك يمين بيضيع من غير أي أثر يتشاف."""
        fake, window = self.make()
        folder = tempfile.mkdtemp()
        clip = test_qt.make_video(folder, "Ben 10 - 1.mp4")

        self.take(window, [clip])

        text = "\n".join(fake.logs)
        self.assertIn("Ben 10 - 1.mp4", text, "the log does not name the file that arrived")
        self.assertIn("handoff", text)

    def test_closing_a_window_that_is_still_working_does_not_ask_anything(self):
        """الإغلاق والنافذة بتشتغل: بيتوقف الشغل، ومفيش تأكيد بيتفتح.

        ده اللي علّق شظية ويندوز ٢٢ دقيقة: النافذة كانت لسه بتشتغل وقت
        التنظيف، فالإغلاق دخل فرع «فيه شغل» وفتح تأكيد خروج مودال على مشغّل
        مفيش قدامه حد. الاختبار بيمسك السبب، مش بيستنى مدة.
        """
        fake, window = self.make()
        folder = tempfile.mkdtemp()
        clip = test_qt.make_video(folder, "slow.mp4")
        fake.behavior["slow.mp4"] = "slow"
        self.take(window, [clip], wait=False)
        # كليك يمين ما بقاش بيبدأ لوحده: الشغل بيبدأ من الزرار، فالاختبار
        # بيدوسه عشان يوصل للحالة اللي بيسأل عنها - نافذة بتشتغل وقت الإغلاق.
        window.start_batch()
        self.assertTrue(window.is_busy(),
                        "the batch was not running, so the close never had to decide")

        window.close()

        self.assertEqual([], self.modals, "closing a busy window opened %r" % (self.modals,))
        # القفل بقى مؤجّل: الضغطة بترجع والشغل بيقف بعدها، فالاختبار بيستنى
        # الإشارة بدل ما يفترض إنها وصلت في السطر اللي بعده. اللي بيمسكه
        # الاختبار زي ما هو: مفيش مودال بيتفتح على مشغّل مفيش قدامه حد.
        self.assertTrue(test_qt.wait_until(self.app, lambda: not window.is_busy(), timeout=15),
                        "the batch kept running after the window closed")

    def test_every_modal_this_file_can_reach_is_guarded(self):
        """الحارس بيغطي القايمة كلها، مش صناديق الرسائل بس.

        حوار ملف مش بيتقفل على مشغّل بلا شاشة، وبيبان في السجل زي تأكيد
        الخروج بالظبط: وقفة بعد نقطة. الاختبار بيمسك القايمة نفسها، فمودال
        جديد بيتضاف للقايمة أو بيتشال منها بيبان هنا.
        """
        # القايمة مكتوبة هنا بالإيد، مش مقروءة من MODAL_CALLS: لو الاتنين من نفس
        # المصدر، مودال بيتشال من الحارس بيختفي من الاختبار بدل ما يحمّره.
        expected = (
            "QMessageBox.question", "QMessageBox.warning",
            "QMessageBox.information", "QMessageBox.critical",
            "QFileDialog.getOpenFileName", "QFileDialog.getOpenFileNames",
            "QFileDialog.getSaveFileName", "QFileDialog.getExistingDirectory",
            "QInputDialog.getText", "QDialog.exec",
        )
        self.assertEqual(sorted(expected),
                         sorted("%s.%s" % pair for pair in self.MODAL_CALLS),
                         "the guard and this test disagree about which modals exist")
        for full in expected:
            owner_name, _, attr = full.partition(".")
            owner = getattr(QtWidgets, owner_name)
            self.assertIsNot(getattr(owner, attr),
                             self.real_modals[(owner_name, attr)],
                             "%s is not guarded: a headless test that reaches it "
                             "would hang" % full)

    def test_a_file_dialog_fails_by_name_instead_of_waiting(self):
        """حوار ملف بيتفشل باسمه، مش بيستنى ٢٥ ثانية أو ٢٢ دقيقة.

        الترتيب مقصود: بنتأكد إن الحارس مركّب قبل ما ننادي، لأن النداء نفسه
        لو الحارس مش موجود بيفتح حوار حقيقي ويعلّق الاختبار — وده بالظبط
        الحالة اللي الاختبار ده موجود عشانها.
        """
        guarded = QtWidgets.QFileDialog.getOpenFileName
        self.assertIsNot(guarded, self.real_modals[("QFileDialog", "getOpenFileName")],
                         "QFileDialog.getOpenFileName is not guarded")
        with self.assertRaises(AssertionError) as caught:
            guarded(None, "pick a file")
        self.assertIn("QFileDialog.getOpenFileName", str(caught.exception))

    def test_a_context_menu_is_refused_by_name(self):
        """قايمة كليك يمين: QMenu.exec بيستنى زيه زي أي حوار، ومش QDialog.

        القايمة اللي في بانل السطور بتتقفل بنفس الطريقة، وده أول حاجة حد
        بيضيفها لملف كليك يمين، فبتتقاس هنا على القايمة الحقيقية.
        """
        _fake, window = self.make()
        lines = window.workspace.lines
        menu = lines.build_menu()
        self.assertTrue(getattr(type(menu), "refuses", False),
                        "the menu built by the lines panel is not the guarded class")
        # المسار الحقيقي: _open_menu بيبني القايمة وينادي exec في نفس السطر،
        # فمفيش نسخة توصل للاختبار عشان يحرسها. الحارس لازم يبقى على الاسم.
        with self.assertRaises(AssertionError) as caught:
            lines._open_menu(QtCore.QPoint(10, 10))
        self.assertIn("QMenu.exec", str(caught.exception))

    def test_a_settings_dialog_is_refused_by_name(self):
        """exec على حوار مبني: النافذة بتفتح الإعدادات، والاختبار بيرفضها بالاسم.

        QDialog.exec مش في قايمة الستاتيك، وده اللي كان ناقص: أي حوار بيتبني
        في التطبيق بيتفتح بـexec، ومفيش قايمة ثابتة تقدر تغطيه.
        """
        self.assertIsNot(QtWidgets.QDialog.exec, self.real_modals[("QDialog", "exec")],
                         "QDialog.exec is not guarded")
        _fake, window = self.make()
        with self.assertRaises(AssertionError) as caught:
            window.build_settings_dialog().exec()
        self.assertIn("QDialog.exec", str(caught.exception))

    def test_a_subtitle_from_the_right_click_reaches_the_editor(self):
        """كليك يمين على ترجمة: بتروح المحرر مش الطابور."""
        _fake, window = self.make()
        folder = tempfile.mkdtemp()
        subtitle = cue_file(folder)

        self.take(window, [subtitle])

        self.assertEqual(os.path.abspath(subtitle), os.path.abspath(window.lineset.path))
        self.assertEqual([], list(window.batch.files))
        self.assertEqual(2, len(window.lineset))


@unittest.skipUnless(HAVE_QT, "needs PySide6")
class HandoffLoopTest(_WindowTest):
    """اللفة كاملة: البورت بياخد الطلب، والطابور بيدّي الملف للنافذة."""

    def setUp(self):
        super().setUp()
        self.home = tempfile.mkdtemp()
        self.saved = (video_clean.LOCK_FILE, video_clean.LOCK_PORTS,
                      video_clean.LOCK_SOCKET, video_clean.RUN_LOG)
        video_clean.LOCK_FILE = os.path.join(self.home, "session.lock")
        base = 54100 + (os.getpid() % 40) * 10
        HandoffLoopTest.offset = getattr(HandoffLoopTest, "offset", 0) + 3
        video_clean.LOCK_PORTS = (base + HandoffLoopTest.offset,
                                  base + HandoffLoopTest.offset + 1,
                                  base + HandoffLoopTest.offset + 2)
        video_clean.LOCK_SOCKET = None
        video_clean.RUN_LOG = os.path.join(self.home, "run.txt")
        self.i18n.set_language("en")
        drain_handoffs()
        self.addCleanup(drain_handoffs)
        self.addCleanup(self._restore)

    def _restore(self):
        sock = video_clean.LOCK_SOCKET
        if sock is not None:
            try:
                sock.close()
            except Exception:
                pass
        (video_clean.LOCK_FILE, video_clean.LOCK_PORTS,
         video_clean.LOCK_SOCKET, video_clean.RUN_LOG) = self.saved

    def listen(self):
        """خدمة القفل زي ما النسخة الشغالة بتعملها بالظبط.

        البورت بيتختار دلوقتي من مدى واسع: بورت من تشغيل سابق لسه في
        TIME_WAIT بيخلي الربط يفشل، والفشل ده مش عيب في اللي بنختبره.
        """
        last = None
        for port in range(video_clean.LOCK_PORTS[0], video_clean.LOCK_PORTS[0] + 200):
            try:
                sock = video_clean._bind_lock(port)
            except OSError as error:
                last = error
                continue
            video_clean.LOCK_PORTS = (port, port + 1, port + 2)
            video_clean.LOCK_SOCKET = sock
            video_clean._answer_probes(sock)
            # صاحب الجلسة بيكتب ملفه قبل ما يخدم القفل: التوكن اللي في الملف هو
            # اللي بيسمح بالتسليم، ومن غيره مفيش نسخة بتاخد مسارات.
            with open(video_clean.LOCK_FILE, "w", encoding="utf-8") as handle:
                handle.write("%d %s %s" % (os.getpid(), "1",
                                           video_clean.session_token()))
            return sock
        raise last or OSError("no free port for the lock service")

    def test_the_foreground_grant_goes_to_the_copy_that_took_the_file(self):
        """النسخة اللي خدت الملف هي اللي محتاجة حق المقدمة، مش أي نسخة تانية.

        من غير النداء ده SetForegroundWindow عند المالك بيرجع False بصمت،
        والنافذة تفضل ورا باقي النوافذ والملف في الطابور.
        """
        self.listen()
        granted = []
        real = video_clean._allow_foreground
        video_clean._allow_foreground = lambda pid: granted.append(pid) or True
        self.addCleanup(lambda: setattr(video_clean, "_allow_foreground", real))
        folder = tempfile.mkdtemp()
        clip = test_qt.make_video(folder, "clip.mp4")

        self.assertTrue(engine.open_in_running_copy([clip]))

        self.assertEqual([os.getpid()], granted,
                         "the copy that took the file was not given the foreground")

    def test_nobody_taking_the_file_grants_nothing(self):
        granted = []
        real = video_clean._allow_foreground
        video_clean._allow_foreground = lambda pid: granted.append(pid) or True
        self.addCleanup(lambda: setattr(video_clean, "_allow_foreground", real))
        folder = tempfile.mkdtemp()
        clip = test_qt.make_video(folder, "clip.mp4")

        self.assertFalse(engine.open_in_running_copy([clip], wait=0))

        self.assertEqual([], granted, "a grant was sent to nobody")

    def test_the_file_goes_from_the_lock_port_to_the_queue(self):
        fake, window = self.make()
        self.listen()
        folder = tempfile.mkdtemp()
        clip = test_qt.make_video(folder, "clip.mp4")

        handed = engine.open_in_running_copy([clip])
        self.assertTrue(handed, "the running copy did not take the file")

        # نفس ما النافذة بتعمله كل ٣٠٠ مللي
        window.engine.take_open_paths = video_clean.take_open_paths
        window._take_open_paths()
        self.app.processEvents()

        self.assertEqual([os.path.basename(clip)],
                         [os.path.basename(entry.path) for entry in window.batch.files],
                         "the file never reached the queue of the copy that took it")
        self.assertTrue(window.isVisible())
        self.assertIn("took 1 file(s) from the running-copy handoff", "\n".join(fake.logs))


@unittest.skipUnless(HAVE_QT, "needs PySide6")
class SecondLaunchTest(unittest.TestCase):
    """نسخة تانية اتبدأت من كليك يمين والبرنامج مفتوح: الملف بيوصل، ومفيش رسالة.

    دي الحالة اللي كان فيها حوار «البرنامج مفتوح بالفعل» بيعطّل كليك يمين:
    المستخدم بيضغط على الملف، وبيشوف رسالة، والملف ما بيوصلش حاجة.
    """

    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.saved = (video_clean.LOCK_FILE, video_clean.LOCK_PORTS,
                      video_clean.LOCK_SOCKET, video_clean.RUN_LOG,
                      video_clean.LOGS_DIR)
        video_clean.LOCK_FILE = os.path.join(self.home, "session.lock")
        base = 54300 + (os.getpid() % 40) * 10
        SecondLaunchTest.offset = getattr(SecondLaunchTest, "offset", 0) + 3
        video_clean.LOCK_PORTS = (base + SecondLaunchTest.offset,
                                  base + SecondLaunchTest.offset + 1,
                                  base + SecondLaunchTest.offset + 2)
        video_clean.LOCK_SOCKET = None
        video_clean.LOGS_DIR = os.path.join(self.home, "logs")
        video_clean.RUN_LOG = ""
        drain_handoffs()
        self.addCleanup(drain_handoffs)
        self.addCleanup(self._restore)

    def _restore(self):
        sock = video_clean.LOCK_SOCKET
        if sock is not None:
            try:
                sock.close()
            except Exception:
                pass
        (video_clean.LOCK_FILE, video_clean.LOCK_PORTS, video_clean.LOCK_SOCKET,
         video_clean.RUN_LOG, video_clean.LOGS_DIR) = self.saved

    def listen(self):
        last = None
        for port in range(video_clean.LOCK_PORTS[0], video_clean.LOCK_PORTS[0] + 200):
            try:
                sock = video_clean._bind_lock(port)
            except OSError as error:
                last = error
                continue
            video_clean.LOCK_PORTS = (port, port + 1, port + 2)
            video_clean.LOCK_SOCKET = sock
            video_clean._answer_probes(sock)
            # صاحب الجلسة بيكتب ملفه قبل ما يخدم القفل: التوكن اللي في الملف هو
            # اللي بيسمح بالتسليم، ومن غيره مفيش نسخة بتاخد مسارات.
            with open(video_clean.LOCK_FILE, "w", encoding="utf-8") as handle:
                handle.write("%d %s %s" % (os.getpid(), "1",
                                           video_clean.session_token()))
            return sock
        raise last or OSError("no free port for the lock service")

    def log_text(self):
        with open(engine.run_log_path(), encoding="utf-8") as handle:
            return handle.read()

    def stop_after_the_handoff(self):
        """نسخة تانية عدّت التسليم: بنوقفها هنا بدل ما تبني نافذة في الاختبار.

        من غير الحاجز ده، غياب التسليم بيسيب الاختبار يبني نافذة حقيقية ويعلّق،
        والفشل بيبقى «وقت» مش «سبب».
        """
        def refuse():
            raise AssertionError("the second copy went on to open its own window")

        real = engine.load_settings
        engine.load_settings = refuse
        self.addCleanup(lambda: setattr(engine, "load_settings", real))

    def test_a_right_click_while_the_app_is_open_hands_over_and_says_nothing(self):
        import subflow_qt_main
        self.listen()
        self.stop_after_the_handoff()
        folder = tempfile.mkdtemp()
        clip = test_qt.make_video(folder, "Ben 10 - 1.mp4")
        shown = []
        real_box = QtWidgets.QMessageBox.information
        QtWidgets.QMessageBox.information = \
            staticmethod(lambda *a, **k: shown.append(a[1:] and a[-1] or ""))
        self.addCleanup(lambda: setattr(QtWidgets.QMessageBox, "information", real_box))
        real_argv, real_hook = sys.argv, sys.excepthook
        sys.argv = ["SubFlow4.exe", "--open-paths", clip]
        self.addCleanup(lambda: setattr(sys, "argv", real_argv))
        self.addCleanup(lambda: setattr(sys, "excepthook", real_hook))

        code = subflow_qt_main.main()

        self.assertEqual(0, code)
        self.assertEqual([], shown, "the second copy showed a dialog and broke the hand-off")
        self.assertTrue(video_clean.take_open_paths(),
                        "the running copy never received the file")
        text = self.log_text()
        self.assertIn("Ben 10 - 1.mp4", text, "the log does not name the right-clicked file")
        self.assertIn("argv", text, "the launch line does not carry the arguments")

    def test_a_launch_that_hands_a_file_over_keeps_the_path_out_of_the_log(self):
        import subflow_qt_main
        self.listen()
        self.stop_after_the_handoff()
        folder = tempfile.mkdtemp()
        clip = test_qt.make_video(folder, "clip.mp4")
        real_argv, real_hook = sys.argv, sys.excepthook
        sys.argv = ["SubFlow4.exe", "--open-paths", clip]
        self.addCleanup(lambda: setattr(sys, "argv", real_argv))
        self.addCleanup(lambda: setattr(sys, "excepthook", real_hook))
        real_box = QtWidgets.QMessageBox.information
        QtWidgets.QMessageBox.information = staticmethod(lambda *a, **k: None)
        self.addCleanup(lambda: setattr(QtWidgets.QMessageBox, "information", real_box))

        subflow_qt_main.main()

        text = self.log_text()
        self.assertNotIn(folder, text, "the log carries the user's folder path")


if __name__ == "__main__":
    unittest.main()
