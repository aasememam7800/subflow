# -*- coding: utf-8 -*-
"""اختبارات ملف المشروع: round-trip، تلف، قتل وسط الحفظ، مسارات عربية."""
import os
import sqlite3
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import project_store as ps  # noqa: E402


def sample_project():
    return ps.Project(
        name="مشروع تجريبي", source_lang="en", target_lang="ar",
        dialect="egyptian", content_type="drama",
        media=ps.Media(rel_path="فيديو.mp4", abs_path="/tmp/فيديو.mp4",
                       size_bytes=123, duration_ms=60000, fingerprint="abc"),
        segments=[ps.Segment(0, 0, 1500, "Hello", "أهلاً", "Default", -0.12),
                  ps.Segment(1, 1500, 3000, "World", "بالعالم")],
        styles=[ps.Style("Default", {"font": "Cairo", "size": 24})],
        settings={"engine": "hy-mt3", "burn": True},
        pipeline=[ps.PipelineStep("extract", "done", 42000, "vocals.wav"),
                  ps.PipelineStep("transcribe", "done", 9000, "541 سطر")],
        ui_state={"cursor_idx": 1, "scroll": 0.5})


def test_round_trip_arabic_path():
    folder = tempfile.mkdtemp(prefix="مشاريع-")
    path = os.path.join(folder, "مشروعي.subflow")
    with ps.ProjectStore(path) as store:
        store.save(sample_project())
    with ps.ProjectStore(path) as store:
        loaded = store.load()
    assert loaded.name == "مشروع تجريبي"
    assert (loaded.source_lang, loaded.target_lang, loaded.dialect) == \
        ("en", "ar", "egyptian")
    assert loaded.media.rel_path == "فيديو.mp4"
    assert [s.target_text for s in loaded.segments] == ["أهلاً", "بالعالم"]
    assert loaded.segments[0].confidence == -0.12
    assert loaded.styles[0].definition["font"] == "Cairo"
    assert loaded.settings == {"engine": "hy-mt3", "burn": True}
    assert loaded.ui_state["cursor_idx"] == 1
    # كل خطوات pipeline موجودة بالترتيب، غير المحفوظة pending.
    assert [p.name for p in loaded.pipeline] == list(ps.PIPELINE_STEPS)
    assert loaded.pipeline[0].output == "vocals.wav"
    assert loaded.pipeline[-1].state == "pending"


def test_dirty_segments_incremental():
    path = os.path.join(tempfile.mkdtemp(), "p.subflow")
    with ps.ProjectStore(path) as store:
        store.save(sample_project())
        store.save_dirty_segments(
            [ps.Segment(1, 1500, 3100, "World", "يا عالم")])
        loaded = store.load()
    assert loaded.segments[1].target_text == "يا عالم"
    assert loaded.segments[0].target_text == "أهلاً"


def test_corrupt_file_rejected():
    path = os.path.join(tempfile.mkdtemp(), "bad.subflow")
    with open(path, "wb") as fh:
        fh.write(b"not a sqlite file at all" * 10)
    try:
        ps.ProjectStore(path)
    except ps.ProjectStoreError:
        return
    raise AssertionError("الملف التالف كان لازم يترفض")


def test_kill_mid_transaction_keeps_old_data():
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "p.subflow")
    with ps.ProjectStore(path) as store:
        store.save(sample_project())
    code = (
        "import sqlite3, time\n"
        "db = sqlite3.connect(%r)\n"
        "db.execute('BEGIN')\n"
        "db.execute(\"UPDATE segments SET target_text='نص مقطوع'\")\n"
        "time.sleep(30)\n" % path)
    proc = subprocess.Popen([sys.executable, "-c", code])
    proc.wait(timeout=2) if False else None
    import time
    time.sleep(0.7)
    proc.kill()
    proc.wait()
    with ps.ProjectStore(path) as store:
        loaded = store.load()
    assert loaded.segments[0].target_text == "أهلاً"


def test_autosave_snapshot_and_recovery():
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "p.subflow")
    with ps.ProjectStore(path) as store:
        store.save(sample_project())
        auto = store.autosave_snapshot()
        assert os.path.isfile(auto)
        assert not os.path.exists(auto + ".tmp")
    recovered = ps.ProjectStore.open_autosave(path)
    assert recovered is not None
    assert recovered.load().name == "مشروع تجريبي"
    recovered.close()
    assert ps.ProjectStore.open_autosave(
        os.path.join(folder, "none.subflow")) is None


def test_migration_creates_bak_and_newer_version_rejected():
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "old.subflow")
    db = sqlite3.connect(path)  # ملف v0 فارغ قبل المخطط
    db.execute("CREATE TABLE dummy (x)")
    db.commit()
    db.close()
    with ps.ProjectStore(path) as store:
        store.save(sample_project())
    assert os.path.isfile(path + ".bak")
    db = sqlite3.connect(path)
    db.execute("PRAGMA user_version = 99")
    db.commit()
    db.close()
    try:
        ps.ProjectStore(path)
    except ps.ProjectStoreError:
        return
    raise AssertionError("إصدار أحدث كان لازم يترفض")


def test_secrets_and_bad_times_rejected():
    path = os.path.join(tempfile.mkdtemp(), "p.subflow")
    project = sample_project()
    project.settings["api_key"] = "should-not-save"
    with ps.ProjectStore(path) as store:
        try:
            store.save(project)
            raise AssertionError("مفتاح API كان لازم يترفض")
        except ps.ProjectStoreError:
            pass
        project.settings = {}
        project.segments = [ps.Segment(0, 2000, 1000, "x", "y")]
        try:
            store.save(project)
            raise AssertionError("زمن معكوس كان لازم يترفض")
        except ps.ProjectStoreError:
            pass


def test_resolve_media_relative_missing_and_fingerprint():
    folder = tempfile.mkdtemp()
    media_path = os.path.join(folder, "clip.mp4")
    with open(media_path, "wb") as fh:
        fh.write(b"x" * 5000)
    project = sample_project()
    project.media = ps.Media(
        rel_path="clip.mp4", abs_path="/nope/clip.mp4",
        size_bytes=5000, duration_ms=1000,
        fingerprint=ps.media_fingerprint(media_path))
    path = os.path.join(folder, "p.subflow")
    with ps.ProjectStore(path) as store:
        store.save(project)
        assert store.resolve_media(project) == media_path
        project.media.rel_path = "gone.mp4"
        assert store.resolve_media(project) is None  # يفتح نصيًا بلا ميديا
        assert store.resolve_media(project, search_dirs=[folder]) == media_path


if __name__ == "__main__":
    names = sorted(n for n in globals() if n.startswith("test_"))
    for name in names:
        globals()[name]()
        print("PASS", name)
    print("%d/%d" % (len(names), len(names)))
