# -*- coding: utf-8 -*-
"""طابور محفوظ: ترحيل v1، انقطاع، تزامن، نشر ذري."""
import hashlib
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import job_queue as jq  # noqa: E402
import project_store as store_mod  # noqa: E402

# Fixture مجمدة لمخطط v1 كما شُحن في PR #12؛ لا تُحدّث مع المخطط الحالي.
_SCHEMA_V1_FIXTURE = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE media (id INTEGER PRIMARY KEY CHECK (id = 1),
    rel_path TEXT NOT NULL DEFAULT '', abs_path TEXT NOT NULL DEFAULT '',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    fingerprint TEXT NOT NULL DEFAULT '');
CREATE TABLE segments (idx INTEGER PRIMARY KEY,
    start_ms INTEGER NOT NULL, end_ms INTEGER NOT NULL,
    source_text TEXT NOT NULL DEFAULT '', target_text TEXT NOT NULL DEFAULT '',
    style TEXT NOT NULL DEFAULT '', confidence REAL,
    CHECK (end_ms >= start_ms));
CREATE TABLE styles (name TEXT PRIMARY KEY, definition TEXT NOT NULL DEFAULT '{}');
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE pipeline (name TEXT PRIMARY KEY, state TEXT NOT NULL DEFAULT 'pending',
    elapsed_ms INTEGER NOT NULL DEFAULT 0, output TEXT NOT NULL DEFAULT '');
CREATE TABLE ui_state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def _raises(fn):
    try:
        fn()
    except jq.JobQueueError:
        return True
    return False


def test_migration_from_v1_fixture_keeps_data_and_bak():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "قديم.subflow")
        db = sqlite3.connect(path)
        db.executescript(_SCHEMA_V1_FIXTURE)
        db.execute("INSERT INTO meta VALUES ('project_id', 'abc123')")
        db.execute("INSERT INTO meta VALUES ('min_reader_version', '1')")
        db.execute("INSERT INTO segments VALUES (0, 0, 1000, 'أصلي', 'x', '', NULL)")
        db.execute("PRAGMA user_version = 1")
        db.commit(); db.close()

        with store_mod.ProjectStore(path) as store:
            assert store.project_id == "abc123"
            assert store.load().segments[0].source_text == "أصلي"
            version = store._db.execute("PRAGMA user_version").fetchone()[0]
            assert version == 2
            tables = {r[0] for r in store._db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            assert {"jobs", "job_attempts"} <= tables
        assert os.path.isfile(path + ".bak")
        bak = sqlite3.connect(path + ".bak")
        assert bak.execute("PRAGMA user_version").fetchone()[0] == 1
        bak.close()
        # فتح ثانٍ لا يعيد الترحيل ولا يمس .bak
        bak_mtime = os.path.getmtime(path + ".bak")
        with jq.JobQueue(path) as queue:
            assert queue.list() == []
        assert os.path.getmtime(path + ".bak") == bak_mtime


def test_transitions_and_invalid_moves():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "p.subflow")
        with jq.JobQueue(path) as q:
            jid = q.enqueue("/in/a.mp4", {"target_lang": "ar"})
            assert q.get(jid).state == "queued"
            assert _raises(lambda: q.complete(jid, "x" * 32))
            assert _raises(lambda: q.requeue(jid))
            job = q.claim_next("w1")
            assert job.job_id == jid and job.state == "running"
            assert job.attempt_id and job.attempt_count == 1
            assert q.claim_next("w2") is None       # لا عامل ثانٍ
            assert _raises(lambda: q.checkpoint(jid, "0" * 32, {}))
            q.checkpoint(jid, job.attempt_id, {"step": "transcribe"})
            done = q.complete(jid, job.attempt_id, [{"path": "/out/a.srt"}])
            assert done.state == "completed" and done.outputs
            assert q.claim(jid) is None
            assert _raises(lambda: q.cancel(jid))
            assert _raises(lambda: q.enqueue("/in/b.mp4", {"api_key": "x"}))


def test_running_committed_before_external_effect():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "p.subflow")
        with jq.JobQueue(path) as q:
            jid = q.enqueue("/in/a.mp4")
            job = q.claim_next("w1")
            # اتصال مستقل يرى running والمحاولة: ملتزمة قبل أي عمل خارجي
            other = sqlite3.connect(path)
            assert other.execute(
                "SELECT state, attempt_id FROM jobs WHERE job_id=?",
                (jid,)).fetchone() == ("running", job.attempt_id)
            assert other.execute(
                "SELECT state FROM job_attempts WHERE attempt_id=?",
                (job.attempt_id,)).fetchone() == ("running",)
            other.close()


def test_startup_interrupts_without_autostart_then_explicit_requeue():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "p.subflow")
        with jq.JobQueue(path) as q:
            jid = q.enqueue("/in/a.mp4")
            first = q.claim_next("w1")
            q.checkpoint(jid, first.attempt_id, {"step": "translate"})
        with jq.JobQueue(path) as q:                # إقلاع جديد
            assert q.recovered == [jid]
            job = q.get(jid)
            assert job.state == "interrupted"
            assert job.checkpoint == {"step": "translate"}
            assert q.claim_next("w2") is None       # لا بدء تلقائي
            q.requeue(jid)
            second = q.claim_next("w2")
            assert second.attempt_id != first.attempt_id
            assert second.attempt_count == 2
            db = sqlite3.connect(path)
            states = [r[0] for r in db.execute(
                "SELECT state FROM job_attempts ORDER BY attempt_no")]
            assert states == ["interrupted", "running"]
            db.close()


def test_killed_worker_job_interrupted_on_next_startup():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "p.subflow")
        with jq.JobQueue(path) as q:
            jid = q.enqueue("/in/a.mp4")
        script = ("import os, sys; sys.path.insert(0, %r)\n"
                  "import job_queue as jq\n"
                  "q = jq.JobQueue(%r, recover_on_startup=False)\n"
                  "assert q.claim_next('w') is not None\n"
                  "os._exit(3)\n" % (HERE, path))
        assert subprocess.run([sys.executable, "-c", script]).returncode == 3
        with jq.JobQueue(path) as q:
            assert q.recovered == [jid]
            assert q.get(jid).state == "interrupted"


def test_concurrent_claims_exactly_one_worker_per_job():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "p.subflow")
        with jq.JobQueue(path) as q:
            ids = [q.enqueue("/in/%d.mp4" % i) for i in range(2)]
        barrier = threading.Barrier(4)
        results, lock = [], threading.Lock()

        def worker(n):
            with jq.JobQueue(path, recover_on_startup=False) as q:
                barrier.wait()
                job = q.claim_next("w%d" % n)
                with lock:
                    results.append(job.job_id if job else None)
        threads = [threading.Thread(target=worker, args=(i,))
                   for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        claimed = [r for r in results if r]
        assert sorted(claimed) == sorted(ids)       # مهمتان، عامل لكل واحدة
        assert results.count(None) == 2


def test_cancel_running_rejects_worker_completion():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "p.subflow")
        with jq.JobQueue(path) as q:
            jid = q.enqueue("/in/a.mp4")
            job = q.claim_next("w1")
            assert q.cancel(jid).state == "cancelled"
            assert _raises(lambda: q.complete(jid, job.attempt_id))
            assert _raises(lambda: q.checkpoint(jid, job.attempt_id, {}))
            q.requeue(jid)
            assert q.claim_next("w2").attempt_count == 2


def test_publish_outputs_verified_atomic_and_recorded():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "p.subflow")
        final = os.path.join(tmp, "out", "a.srt")
        os.makedirs(os.path.dirname(final))
        with open(final, "w", encoding="utf-8") as fh:
            fh.write("قديم")
        with jq.JobQueue(path) as q:
            jid = q.enqueue("/in/a.mp4")
            job = q.claim_next("w1")
            temp_dir = q.attempt_temp_dir(jid, job.attempt_id, tmp)
            temp = os.path.join(temp_dir, "a.srt")
            with open(temp, "w", encoding="utf-8") as fh:
                fh.write("جديد")
            digest = hashlib.sha256("جديد".encode()).hexdigest()
            # بصمة خاطئة: النهائي لا يُلمس
            assert _raises(lambda: q.publish_outputs(
                jid, job.attempt_id,
                [{"temp": temp, "final": final, "sha256": "0" * 64}]))
            with open(final, encoding="utf-8") as fh:
                assert fh.read() == "قديم"
            outputs = q.publish_outputs(
                jid, job.attempt_id,
                [{"temp": temp, "final": final, "sha256": digest}])
            assert outputs[0]["sha256"] == digest
            assert not os.path.exists(temp)
            with open(final, encoding="utf-8") as fh:
                assert fh.read() == "جديد"
            assert q.get(jid).outputs == outputs
            assert q.complete(jid, job.attempt_id).state == "completed"


def test_snapshot_preserves_queue():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "p.subflow")
        with jq.JobQueue(path) as q:
            jid = q.enqueue("/in/a.mp4", {"target_lang": "ar"})
        with store_mod.ProjectStore(path) as store:
            store.snapshot_project(store_mod.Project(name="مشروع"))
        with jq.JobQueue(path + ".autosave", recover_on_startup=False) as q:
            jobs = q.list()
            assert [j.job_id for j in jobs] == [jid]
            assert jobs[0].state == "queued"
