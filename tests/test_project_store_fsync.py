# -*- coding: utf-8 -*-
"""الـfsync على مقبض مفتوح للكتابة فقط.

على ويندوز fsync على مقبض مفتوح للقراءة فقط بيرجع bad file descriptor،
وده اللي وقّع snapshot_project في CI. الاختبارين دول بيفشلوا على الكود
القديم: الأول بيمسك إن الملف اتفتح "rb" قبل الـfsync، والتاني بيتأكد إن
غياب القدرة على الفتح للكتابة بيتخطى بهدوء بدل ما اللقطة تفشل.
"""
import builtins
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import project_store as ps  # noqa: E402


def sample_project():
    return ps.Project(
        name="snapshot", source_lang="en", target_lang="ar",
        segments=[ps.Segment(0, 0, 1000, "Hello", "أهلاً")])


def test_the_snapshot_fsyncs_only_a_handle_opened_for_writing():
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "a.subflow")
    modes = {}
    synced = []
    real_open, real_fsync = builtins.open, os.fsync

    def tracking_open(file, mode="r", *args, **kwargs):
        handle = real_open(file, mode, *args, **kwargs)
        try:
            modes[handle.fileno()] = mode
        except OSError:
            pass
        return handle

    def tracking_fsync(descriptor):
        synced.append(modes.get(descriptor, "?"))
        return real_fsync(descriptor)

    with ps.ProjectStore(path) as store:
        store.save(sample_project())
        builtins.open, os.fsync = tracking_open, tracking_fsync
        try:
            result = store.snapshot_project(sample_project(), generation=4)
        finally:
            builtins.open, os.fsync = real_open, real_fsync
    assert os.path.isfile(result["path"])
    assert synced, "the snapshot fsynced nothing"
    assert "rb" not in synced, "fsync on a read-only handle: %r" % (synced,)
    assert all(("+" in mode) or mode.startswith(("w", "a")) for mode in synced), synced


def test_a_snapshot_still_lands_when_the_file_cannot_be_opened_for_writing():
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "a.subflow")
    real_open = builtins.open

    def read_only_medium(file, mode="r", *args, **kwargs):
        if mode == "rb+":
            raise PermissionError("read-only medium")
        return real_open(file, mode, *args, **kwargs)

    with ps.ProjectStore(path) as store:
        store.save(sample_project())
        builtins.open = read_only_medium
        try:
            result = store.snapshot_project(sample_project(), generation=1)
        finally:
            builtins.open = real_open
    assert os.path.isfile(result["path"])
    with ps.ProjectStore.open_autosave(path) as snapshot:
        assert snapshot.load().name == "snapshot"
