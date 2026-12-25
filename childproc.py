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


def kill_tree(proc, grace=5.0):
    """بيموّت الأمر وكل اللي طلّعه معاه. مسار واحد لكل العمليات في البرنامج."""
    if proc is None:
        return
    try:
        if WINDOWS:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                           creationflags=NO_WINDOW, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=15)
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except Exception:
        diag.swallowed()          # ماتت لوحدها بين السطر اللي فوق واللي بعده
    try:
        proc.wait(grace)
        return
    except Exception:
        diag.swallowed()
    try:
        if WINDOWS:
            proc.kill()
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except Exception:
        diag.swallowed()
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
        proc = subprocess.Popen(command, **spawn_kwargs(env=env, cwd=cwd, **extra))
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
