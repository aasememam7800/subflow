# -*- coding: utf-8 -*-
"""علامة جلسة واسترداد: قتل، تلاعب، لقطة تالفة، هوية مختلفة."""
import glob
import hashlib
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import project_controller as pc  # noqa: E402
import project_session as ps  # noqa: E402
import project_store as store_mod  # noqa: E402


def _project(path, text="أصلي"):
    with store_mod.ProjectStore(path) as store:
        project = store_mod.Project(name="مشروع", segments=[
            store_mod.Segment(0, 0, 1000, text, text)])
        store.save(project)
        return project.project_id, project.revision


def _text(path):
    with store_mod.ProjectStore(path) as store:
        return store.load().segments[0].source_text


def _row(text):
    return pc.SegmentRow(0, 0, 1000, text, text)


class _NeverTimer:
    """مؤقت لا ينطلق أبدًا: autosave الـdebounce (5s كحد أقصى) كان
    يسبق محاكاة الانهيار على CI بطيء فيكتب الأصل قبل «القتل» —
    سباق زمني أسقط test_snapshot_from_other_project_rejected في
    ثالث تشغيل كامل. الحفظ هنا صريح فقط (flush/snapshot)."""

    daemon = True

    def __init__(self, *_args, **_kwargs):
        pass

    def start(self):
        pass

    def cancel(self):
        pass


def _hash(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def test_clean_close_marks_clean_and_reopens():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "p.subflow")
        _project(path)
        session = ps.ProjectSession(path, debounce_ms=5000, timer_factory=_NeverTimer)
        with open(ps.marker_path(path), encoding="utf-8") as fh:
            assert json.load(fh)["state"] == "open"  # قبل أي تعديل
        session.submit_update(_row("جديد"))
        session.close()
        with open(ps.marker_path(path), encoding="utf-8") as fh:
            assert json.load(fh)["state"] == "clean"
        offer = ps.inspect_recovery(path)
        assert offer.status == "clean" and offer.option_ids() == ["open_base"]
        assert _text(path) == "جديد"
        ps.ProjectSession(path, debounce_ms=5000, timer_factory=_NeverTimer).close()


def test_snapshot_captures_pending_without_writing_base():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "p.subflow")
        _project(path)
        session = ps.ProjectSession(path, debounce_ms=5000, timer_factory=_NeverTimer)
        session.submit_update(_row("معلّق"))
        info = session.snapshot()
        assert info["generation"] == 1 and session.is_dirty
        assert _text(path) == "أصلي"                 # الأصل لم يُلمس
        assert _text(ps.snapshot_path(path)) == "معلّق"
        session.close()
        assert _text(path) == "معلّق"


def test_killed_session_offers_restore_without_silent_replace():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "p.subflow")
        _project(path)
        script = (
            "import os, sys; sys.path.insert(0, %r)\n"
            "import project_controller as pc, project_session as ps\n"
            "class T:\n"
            " daemon=True\n"
            " def __init__(self,*a,**k): pass\n"
            " def start(self): pass\n"
            " def cancel(self): pass\n"
            "s = ps.ProjectSession(%r, debounce_ms=5000, timer_factory=T)\n"
            "s.submit_update(pc.SegmentRow(0, 0, 1000, 'بعد القتل', 'x'))\n"
            "s.snapshot()\n"
            "os._exit(3)\n" % (HERE, path))
        proc = subprocess.run([sys.executable, "-c", script])
        assert proc.returncode == 3
        before = _hash(path)
        offer = ps.inspect_recovery(path)
        assert offer.status == "unclean"
        assert "restore_snapshot" in offer.option_ids()
        assert _hash(path) == before                  # فحص بلا استبدال
        assert _text(path) == "أصلي"
        try:
            ps.ProjectSession(path)
            raise AssertionError("جلسة جديدة قبل قرار الاسترداد")
        except ps.ProjectSessionError as exc:
            assert exc.offer is not None
        result = ps.apply_recovery(path, "restore_snapshot")
        assert _text(path) == "بعد القتل"
        assert result.rollback_paths and all(
            os.path.isfile(p) for p in result.rollback_paths)
        assert glob.glob(path + ".pre-recovery-*")
        assert not os.path.exists(ps.marker_path(path))


def test_tampered_marker_not_trusted():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "p.subflow")
        _project(path)
        session = ps.ProjectSession(path, debounce_ms=5000, timer_factory=_NeverTimer)
        session.submit_update(_row("لقطة"))
        session.snapshot()
        session._writer.close(flush=False)            # محاكاة انهيار
        with open(ps.marker_path(path), "w", encoding="utf-8") as fh:
            fh.write("{ليس json")
        offer = ps.inspect_recovery(path)
        assert offer.status == "marker_tampered"
        assert "ملعوب" in offer.message
        # الهوية تُتحقق من الأساسي واللقطة نفسيهما لا من العلامة.
        assert "restore_snapshot" in offer.option_ids()
        result = ps.apply_recovery(path, "discard_recovery")
        assert _text(path) == "أصلي" and result.rollback_paths


def test_marker_identity_tamper_blocks_restore():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "p.subflow")
        _project(path)
        session = ps.ProjectSession(path, debounce_ms=5000, timer_factory=_NeverTimer)
        session.submit_update(_row("لقطة"))
        session.snapshot()
        session._writer.close(flush=False)
        with open(ps.marker_path(path), encoding="utf-8") as fh:
            marker = json.load(fh)
        marker["project_id"] = "f" * 32
        with open(ps.marker_path(path), "w", encoding="utf-8") as fh:
            json.dump(marker, fh)
        offer = ps.inspect_recovery(path)
        assert offer.status == "snapshot_identity_mismatch"
        assert "restore_snapshot" not in offer.option_ids()
        assert "open_base" in offer.option_ids()


def test_corrupt_snapshot_falls_back_to_base_explicitly():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "p.subflow")
        _project(path)
        session = ps.ProjectSession(path, debounce_ms=5000, timer_factory=_NeverTimer)
        session.submit_update(_row("لقطة"))
        session.snapshot()
        session._writer.close(flush=False)
        with open(ps.snapshot_path(path), "wb") as fh:
            fh.write(b"not a database" * 64)
        offer = ps.inspect_recovery(path)
        assert offer.status == "snapshot_corrupt"
        assert "تالفة" in offer.message
        assert "restore_snapshot" not in offer.option_ids()
        assert "open_base" in offer.option_ids()
        result = ps.apply_recovery(path, "open_base")
        assert _text(path) == "أصلي"
        assert glob.glob(path + ".autosave.discarded-snapshot-*")
        assert result.rollback_paths


def test_snapshot_from_other_project_rejected():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "p.subflow")
        other = os.path.join(tmp, "other.subflow")
        _project(path)
        _project(other, "آخر")
        session = ps.ProjectSession(path, debounce_ms=5000, timer_factory=_NeverTimer)
        session.submit_update(_row("لقطة"))
        session.snapshot()
        session._writer.close(flush=False)
        with open(other, "rb") as src, open(
                ps.snapshot_path(path), "wb") as dst:
            dst.write(src.read())
        offer = ps.inspect_recovery(path)
        assert offer.status == "snapshot_identity_mismatch"
        assert "restore_snapshot" not in offer.option_ids()
        try:
            ps.apply_recovery(path, "restore_snapshot")
            raise AssertionError("استرداد هوية مختلفة")
        except ps.ProjectSessionError:
            pass
        assert _text(path) == "أصلي"


def test_corrupt_base_restores_snapshot_keeping_rollback():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "p.subflow")
        _project(path)
        session = ps.ProjectSession(path, debounce_ms=5000, timer_factory=_NeverTimer)
        session.submit_update(_row("من اللقطة"))
        session.snapshot()
        session._writer.close(flush=False)
        with open(path, "wb") as fh:
            fh.write(b"corrupt" * 128)
        offer = ps.inspect_recovery(path)
        assert offer.status == "base_corrupt"
        assert "restore_snapshot" in offer.option_ids()
        assert "open_base" not in offer.option_ids()
        result = ps.apply_recovery(path, "restore_snapshot")
        assert _text(path) == "من اللقطة"
        assert glob.glob(path + ".pre-recovery-*")    # التالف محفوظ
        assert result.rollback_paths


def test_corrupt_snapshot_and_base_fall_back_to_bak():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "p.subflow")
        _project(path, "من الاحتياطية")
        with open(path, "rb") as src, open(path + ".bak", "wb") as dst:
            dst.write(src.read())
        session = ps.ProjectSession(path, debounce_ms=5000, timer_factory=_NeverTimer)
        session.submit_update(_row("لقطة"))
        session.snapshot()
        session._writer.close(flush=False)
        for victim in (path, ps.snapshot_path(path)):
            with open(victim, "wb") as fh:
                fh.write(b"corrupt" * 128)
        offer = ps.inspect_recovery(path)
        assert "restore_snapshot" not in offer.option_ids()
        assert "restore_bak" in offer.option_ids()
        ps.apply_recovery(path, "restore_bak")
        assert _text(path) == "من الاحتياطية"


def test_inspect_mutates_nothing_and_keep_choice_is_noop():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "p.subflow")
        _project(path)
        session = ps.ProjectSession(path, debounce_ms=5000, timer_factory=_NeverTimer)
        session.submit_update(_row("لقطة"))
        session.snapshot()
        session._writer.close(flush=False)
        files = [path, ps.snapshot_path(path), ps.marker_path(path)]
        before = {f: _hash(f) for f in files}
        ps.inspect_recovery(path)
        ps.apply_recovery(path, "keep_for_inspection")
        assert {f: _hash(f) for f in files} == before


def test_identity_stable_and_revision_increments():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "p.subflow")
        project_id, revision = _project(path)
        assert project_id and revision == 1
        session = ps.ProjectSession(path, debounce_ms=5000, timer_factory=_NeverTimer)
        session.submit_update(_row("ثانٍ"))
        session.close()
        with store_mod.ProjectStore(path) as store:
            loaded = store.load()
        assert loaded.project_id == project_id
        assert loaded.revision == revision + 1


class _FlakyWriter:
    def __init__(self, path):
        self.is_dirty = True
        self.generation = 1
        self.saved_generation = 0
        self.fail = True
        self.closed = False

    def identity(self):
        return "a" * 32, 1

    def flush(self, timeout=None):
        if self.fail:
            raise RuntimeError("قرص ممتلئ")
        return True

    def snapshot(self, timeout=None):
        return {"generation": 1, "revision": 2}

    def close(self, flush=True, timeout=None):
        self.closed = True


def test_failed_close_flush_keeps_marker_open_for_retry():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "p.subflow")
        _project(path)
        session = ps.ProjectSession(
            path, writer_factory=lambda p: _FlakyWriter(p))
        try:
            session.close()
            raise AssertionError("إغلاق رغم فشل flush")
        except RuntimeError:
            pass
        with open(ps.marker_path(path), encoding="utf-8") as fh:
            assert json.load(fh)["state"] == "open"
        session._writer.fail = False
        session.close()
        with open(ps.marker_path(path), encoding="utf-8") as fh:
            assert json.load(fh)["state"] == "clean"
