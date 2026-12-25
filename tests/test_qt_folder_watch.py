"""Folder watch policy and offscreen integration through the real Qt worker."""
import os
import shutil
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from test_qt import FakeEngine, wait_until
from PySide6 import QtWidgets

import i18n
from subflow_qt import folder_watch, theme
from subflow_qt.folder_watch import Fingerprint, History, Inbox, check_input, scan_directory
from subflow_qt.window import MainWindow
from qt_teardown import destroy  # noqa: E402


class FolderWatchPolicyTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.history = History(str(self.root / "history.sqlite3"))
        self.history.initialize()
        self.inbox = Inbox(self.history)

    def observe(self, sample, now):
        self.inbox.observe(sample, now, 5)

    def test_across_scans_arrival_decides_and_within_one_scan_the_name_does(self):
        """جوه الـscan الواحد الترتيب اسمي؛ بين scans الترتيب هو ترتيب الوصول.

        observe() بيرتّب الإضافات بالاسم قبل ما يحطها في pending، فالترتيب جوه
        الـscan محسوم من غير scan_directory. اللي بيحدد الترتيب بين ملفين
        وصلوا في scans مختلفة هو اللي وصل الأول - وده اللي بيخلي اختبار
        بيقارن طابور حقيقي يعتمد على عدد الـscans، مش على سلوك.
        """
        seed = Fingerprint(1, 9, 400, 0)
        zzz = Fingerprint(1, 10, 500, 1)
        aaa = Fingerprint(1, 20, 600, 2)
        self.observe({"seed.mp4": seed}, 0)                      # baseline
        for at in (5, 10, 15, 20):
            self.observe({"seed.mp4": seed, "zzz.mp4": zzz}, at)  # zzz arrives first
        for at in (25, 30, 35, 40, 45, 50):
            self.observe({"seed.mp4": seed, "zzz.mp4": zzz, "aaa.mp4": aaa}, at)
        ready = self.inbox.next_ready()
        self.assertIsNotNone(ready, "nothing became ready to dispatch")
        # zzz وصل الأول، فبيخرج الأول - رغم إن aaa قبله أبجديًا.
        self.assertEqual(ready[0], "zzz.mp4")

    def test_two_files_arriving_in_one_scan_are_ordered_by_name(self):
        """نفس الـscan: الترتيب اسمي، والأبجدي الأول بيخرج الأول."""
        seed = Fingerprint(1, 9, 400, 0)
        zzz = Fingerprint(1, 10, 500, 1)
        aaa = Fingerprint(1, 20, 600, 2)
        self.observe({"seed.mp4": seed}, 0)
        for at in (5, 10, 15, 20):
            self.observe({"seed.mp4": seed, "zzz.mp4": zzz, "aaa.mp4": aaa}, at)
        ready = self.inbox.next_ready()
        self.assertIsNotNone(ready, "nothing became ready to dispatch")
        self.assertEqual(ready[0], "aaa.mp4")

    def test_baseline_and_growth_reset_size_and_mtime(self):
        existing = Fingerprint(1, 10, 500, 1)
        def sample(size, modified):
            return {"old.mp4": existing, "new.MP4": Fingerprint(1, 20, size, modified)}
        self.observe({"old.mp4": existing}, 0)
        with patch.object(folder_watch.sqlite3, "connect", side_effect=AssertionError("idle DB access")):
            self.observe({"old.mp4": existing}, 5)
        for at, size, modified in ((10, 1, 1), (15, 2, 1), (20, 2, 2), (25, 2, 2)):
            self.observe(sample(size, modified), at)
            self.assertIsNone(self.inbox.next_ready())
        self.observe(sample(2, 2), 30)
        self.assertEqual(self.inbox.next_ready()[0], "new.MP4")
        self.assertEqual([row["path"] for row in self.history.recent(10)], ["new.MP4"])
        self.inbox.claim("new.MP4")
        self.observe(sample(4, 3), 35)
        self.assertEqual(len(self.history.recent(10)), 1)  # Changed in place, not a new arrival.
        self.observe({"old.mp4": existing, "new.MP4": Fingerprint(1, 21, 4, 3)}, 40)
        self.assertEqual(len(self.history.recent(10)), 2)  # Identity changed.

    def test_sleep_zero_byte_and_disappearance(self):
        self.observe({}, 0)
        for at in (5, 10, 15):
            self.observe({"empty.mp4": Fingerprint(1, 20, 0, 10)}, at)
            self.assertIsNone(self.inbox.next_ready())
        self.assertEqual(self.history.recent(1)[0]["reason"], "watch_empty_file")
        snapshot = {"empty.mp4": Fingerprint(1, 20, 200, 20)}
        self.observe(snapshot, 20)
        self.observe(snapshot, 25)
        self.observe(snapshot, 120)  # Sleep didn't count as stability.
        self.assertIsNone(self.inbox.next_ready())
        self.observe(snapshot, 125)
        self.assertIsNone(self.inbox.next_ready())
        self.observe(snapshot, 130)
        self.assertIsNotNone(self.inbox.next_ready())
        self.observe({}, 135)
        self.assertIsNone(self.inbox.next_ready())
        self.assertEqual(self.history.recent(1)[0]["state"], "skipped")

    def test_scans_only_top_level_media_and_checks_windows_style_no_inode(self):
        ready = self.root / "episode.MP4"
        ready.write_bytes(b"episode")
        (self.root / "episode.mp4.part").write_bytes(b"copy")
        (self.root / "part-two").mkdir()
        (self.root / "part-two" / "another.mp4").write_bytes(b"other")
        entries = scan_directory(str(self.root), (".mp4",), ())
        self.assertEqual(list(entries), [str(ready)])
        stamp = entries[str(ready)]
        no_inode = Fingerprint(0, 0, stamp.size, stamp.mtime)
        self.assertTrue(check_input(str(ready), no_inode))
        ready.write_bytes(b"extended episode")
        self.assertFalse(check_input(str(ready), no_inode))
        with self.assertRaises(folder_watch.UnsafeFolder):
            scan_directory(str(self.root / "part-two"), (".mp4",), (str(self.root),))

    def test_history_survives_reopen_and_reports_interrupted(self):
        path = str(self.root / "second.sqlite3")
        first = History(path)
        first.initialize()
        with first.transaction() as writer:
            done = writer.add("complete.mp4")
            writer.update(done, "done", output="complete.srt")
            active = writer.add("middle.mp4")
            writer.update(active, "running")
            writer.add("queued.mp4")
        reopened = History(path)
        reopened.initialize()
        rows = reopened.recent(10)
        self.assertEqual([row["state"] for row in rows], ["interrupted", "interrupted", "done"])
        self.assertEqual(rows[-1]["output"], "complete.srt")
        self.assertEqual([row["id"] for row in reopened.recent(10, before=active)], [done])


    def test_history_rollback_and_reads_release_file_handles(self):
        opened = []
        open_db = sqlite3.connect

        def track(*args, **kwargs):
            connection = open_db(*args, **kwargs)
            opened.append(connection)
            return connection

        with patch.object(folder_watch.sqlite3, "connect", side_effect=track):
            with self.assertRaisesRegex(RuntimeError, "abort the transaction"):
                with self.history.transaction() as writer:
                    writer.add("not-committed.mp4")
                    raise RuntimeError("abort the transaction")
            self.assertEqual(self.history.recent(10), [])
            self.assertEqual(self.history.summaries(), (None, None))
        self.assertEqual(len(opened), 3)
        for connection in opened:
            with self.assertRaises(sqlite3.ProgrammingError):
                connection.execute("SELECT 1")
        # All three objects are still alive. In particular, Windows must let
        # us delete the file without relying on garbage collection.
        Path(self.history.path).unlink()


class FolderWatchQtTest(unittest.TestCase):
    """المتابعة مقفولة للمستخدم دلوقتي؛ الاختبارات دي بتفتح القفل لنفسها.

    القفل بيتأكد في tests/test_frozen_features.py: المدخل مش موجود. هنا
    بنختبر السلوك اللي وراه، فلازم الميزة تكون مفتوحة للاختبار نفسه.
    """

    @classmethod
    def setUpClass(cls):
        from subflow_qt import frozen
        frozen.UNLOCKED.add("folder_watch")

    @classmethod
    def tearDownClass(cls):
        from subflow_qt import frozen
        frozen.UNLOCKED.discard("folder_watch")

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()
        theme.apply(cls.app, False)

    def setUp(self):
        i18n.set_language("en")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.engine = FakeEngine({"bad.mp4": "fail", "slow.mp4": "slow"})
        self.addCleanup(shutil.rmtree, self.engine.tmp)
        self.addCleanup(self.app.setQuitOnLastWindowClosed, self.app.quitOnLastWindowClosed())
        self.window = MainWindow(self.engine, self.engine.load_settings())
        self.window.ask_quit = lambda: True
        self.window.show()
        self.addCleanup(self.window._request_quit)
        self.watch = self.window.watch
        settings = patch.object(folder_watch, "SETTLE_SECONDS", 0.05)
        settings.start()
        self.addCleanup(settings.stop)

    def test_a_scan_returns_the_folder_in_name_order(self):
        """الـscan بيرجّع الأسماء بترتيب أبجدي، مش بترتيب الدليل.

        الترتيب ده هو اللي طابور المتابعة بيمشي عليه، والمستخدم بيشوفه: أنهي
        ملف بيتعالج الأول. من غير الترتيب ده كان بييجي من فهرسة الـNTFS،
        فالاختبار اللي بيقارن الطابور كان بيعتمد على حظّ التشغيل.
        """
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        # بالعكس: الأبجدي الأخير بيتعمل الأول
        for name in ("zulu.mp4", "mike.mp4", "Alpha.mp4"):
            (folder / name).write_bytes(b"v")
        found = scan_directory(str(folder), (".mp4",), ())
        self.assertEqual([os.path.basename(path) for path in found],
                         ["Alpha.mp4", "mike.mp4", "zulu.mp4"])

    def test_the_watch_panel_is_built_after_the_state_its_slots_read(self):
        """اللوحة بتتبني بعد الحالة اللي الـslot بتقراها.

        scan بينزل بين بناء اللوحة وتهيئة busy بيرمي AttributeError من جوّه
        الـslot؛ Qt بيطبع التريس ويكمّل، فالـscan بيتشال بصمت - وملف المستخدم
        اللي المفروض يتلقّط ممكن ما يتلقّطش خالص، بشكل متقطّع ومستحيل يتكرر
        من تقرير عطل.
        """
        import subflow_qt.window as window_module
        seen = {}
        original = window_module.WatchPanel

        class Probe(original):
            def __init__(self, host):
                seen["busy"] = hasattr(host.window, "busy")
                seen["thread"] = hasattr(host.window, "thread")
                super().__init__(host)

        with patch.object(window_module, "WatchPanel", Probe):
            window = MainWindow(self.engine, self.engine.load_settings())
            self.addCleanup(destroy, window)
        self.assertTrue(seen.get("busy"),
                        "the watch panel is built before window.busy exists: a "
                        "scan landing in that window raises AttributeError out of "
                        "the slot and is dropped")
        self.assertTrue(seen.get("thread"),
                        "the watch panel is built before window.thread exists")

    def start_watch(self, folder=None):
        self.watch.set_folder(str(folder or self.folder))
        self.watch.timer.setInterval(30)
        self.assertTrue(wait_until(self.app, lambda: self.watch.inbox.previous is not None, 2))

    def state(self, path):
        return next((row for row in self.watch.history.recent(200) if row["path"] == str(path)), None)

    def wait_state(self, path, state):
        self.assertTrue(wait_until(self.app, lambda: self.state(path) is not None and
                                  self.state(path)["state"] == state, 4),
                        [dict(row) for row in self.watch.history.recent(200)])

    def test_hidden_conversion_and_failure_leave_separate_durable_records(self):
        manual = self.folder / "manual.mp4"
        manual.write_bytes(b"manual")
        self.window.add_paths([str(manual)])
        # الإعداد نفسه، من غير الويدجت: في الشاشة الواحدة «افتح المجلد» إعداد
        # عام بيتنفّذ مرة في آخر التشغيل (_open_output_if_asked)
        self.window.settings["open_output_after"] = True
        with patch.object(QtWidgets.QSystemTrayIcon, "isSystemTrayAvailable", return_value=True):
            self.start_watch()
            self.assertFalse(self.window.close())  # QCloseEvent was ignored; window was hidden.
            self.assertFalse(self.window.isVisible())
            self.assertFalse(self.app.quitOnLastWindowClosed())
            good = self.folder / "good.mp4"
            bad = self.folder / "bad.mp4"
            partial = self.folder / "episode.mp4.part"
            partial.write_bytes(b"complete episode")
            partial.rename(good)
            job_started = threading.Event()
            finish_conversion = threading.Event()
            original = self.engine.process_one

            def hold_running_job(video, settings, job, on_status, on_progress, on_cue=None, batch=None):
                if video == str(good):
                    job_started.set()
                    if not finish_conversion.wait(8):
                        raise RuntimeError("test never released the running conversion")
                    if job["cancel"].is_set():
                        raise self.engine.Cancelled()
                return original(video, settings, job, on_status, on_progress,
                                on_cue=on_cue, batch=batch)

            self.engine.process_one = hold_running_job
            bad.write_bytes(b"bad audio")
            try:
                # The watcher can begin while hidden, then keep the same job
                # after a real closeEvent while that job is already running.
                self.assertTrue(wait_until(self.app, job_started.is_set, 5))
                self.window.open_action.trigger()
                self.assertTrue(self.window.isVisible())
                self.assertFalse(self.window.close())
                self.assertFalse(self.window.isVisible())
                self.assertTrue(self.watch.timer.isActive())
                self.assertTrue(self.window.is_busy())
                self.assertFalse(self.window.worker.job["cancel"].is_set())
            finally:
                finish_conversion.set()
            self.wait_state(good, "done")
            self.wait_state(bad, "failed")
            self.assertTrue(wait_until(self.app, lambda: not self.window.is_busy(), 2))
            self.assertEqual({call[0] for call in self.engine.calls}, {str(good), str(bad)})
            self.assertTrue(all(not call[1]["open_output_after"] for call in self.engine.calls))
            self.assertEqual(self.engine.opened, [])
            # الشاشة الواحدة: الملف اليدوي وملفّين جابتهم المتابعة، كلهم في
            # نفس الطابور. الترتيب بين bad وgood مش موضوع الاختبار: الملفين
            # بيتعملوا في لحظتين مختلفتين، فترتيبهم بييجي من عدد الـscans اللي
            # شافت كل واحد - توقيت مش سلوك. الترتيب نفسه متغطي في
            # test_a_scan_returns_the_folder_in_name_order (scan واحد) وفي
            # test_a_file_seen_in_an_earlier_scan_comes_first (أكتر من scan).
            self.assertEqual({entry.path for entry in self.window.batch.files},
                             {str(manual), str(bad), str(good)})
            self.assertIn("boom", self.state(bad)["detail"])
            self.assertTrue(os.path.isfile(self.state(good)["output"]))
            self.window.open_action.trigger()
            self.assertTrue(self.window.isVisible())
            self.window.close()
            self.window.quit_action.trigger()
            self.assertFalse(self.watch.timer.isActive())
        self.assertEqual(self.engine.saved[-1]["watch_folder"], str(self.folder))
        rows = History(self.watch.history_path).recent(10)
        self.assertEqual({row["path"]: row["state"] for row in rows}, {str(good): "done", str(bad): "failed"})
        Path(self.watch.history_path).unlink()  # Windows rejects this if any handle is still open.

    def test_no_tray_closes_and_quit_records_a_cancelled_run(self):
        with patch.object(QtWidgets.QSystemTrayIcon, "isSystemTrayAvailable", return_value=False):
            self.start_watch()
            self.assertIn("unavailable", self.watch.hint.text())
            path = self.folder / "slow.mp4"
            path.write_bytes(b"slow")
            self.wait_state(path, "running")
            self.assertTrue(wait_until(self.app, lambda: bool(self.engine.calls), 2))
            # القفل بقى مؤجّل: الضغطة بترجّع False والنافذة بتكمّل لوحدها لما
            # الشغل يقف. اللي بيمسكه الاختبار: السجل بيسجّل «cancelled».
            self.assertFalse(self.window.close(), "the close was accepted synchronously")
            self.assertTrue(wait_until(self.app, lambda: not self.window._close_pending, 15),
                            "the window never finished closing")
        rows = History(self.watch.history_path).recent(10)
        self.assertEqual([row["state"] for row in rows], ["cancelled"])
        Path(self.watch.history_path).unlink()

    def test_settable_poll_and_low_disk_fail_without_prompt_or_transcription(self):
        self.engine.free_gb = 0.1
        self.engine.needed_gb = 5.0
        self.start_watch()
        path = self.folder / "large.mp4"
        path.write_bytes(b"large")
        with patch.object(QtWidgets.QMessageBox, "question", side_effect=AssertionError("modal prompt")):
            self.wait_state(path, "failed")
        self.assertIn("Not enough disk space", self.state(path)["detail"])
        self.assertEqual(self.engine.calls, [])
        self.watch.period.setCurrentIndex(self.watch.period.findData(30))
        self.assertEqual(self.watch.timer.interval(), 30_000)
        self.assertEqual(self.engine.saved[-1]["watch_poll_seconds"], 30)
        self.watch.show_activity()
        self.assertIn("Not enough disk space", self.watch.activity_text.toPlainText())
        self.watch.activity_dialog.close()

    def test_changed_after_scan_is_requeued_before_engine_read(self):
        self.start_watch()
        path = self.folder / "late-change.mp4"
        real_start = self.window.watch_host.start_watched
        first_handoff = []
        def start_after_a_change(video, signature):
            if not first_handoff:
                Path(video).write_bytes(b"the rest of the copy")
                first_handoff.append(video)
            real_start(video, signature)
        self.window.watch_host.start_watched = start_after_a_change
        path.write_bytes(b"incomplete")
        # الملف اتغيّر بين الفحص والتسليم: المحرك ما بيقراهوش. اللي ناقص
        # (ومسجل في الجدول) إنه يترجع للطابور في الفحص اللي بعده.
        self.assertTrue(wait_until(self.app, lambda: self.state(path) is not None, 4))
        deadline = time.time() + 2
        while time.time() < deadline:
            self.app.processEvents()
            time.sleep(0.02)
        self.assertEqual(self.engine.calls, [])
        self.assertNotEqual(self.state(path)["state"], "done")
        self.assertEqual(len(self.watch.history.recent(20)), 1)

    def test_watched_run_keeps_manual_queue_and_result_controls(self):
        manual = self.folder / "manual.mp4"
        manual.write_bytes(b"manual")
        self.window.add_paths([str(manual)])
        self.window.start_batch()
        self.assertTrue(wait_until(self.app, lambda: not self.window.is_busy(), 2))
        manual_output = self.engine.calls[-1][0]
        self.start_watch()
        path = self.folder / "new-watch.mp4"
        path.write_bytes(b"watched")
        self.wait_state(path, "done")
        self.assertTrue(wait_until(self.app, lambda: not self.window.is_busy(), 2))
        # اللي بيتأكد هنا سلوك الشاشة الواحدة: التشغيل اليدوي بيفضل في الطابور
        # وبنتيجته، والمتابعة بتضيف صف من غير ما تلمسه. كارت النتيجة وآخر فيلم
        # (last_result/last_video) حاجة صفحة التفريغ القديمة، مش موجودة هنا.
        # في الشاشة الواحدة الملف اللي المتابعة جابته بيبقى صف في نفس الطابور
        # (ودي الحكاية: طابور واحد). اللي لازم يفضل صح هو صف التشغيل اليدوي
        # ونتيجته، مش إن الطابور يفضل فيه ملف واحد.
        paths = [entry.path for entry in self.window.batch.files]
        self.assertEqual(paths, [str(manual), str(path)])
        manual_entry = self.window.batch.files[0]
        self.assertEqual(manual_entry.state, "done")
        self.assertTrue(manual_entry.srt or manual_entry.outputs)
        self.assertEqual(self.engine.calls[0][0], str(manual))

    def test_relaunch_remembers_folder_and_keeps_a_completed_history(self):
        self.start_watch()
        path = self.folder / "original.mp4"
        path.write_bytes(b"original")
        self.wait_state(path, "done")
        self.window._request_quit()
        reopened = MainWindow(self.engine, self.engine.saved[-1].copy())
        # النافذة التانية بتتبني من غير setUp، فبتاخد `_ask_quit` الحقيقي:
        # لو الشغل لسه شغال وقت التنظيف بتفتح مودال ومحدش بيجاوب، والتست
        # بيسيب وراه تعليق بدل فشل. الاختبار ده كان أول واحد يقع كده.
        reopened.ask_quit = lambda: True
        self.addCleanup(reopened._request_quit)
        self.watch = reopened.watch
        self.watch.timer.setInterval(30)
        self.assertTrue(wait_until(self.app, lambda: self.watch.inbox.previous is not None, 2))
        self.assertEqual(self.watch.folder, str(self.folder))
        next_path = self.folder / "next-episode.mp4"
        next_path.write_bytes(b"next")
        self.wait_state(next_path, "done")
        self.assertEqual([call[0] for call in self.engine.calls], [str(path), str(next_path)])
        self.assertEqual(self.state(path)["state"], "done")

    def test_watched_no_speech_is_not_reported_as_a_missing_output_failure(self):
        # **__ is deliberate: the worker passes on_cue= by name, and a bare
        # `lambda *_:` rejects every keyword argument. A double that only takes
        # positional arguments fails as a timeout when a named parameter is
        # added, which is exactly what tests/test_process_one_signatures.py
        # exists to catch at the double instead.
        self.engine.process_one = lambda *_, **__: ("", "", [], 0)
        self.start_watch()
        path = self.folder / "silent.mp4"
        path.write_bytes(b"silent")
        self.wait_state(path, "no_speech")
        self.assertFalse(self.state(path)["output"])
        self.assertIn("No speech", self.watch.latest.text())

    def test_missing_folder_is_visible_and_recovers_when_remounted(self):
        nested = self.folder / "watched"
        nested.mkdir()
        self.start_watch(nested)
        nested.rmdir()
        self.assertTrue(wait_until(self.app, lambda: self.watch.status_key == "watch_folder_error", 2))
        nested.mkdir()
        path = nested / "after-remount.mp4"
        path.write_bytes(b"new after reconnect")
        self.wait_state(path, "done")
        self.assertEqual(self.watch.status_key, "")


if __name__ == "__main__":
    unittest.main()
