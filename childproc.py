# -*- coding: utf-8 -*-
"""The one owner of a child process: it sets the group and kills the group.

A child spawned without its own process group cannot be killed as a tree. On
POSIX `terminate()` on the parent leaves the grandchildren running - demucs
starts another Python, ffmpeg's encoder can be its own process - so the work is
cancelled, the window says so, and the processor keeps burning in the
background. On Windows there is no such group, so the stop goes through
`taskkill /T`, which walks the tree.

That is why the group is the fix and the bookkeeping is not: a registry that
remembers every child but kills only the one it spawned has centralised the
bookkeeping and kept the leak.

Scope, not a module-level registry. A single registry that outlives a run is
the next bug: a stop for the old run kills the new one's children. A `Scope`
is created per run (per job, per preview, per download) and thrown away with
it, so `stop()` can only reach the work that belongs to that scope.
"""
import os
import signal
import subprocess

import diag

WINDOWS = os.name == "nt"
NO_WINDOW = 0x08000000 if WINDOWS else 0
NEW_GROUP = 0x00000200 if WINDOWS else 0        # CREATE_NEW_PROCESS_GROUP


def spawn_flags():
    """العلامات اللي بتخلي الطفل في مجموعة خاصة بيه: من غيرها مفيش شجرة تتقتل."""
    return NO_WINDOW | NEW_GROUP


def spawn_kwargs(env=None, cwd=None, **extra):
    """الكلمات اللي كل نداء Popen لازم يعديها عشان العملية تبقى قابلة للقتل كشجرة.

    `start_new_session` على POSIX هو اللي بيعمل المجموعة اللي `killpg` بيلاقيها.
    على ويندوز المجموعة مالهاش نفس المعنى، والقتل بيمشي بـ`taskkill /T`.
    """
    kwargs = {
        "creationflags": spawn_flags(),
        "start_new_session": not WINDOWS,
        "env": env,
        "cwd": cwd,
    }
    kwargs.update(extra)
    return kwargs


def spawn(command, env=None, cwd=None, **extra):
    """Popen + هوية المجموعة بتتسجّل عند الولادة.

    القتل بييجي بعدين، وساعتها الأب ممكن يكون مات خلاص: getpgid على pid ميت
    بيرمي ProcessLookupError، والرمي المبلوع كان بيسيب الابن التاني شغال. فالهوية
    (pgid على POSIX، Job Object على ويندوز) بتتاخد هنا، وقت ما الطفل لسه حي.
    """
    return remember_group(subprocess.Popen(command, **spawn_kwargs(env=env, cwd=cwd, **extra)))


def remember_group(proc):
    """تسجيل هوية المجموعة لعملية اتعملت Popen بره spawn (زي بديل بيتحقن في تست).

    من غير التسجيل ده، القتل بيحل المجموعة وقت القتل - وساعتها الأب ممكن يكون
    مات، وgetpgid بيرمي، والرمي المبلوع كان بيسيب الشجرة شغالة.
    """
    if proc is None:
        return proc
    if WINDOWS:
        if getattr(proc, "tree_job", None) is None:
            proc.tree_job = _job_for(proc)
    else:
        try:
            proc.tree_pgid = os.getpgid(proc.pid)
        except OSError:
            proc.tree_pgid = None
    return proc


def _job_for(proc):
    """Job Object بمحدودية «اقتل الكل لما يتقفل»: بيموت الشجرة حتى لو الأب مات."""
    try:
        import ctypes
        from ctypes import wintypes

        class Basic(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64),
                        ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD),
                        ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t),
                        ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t),
                        ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class Extended(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", Basic),
                        ("IoInfo", ctypes.c_uint64 * 6),
                        ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t),
                        ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            return None
        limits = Extended()
        limits.BasicLimitInformation.LimitFlags = 0x2000      # KILL_ON_JOB_CLOSE
        if not kernel32.SetInformationJobObject(job, 9, ctypes.byref(limits),
                                                ctypes.sizeof(limits)):
            kernel32.CloseHandle(job)
            return None
        if not kernel32.AssignProcessToJobObject(job, int(proc._handle)):  # noqa: SLF001
            kernel32.CloseHandle(job)
            return None
        return job
    except Exception:
        diag.swallowed()
        return None


class KillFailed(RuntimeError):
    """القتل ما اتعملش. النداء اللي فوق لازم يشوف ده، مش يتقال له إنه نجح."""


def kill_tree(proc, grace=5.0):
    """بيموّت الأمر وكل اللي طلّعه معاه، بالهوية اللي اتسجلت وقت الولادة."""
    if proc is None:
        return
    if WINDOWS:
        job = getattr(proc, "tree_job", None)
        if not job:
            # مفيش Job مسجّل: taskkill محتاج الأب حي، وده بالظبط الحالة اللي بتفشل.
            # بنقولها بدل ما ننادي قتل ممكن يرجع بنجاح والأبناء لسه عايشين.
            raise KillFailed("no job object was recorded for pid %d at spawn, so its "
                             "tree cannot be killed" % proc.pid)
        try:
            import ctypes
            ctypes.WinDLL("kernel32", use_last_error=True).CloseHandle(job)
        except Exception as error:
            raise KillFailed("the job object of pid %d could not be closed: %s"
                             % (proc.pid, error))
        return
    pgid = getattr(proc, "tree_pgid", None)
    if pgid is None:
        # مفيش هوية مسجّلة: بنقولها، مش بنقتل الأب وندّي انطباع إن الشجرة ماتت.
        raise KillFailed("the process group of pid %d was never recorded at spawn"
                         % proc.pid)
    try:
        os.killpg(pgid, signal.SIGKILL)
    except ProcessLookupError:
        return                    # المجموعة خلصت خلاص: ده نجاح مش خطأ
    except OSError as error:
        raise KillFailed("the process group %d could not be killed: %s" % (pgid, error))
    try:
        proc.wait(grace)
    except Exception:
        diag.swallowed()


class Scope(object):
    """الأطفال اللي بتخص شغل واحد. بيتعمل مع الشغل وبيتموت معاه.

    كل `spawn` بيسجّل العملية هنا، و`stop` بيموّت كل اللي اتسجّل - واللي
    طلّعوه معاهم. مفيش حالة مشتركة بين سكوبين، فإلغاء تشغيل قديم ما بيلمسش
    تشغيل جديد بدأ بعده.
    """

    def __init__(self):
        self._procs = []

    def spawn(self, command, env=None, cwd=None, **extra):
        proc = spawn(command, env=env, cwd=cwd, **extra)
        self._procs.append(proc)
        self._forget_dead()
        return proc

    def _forget_dead(self):
        self._procs = [p for p in self._procs if p.poll() is None]

    def alive(self):
        self._forget_dead()
        return bool(self._procs)

    def pids(self):
        self._forget_dead()
        return [p.pid for p in self._procs]

    def stop(self):
        """بيموّت الشجرة بتاعت كل عملية في السكوب، ويفضّي السكوب."""
        procs, self._procs = self._procs, []
        for proc in procs:
            kill_tree(proc)
        return len(procs)
