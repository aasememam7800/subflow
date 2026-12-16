# -*- coding: utf-8 -*-
"""ربط Tk التجريبي: علم معطّل = لا لمس، مفعّل = جلسة واسترداد صريح."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import tk_project_adapter as adapter_mod
from tk_project_adapter import TkProjectAdapter, flag_enabled


class FlagTests(unittest.TestCase):
    def test_flag_off_by_default_and_env_override(self):
        self.assertFalse(flag_enabled({}, {}))
        self.assertFalse(flag_enabled(None, {}))
        self.assertTrue(flag_enabled(
            {"project_file_experimental": True}, {}))
        self.assertTrue(flag_enabled({}, {"SUBFLOW_PROJECT_FILE": "1"}))
        self.assertFalse(flag_enabled(
            {"project_file_experimental": True},
            {"SUBFLOW_PROJECT_FILE": "0"}))

    def test_disabled_adapter_touches_nothing(self):
        calls = []

        def forbidden(*args):
            calls.append(args)
            raise AssertionError("must not be called while flag is off")

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "nope.subflow")
            adapter = TkProjectAdapter(
                enabled=False, session_factory=forbidden,
                queue_factory=forbidden, inspect_fn=forbidden,
                apply_fn=forbidden)
            state = adapter.open_project(path)
            self.assertFalse(state.enabled)
            self.assertEqual(state.text(), "")
            self.assertFalse(os.path.exists(path))
            self.assertEqual(calls, [])


class EnabledAdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "مشروع.subflow")

    def tearDown(self):
        self.tmp.cleanup()

    def _row(self, text="مرحبًا"):
        from project_controller import SegmentRow
        return SegmentRow(0, 0, 1000, "hello", text)

    def test_open_dirty_flush_close_clean(self):
        states = []
        adapter = TkProjectAdapter(enabled=True, on_status=states.append)
        state = adapter.open_project(self.path)
        self.assertTrue(state.enabled)
        self.assertFalse(state.dirty)
        adapter.submit_update(self._row())
        self.assertTrue(adapter.status().dirty)
        state = adapter.flush()
        self.assertFalse(state.dirty)
        self.assertEqual(state.generation, state.saved_generation)
        self.assertIn("saved", state.text())
        adapter.close()
        # إغلاق نظيف: إعادة الفتح بلا حوار استرداد
        again = TkProjectAdapter(
            enabled=True,
            ask_recovery=lambda offer: self.fail("no dialog expected"))
        again.open_project(self.path)
        again.close()

    def test_unclean_close_requires_explicit_choice(self):
        from project_session import ProjectSession
        session = ProjectSession(self.path)
        session.submit_update(self._row("قبل الانهيار"))
        session.flush()
        session._writer.close(flush=False)  # انهيار: العلامة تبقى open

        seen = []
        cancelling = TkProjectAdapter(
            enabled=True,
            ask_recovery=lambda offer: seen.append(offer) or None)
        self.assertIsNone(cancelling.open_project(self.path))
        self.assertFalse(cancelling.is_open)
        self.assertEqual(seen[0].status, "unclean")
        self.assertIn("open_base", seen[0].option_ids())

        opening = TkProjectAdapter(
            enabled=True, ask_recovery=lambda offer: "open_base")
        state = opening.open_project(self.path)
        self.assertTrue(opening.is_open)
        self.assertIn("recovery applied", state.message)
        opening.close()

    def test_interrupted_jobs_shown_never_resumed(self):
        from job_queue import JobQueue
        queue = JobQueue(self.path)
        job_id = queue.enqueue("movie.mp4", {"language": "ar"})
        claimed = queue.claim(job_id, worker_id="w1")
        self.assertEqual(claimed.state, "running")
        queue.close()  # جلسة ماتت والمهمة running

        adapter = TkProjectAdapter(enabled=True)
        state = adapter.open_project(self.path)
        self.assertEqual(state.interrupted_jobs, [job_id])
        self.assertIn("not resumed", state.text())
        # ما زالت interrupted: لا ادعاء ولا إعادة إدراج تلقائية
        check = JobQueue(self.path, recover_on_startup=False)
        self.assertEqual(check.get(job_id).state, "interrupted")
        check.close()
        # الاستئناف صريح فقط
        state = adapter.requeue_interrupted(job_id)
        self.assertEqual(state.interrupted_jobs, [])
        adapter.close()


if __name__ == "__main__":
    unittest.main()
