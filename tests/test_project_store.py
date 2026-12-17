# -*- coding: utf-8 -*-
"""اختبارات ملف المشروع: round-trip، تلف، قتل وسط الحفظ، مسارات عربية."""
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest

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


def _insert_job(store, job_id, seq, state):
    with store._db:
        store._db.execute(
            "INSERT INTO jobs(job_id, seq, kind, input_path, settings,"
            " state, attempt_id, attempt_count, checkpoint, outputs,"
            " error, created_at, updated_at, started_at, finished_at)"
            " VALUES (?, ?, 'file', ?, '{}', ?, 'att-1', 2, '{}',"
            " '[\"old\"]', 'x', 1, 2, 1, NULL)",
            (job_id, seq, job_id + ".mp4", state))
        store._db.execute(
            "INSERT INTO job_attempts(attempt_id, job_id, attempt_no,"
            " state, started_at) VALUES (?, ?, 1, 'running', 1)",
            ("att-" + job_id, job_id))


def test_create_new_identity_and_refuses_existing():
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "new.subflow")
    project = sample_project()
    project.project_id = "old-id"
    project.revision = 99
    with ps.ProjectStore.create(path, project) as store:
        assert store.project_id and store.project_id != "old-id"
        assert store.revision == 1
        assert store.load().segments[0].target_text == "أهلاً"
        assert store._db.execute(
            "PRAGMA user_version").fetchone()[0] == ps.SCHEMA_VERSION
    assert project.project_id == "old-id" and project.revision == 99
    try:
        ps.ProjectStore.create(path)
        raise AssertionError("create فوق موجود كان لازم يترفض")
    except ps.ProjectStoreError:
        pass
    empty = os.path.join(folder, "empty.subflow")
    with ps.ProjectStore.create(empty) as store:
        assert store.revision == 0 and store.load().segments == []


def test_create_overwrite_corrupt_and_failure_keeps_destination():
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "bad.subflow")
    with open(path, "wb") as fh:
        fh.write(b"corrupt" * 20)
    with ps.ProjectStore.create(path, sample_project(),
                                overwrite=True) as store:
        assert store.load().name == "مشروع تجريبي"
    before = open(path, "rb").read()
    bad = sample_project()
    bad.settings["api_key"] = "nope"
    try:
        ps.ProjectStore.create(path, bad, overwrite=True)
        raise AssertionError("سر كان لازم يترفض")
    except ps.ProjectStoreError:
        pass
    assert open(path, "rb").read() == before
    try:
        ps.ProjectStore.create(folder, overwrite=True)
        raise AssertionError("مجلد كوجهة كان لازم يترفض")
    except ps.ProjectStoreError:
        pass


def test_save_as_new_identity_jobs_and_original_untouched():
    folder = tempfile.mkdtemp()
    src = os.path.join(folder, "src.subflow")
    dst = os.path.join(folder, "dst.subflow")
    project = sample_project()
    with ps.ProjectStore.create(src, project) as store:
        _insert_job(store, "queued-1", 1, "queued")
        _insert_job(store, "running-1", 2, "running")
        _insert_job(store, "completed-1", 3, "completed")
        _insert_job(store, "failed-1", 4, "failed")
        _insert_job(store, "cancelled-1", 5, "cancelled")
        loaded = store.load()
        with store.save_as(dst, loaded, include_jobs=True) as copy_store:
            assert copy_store.project_id != store.project_id
            assert copy_store.revision == 1
            copied = copy_store.load()
            assert copied.segments[1].target_text == "بالعالم"
            assert copied.styles[0].definition["font"] == "Cairo"
            assert copied.settings == {"engine": "hy-mt3", "burn": True}
            assert copied.ui_state["cursor_idx"] == 1
            assert copied.media.rel_path == "فيديو.mp4"
            jobs = copy_store._db.execute(
                "SELECT job_id, state, attempt_id, attempt_count,"
                " checkpoint, outputs, error FROM jobs"
                " ORDER BY seq").fetchall()
            # queued فقط، بلا مخرجات/نقطة تحقق خارجية تُعرض كموجودة
            assert [j[1:] for j in jobs] == [
                ("queued", None, 0, "{}", "[]", "")]
            assert jobs[0][0] != "queued-1"  # ID جديد
            assert copy_store._db.execute(
                "SELECT COUNT(*) FROM job_attempts").fetchone()[0] == 0
        assert store.path == src and store.load().name == "مشروع تجريبي"
        try:
            store.save_as(dst, loaded)
            raise AssertionError("save_as فوق موجود كان لازم يترفض")
        except ps.ProjectStoreError:
            pass
        dst2 = os.path.join(folder, "dst2.subflow")
        with store.save_as(dst2, loaded) as no_jobs:
            assert no_jobs._db.execute(
                "SELECT COUNT(*) FROM jobs").fetchone()[0] == 0


def test_save_as_locked_destination_failure_keeps_both():
    folder = tempfile.mkdtemp()
    src = os.path.join(folder, "src.subflow")
    dst = os.path.join(folder, "dst.subflow")
    with open(dst, "wb") as fh:
        fh.write(b"locked-original")
    real_replace = ps.os.replace

    def locked_replace(a, b):
        raise PermissionError("locked")

    with ps.ProjectStore.create(src, sample_project()) as store:
        ps.os.replace = locked_replace
        try:
            store.save_as(dst, store.load(), overwrite=True)
            raise AssertionError("قفل الوجهة كان لازم يفشل")
        except ps.ProjectStoreError:
            pass
        finally:
            ps.os.replace = real_replace
        assert store.load().name == "مشروع تجريبي"
    assert open(dst, "rb").read() == b"locked-original"
    assert not [n for n in os.listdir(folder) if ".tmp-" in n]
    try:
        ps.ProjectStore._verify_file(dst)
        raise AssertionError("verify لملف تالف كان لازم يفشل")
    except ps.ProjectStoreError:
        pass


def test_save_as_alias_and_fsync_failure_keep_destination():
    folder = tempfile.mkdtemp()
    src = os.path.join(folder, "src.subflow")
    alias = os.path.join(folder, "alias.subflow")
    dst = os.path.join(folder, "dst.subflow")
    with open(dst, "wb") as fh:
        fh.write(b"destination-before")
    with ps.ProjectStore.create(src, sample_project()) as store:
        try:
            os.symlink(src, alias)
        except (OSError, NotImplementedError):
            alias = None  # Windows بلا صلاحية symlink: بقية الاختبار تعمل
        if alias is not None:
            try:
                store.save_as(alias, store.load(), overwrite=True)
                raise AssertionError("alias للمصدر كان لازم يترفض")
            except ps.ProjectStoreError:
                pass
        real_fsync = ps.os.fsync

        def failing_fsync(fd):
            raise OSError("fsync injected failure")

        ps.os.fsync = failing_fsync
        try:
            store.save_as(dst, store.load(), overwrite=True)
            raise AssertionError("فشل fsync كان لازم يوقف النشر")
        except OSError:
            pass
        finally:
            ps.os.fsync = real_fsync
        assert store.load().name == "مشروع تجريبي"
    assert open(dst, "rb").read() == b"destination-before"
    assert not [n for n in os.listdir(folder) if ".tmp-" in n]


def test_save_failure_does_not_mutate_project_before_commit():
    path = os.path.join(tempfile.mkdtemp(), "p.subflow")
    project = sample_project()
    project.project_id = "keep-id"
    project.revision = 7
    project.segments.append(ps.Segment(0, 3000, 4000, "dup", "مكرر"))
    with ps.ProjectStore(path) as store:
        try:
            store.save(project)
            raise AssertionError("idx مكرر كان لازم يفشل")
        except Exception:
            pass
    assert project.project_id == "keep-id" and project.revision == 7


def test_no_clobber_zero_file_race_and_uri_chars():
    folder = tempfile.mkdtemp()
    # "?" ممنوع في أسماء ملفات Windows؛ "#%" قانونيان هناك وما زالا
    # يختبران ترميز URI. على POSIX نختبر "?#%" كاملة.
    uri_chars = "#%" if os.name == "nt" else "?#%"
    zero = os.path.join(folder, "zero%s.subflow" % uri_chars)
    open(zero, "wb").close()
    try:
        ps.ProjectStore.create(zero, sample_project())
        raise AssertionError("ملف صفر موجود كان لازم يترفض")
    except ps.ProjectStoreError:
        pass
    assert os.path.getsize(zero) == 0
    # مسار URI الخاص نفسه يعمل عند إنشاء المشروع وverify URI
    weird = os.path.join(folder, "weird%s.subflow" % uri_chars)
    with ps.ProjectStore.create(weird, sample_project()) as store:
        assert store.load().name == "مشروع تجريبي"
    # سباق: هدف يظهر لحظة النشر لا يُستبدل
    src = os.path.join(folder, "src.subflow")
    dst = os.path.join(folder, "race.subflow")
    real_link = ps.os.link
    def racing_link(a, b):
        with open(b, "wb") as fh:
            fh.write(b"racer")
        return real_link(a, b)
    with ps.ProjectStore.create(src, sample_project()) as store:
        ps.os.link = racing_link
        try:
            store.save_as(dst, store.load())
            raise AssertionError("هدف السباق كان لازم يترفض")
        except ps.ProjectStoreError:
            pass
        finally:
            ps.os.link = real_link
    assert open(dst, "rb").read() == b"racer"


def test_committed_error_after_publish_and_dir_fsync_io():
    folder = tempfile.mkdtemp()
    src = os.path.join(folder, "src.subflow")
    dst = os.path.join(folder, "dst.subflow")
    real_verify = ps.ProjectStore._verify_file
    calls = {"n": 0}
    def flaky_verify(path):
        calls["n"] += 1
        if calls["n"] > 1:  # temp يعدي، ما بعد النشر يفشل
            raise ps.ProjectStoreError("verify injected")
        return real_verify(path)
    with ps.ProjectStore.create(src, sample_project()) as store:
        ps.ProjectStore._verify_file = classmethod(
            lambda cls, path: flaky_verify(path))
        try:
            store.save_as(dst, store.load())
            raise AssertionError("فشل ما بعد النشر كان لازم يظهر ملتزمًا")
        except ps.ProjectStoreCommittedError as exc:
            assert exc.committed and exc.path == dst and exc.project_id
        finally:
            ps.ProjectStore._verify_file = real_verify
    assert os.path.exists(dst)  # ملتزم فعلًا لا فشل عادي
    # fsync مجلد: على POSIX خطأ I/O حقيقي لا يُبتلع. على Windows فتح
    # المجلد نفسه غير مدعوم (EACCES/EPERM) ويُتخطى عمدًا قبل fsync،
    # فنثبّت هذا العقد بدل توقع خطأ لن يصل إليه الكود.
    if os.name == "nt":
        real_open = ps.os.open
        ps.os.open = lambda *a, **kw: (_ for _ in ()).throw(
            PermissionError(13, "directory open unsupported"))
        try:
            assert ps.ProjectStore._fsync_dir(folder) is None
        finally:
            ps.os.open = real_open
    else:
        real_fsync = ps.os.fsync
        ps.os.fsync = lambda fd: (_ for _ in ()).throw(OSError(5, "io"))
        try:
            try:
                ps.ProjectStore._fsync_dir(folder)
                raise AssertionError("خطأ fsync مجلد كان لازم يظهر")
            except ps.ProjectStoreError:
                pass
        finally:
            ps.os.fsync = real_fsync


def test_fsync_file_opens_writable_for_windows():
    # Windows: fsync على handle قراءة فقط (rb) يفشل؛ لازم r+b.
    # نثبّت وضع الفتح نفسه (يعمل على كل منصة، ومنها CI Windows)،
    # وعلى POSIX نحاكي دلالات Windows: fsync يرفض fd بوضع O_RDONLY.
    import builtins
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "fsync.subflow")
    with open(path, "wb") as fh:
        fh.write(b"payload")
    modes = []
    real_open = builtins.open

    def recording_open(file, mode="r", *args, **kwargs):
        if os.fspath(file) == path:
            modes.append(mode)
        return real_open(file, mode, *args, **kwargs)

    builtins.open = recording_open
    try:
        ps.ProjectStore._fsync_file(path)
    finally:
        builtins.open = real_open
    assert modes == ["r+b"], modes
    try:
        import fcntl
    except ImportError:
        return  # Windows: تثبيت الوضع أعلاه هو الحارس
    real_fsync = ps.os.fsync

    def windows_like_fsync(fd):
        import stat
        # المجلدات مستثناة: _fsync_dir يُتخطى أصلًا على Windows.
        if (fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE == os.O_RDONLY
                and not stat.S_ISDIR(os.fstat(fd).st_mode)):
            raise OSError(22, "fsync on read-only handle (Windows)")
        return real_fsync(fd)

    ps.os.fsync = windows_like_fsync
    try:
        dst = os.path.join(folder, "created.subflow")
        with ps.ProjectStore.create(dst, sample_project()) as store:
            assert store.load().name == "مشروع تجريبي"
    finally:
        ps.os.fsync = real_fsync


class ProjectStoreTests(unittest.TestCase):
    pass


for _name, _fn in list(globals().items()):
    if _name.startswith("test_") and callable(_fn):
        setattr(ProjectStoreTests, _name, staticmethod(_fn))
del _name, _fn


if __name__ == "__main__":
    names = sorted(n for n in globals() if n.startswith("test_"))
    for name in names:
        globals()[name]()
        print("PASS", name)
    print("%d/%d" % (len(names), len(names)))
