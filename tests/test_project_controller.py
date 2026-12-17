# -*- coding: utf-8 -*-
"""عقد ProjectController: حدود ملكية، تحويل ذهابًا وإيابًا، dirty/flush."""
import ast
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import project_controller as pc  # noqa: E402
import project_store as ps  # noqa: E402


def sample_view():
    return pc.ProjectView(
        name="مشروع", source_lang="en", target_lang="ar",
        dialect="egyptian", content_type="drama",
        media_rel_path="فيديو.mp4", media_abs_path="/tmp/فيديو.mp4",
        media_size_bytes=123, media_duration_ms=60000,
        media_fingerprint="abc",
        segments=[pc.SegmentRow(0, 0, 1500, "Hello", "أهلاً", "Default",
                                -0.12),
                  pc.SegmentRow(1, 1500, 3000, "World", "بالعالم")],
        styles={"Default": {"font": "Cairo", "size": 24}},
        settings={"engine": "hy-mt3"},
        pipeline=[pc.PipelineRow("extract", "done", 42000, "vocals.wav")],
        ui_state={"cursor_idx": 1})


def tmp_path():
    return os.path.join(tempfile.mkdtemp(), "مشروعي.subflow")


def test_adapter_round_trip_preserves_everything():
    view = sample_view()
    back = pc.project_to_view(pc.view_to_project(view))
    assert back == view
    # نسخ عميق: تعديل اللقطة لا يلوث الأصل.
    back.styles["Default"]["font"] = "X"
    back.settings["engine"] = "y"
    assert view.styles["Default"]["font"] == "Cairo"
    assert view.settings["engine"] == "hy-mt3"


def test_controller_owns_store_and_flushes_dirty_only():
    path = tmp_path()
    with pc.ProjectController(path) as ctl:
        assert not ctl.is_dirty
        assert ctl.flush() is False  # بلا dirty لا كتابة
        ctl.replace_project(sample_view())
        assert ctl.is_dirty and ctl.generation == 1
        assert ctl.flush() is True
        assert not ctl.is_dirty and ctl.saved_generation == 1
        ctl.update_segment(pc.SegmentRow(1, 1500, 3100, "World", "يا عالم"))
        assert ctl.dirty_segment_ids == frozenset({1})
        assert ctl.flush() is True
    with pc.ProjectController(path) as ctl:
        view = ctl.view()
    assert view.name == "مشروع"
    assert [s.target_text for s in view.segments] == ["أهلاً", "يا عالم"]
    assert view.segments[0].confidence == -0.12
    assert view.pipeline[0].output == "vocals.wav"


def test_view_snapshot_does_not_leak_into_controller():
    path = tmp_path()
    with pc.ProjectController(path) as ctl:
        ctl.replace_project(sample_view())
        ctl.flush()
        view = ctl.view()
        view.segments[0].target_text = "تلويث"
        view.settings["engine"] = "z"
        assert ctl.view().segments[0].target_text == "أهلاً"
        assert ctl.view().settings["engine"] == "hy-mt3"
        assert not ctl.is_dirty


def test_invalid_rows_rejected_before_dirty():
    path = tmp_path()
    with pc.ProjectController(path) as ctl:
        ctl.replace_project(sample_view())
        ctl.flush()
        for bad in (pc.SegmentRow(2, 3000, 2000), pc.SegmentRow(2, -1, 5)):
            try:
                ctl.update_segment(bad)
                raise AssertionError("كان يجب الرفض")
            except ValueError:
                pass
        dup = sample_view()
        dup.segments.append(pc.SegmentRow(1, 3000, 4000))
        try:
            ctl.replace_project(dup)
            raise AssertionError("كان يجب رفض idx مكرر")
        except ValueError:
            pass
        assert not ctl.is_dirty


def test_failed_flush_keeps_dirty_for_retry():
    class FlakyStore:
        def __init__(self, path):
            self.path = path
            self.fail = True
            self.saved = []

        def load(self):
            return ps.Project()

        def save(self, project):
            if self.fail:
                raise ps.ProjectStoreError("قرص ممتلئ")
            self.saved.append(project)

        def save_dirty_segments(self, segments):
            raise AssertionError("حفظ بنيوي متوقع")

        def close(self):
            pass

    holder = {}

    def factory(path):
        holder["store"] = FlakyStore(path)
        return holder["store"]

    ctl = pc.ProjectController("x.subflow", store_factory=factory)
    ctl.replace_project(sample_view())
    try:
        ctl.flush()
        raise AssertionError("كان يجب أن يفشل")
    except ps.ProjectStoreError:
        pass
    assert ctl.is_dirty and ctl.saved_generation == 0
    holder["store"].fail = False
    assert ctl.flush() is True
    assert not ctl.is_dirty and ctl.saved_generation == ctl.generation
    ctl.close()


def test_close_flushes_and_closed_controller_rejects_use():
    path = tmp_path()
    ctl = pc.ProjectController(path)
    ctl.replace_project(sample_view())
    ctl.close()  # flush افتراضي: لا ضياع صامت
    ctl.close()  # إغلاق مكرر آمن
    with pc.ProjectController(path) as reopened:
        assert reopened.view().name == "مشروع"
    try:
        ctl.view()
        raise AssertionError("كان يجب الرفض بعد الإغلاق")
    except ValueError:
        pass


def test_controller_create_save_as_dirty_and_snapshot():
    folder = tempfile.mkdtemp()
    src = os.path.join(folder, "src.subflow")
    dst = os.path.join(folder, "dst.subflow")
    ctl = pc.ProjectController.create(src, sample_view())
    old_id = ctl.project_id
    assert old_id and ctl.revision == 1 and not ctl.is_dirty
    ctl.update_segment(pc.SegmentRow(1, 1500, 3100, "World", "يا عالم"))
    assert ctl.is_dirty
    # فشل وجهة موجودة: المسار والهوية وdirty لا يتغيرون.
    with open(dst, "wb") as fh:
        fh.write(b"existing")
    try:
        ctl.save_as(dst)
        raise AssertionError("save_as فوق موجود كان لازم يترفض")
    except ps.ProjectStoreError:
        pass
    assert ctl.path == src and ctl.project_id == old_id and ctl.is_dirty
    assert ctl.save_as(dst, overwrite=True) == dst
    assert ctl.path == dst and ctl.project_id != old_id
    assert ctl.revision == 1 and not ctl.is_dirty
    assert ctl.saved_generation == ctl.generation
    snap = ctl.editor_snapshot()
    assert snap["snapshot_version"] == 1
    assert snap["project_id"] == ctl.project_id
    assert snap["media"]["rel_path"] == "فيديو.mp4"
    assert snap["segments"][1]["target_text"] == "يا عالم"
    assert snap["segments"][0]["confidence"] == -0.12
    assert snap["styles"]["Default"]["font"] == "Cairo"
    assert "api_key" not in str(snap)
    snap["settings"]["engine"] = "polluted"
    snap["segments"][0]["target_text"] = "polluted"
    assert ctl.view().settings["engine"] == "hy-mt3"
    assert ctl.view().segments[0].target_text == "أهلاً"
    ctl.close()
    with pc.ProjectController(dst) as reopened:
        assert reopened.view().segments[1].target_text == "يا عالم"
    try:
        pc.ProjectController.create(dst)
        raise AssertionError("create فوق موجود كان لازم يترفض")
    except ps.ProjectStoreError:
        pass


def test_snapshot_autosave_keeps_dirty_and_bad_destination_no_switch():
    path = tmp_path()
    ctl = pc.ProjectController.create(path, sample_view())
    ctl.update_segment(pc.SegmentRow(1, 1500, 3100, "World", "يا عالم"))
    assert ctl.is_dirty
    ctl.snapshot()  # autosave لا يمسح dirty
    assert ctl.is_dirty and ctl.saved_generation != ctl.generation

    class BadDestinationStore:
        path = os.path.join(tempfile.mkdtemp(), "elsewhere.subflow")
        project_id = ctl.project_id  # نفس الهوية: تحقق فاشل
        revision = 1
        schema_version = ps.SCHEMA_VERSION

        def close(self):
            pass

    real_save_as = ctl._store.save_as
    ctl._store.save_as = lambda *a, **k: BadDestinationStore()
    try:
        ctl.save_as(os.path.join(tempfile.mkdtemp(), "dst.subflow"))
        raise AssertionError("وجهة غير متحقق منها كان لازم تترفض")
    except ps.ProjectStoreError:
        pass
    finally:
        ctl._store.save_as = real_save_as
    assert ctl.path == path and ctl.is_dirty
    ctl.close(flush=False)


def test_ownership_boundary_no_ui_no_sqlite():
    """Controller لا يعرف واجهة ولا SQLite؛ التخزين خلف ProjectStore فقط.
    والواجهة مستقبلًا تستورد Controller لا Store — العقد هنا."""
    src = open(os.path.join(HERE, "project_controller.py"),
               encoding="utf-8").read()
    tree = ast.parse(src)
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert "sqlite3" not in imported
    assert "tkinter" not in imported
    assert not any(name.startswith(("PySide", "PyQt")) for name in imported)
    assert "project_store" in imported
    assert "threading" not in imported  # لا خيوط في هذا PR

def test_committed_save_as_adopts_or_keeps_source():
    folder = tempfile.mkdtemp()
    src = os.path.join(folder, "src.subflow")
    dst = os.path.join(folder, "dst.subflow")
    ctl = pc.ProjectController.create(src, sample_view())
    ctl.update_segment(pc.SegmentRow(0, 0, 1500, "Hello", "مرحبًا"))
    real_save_as = ctl._store.save_as
    def committed_then_fail(new_path, project, **kw):
        opened = real_save_as(new_path, project, **kw)
        identity, revision = opened.project_id, opened.revision
        opened.close()
        raise ps.ProjectStoreCommittedError(
            "post-publish", path=new_path, project_id=identity,
            revision=revision)
    ctl._store.save_as = committed_then_fail
    assert ctl.save_as(dst) == dst
    assert ctl.path == dst and not ctl.is_dirty
    ctl.close(flush=False)
    # وجهة ملتزمة غير قابلة للتبني: مصدر وdirty ثابتان والخطأ ملتزم
    ctl = pc.ProjectController.create(
        os.path.join(folder, "src2.subflow"), sample_view())
    ctl.update_segment(pc.SegmentRow(0, 0, 1500, "Hello", "مرحبًا"))
    def committed_bad(new_path, project, **kw):
        with open(new_path, "wb") as fh:
            fh.write(b"not-a-project")
        raise ps.ProjectStoreCommittedError(
            "post-publish", path=new_path, project_id="x", revision=1)
    ctl._store.save_as = committed_bad
    try:
        ctl.save_as(os.path.join(folder, "bad.subflow"))
        raise AssertionError("كان لازم يظهر خطأ ملتزم")
    except ps.ProjectStoreCommittedError:
        pass
    assert ctl.path.endswith("src2.subflow") and ctl.is_dirty
    ctl.close(flush=False)


class ProjectControllerTests(unittest.TestCase):
    pass


for _name, _fn in list(globals().items()):
    if _name.startswith("test_") and callable(_fn):
        setattr(ProjectControllerTests, _name, staticmethod(_fn))
del _name, _fn

