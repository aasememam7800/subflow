# -*- coding: utf-8 -*-
"""عقد ProjectController: حدود ملكية، تحويل ذهابًا وإيابًا، dirty/flush."""
import ast
import os
import sys
import tempfile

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
