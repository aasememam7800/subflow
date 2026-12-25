# -*- coding: utf-8 -*-
"""حزمة فصل الموسيقى الاختيارية: تنزيل، تأكيد، واستبدال آمن.

البرنامج مش بينزل torch ولا demucs مع نفسه. المستخدم بيدوس زرار، والحزم
بتتنزل في فولدر مؤقت، بنتأكد إنها بتستورد، بنجرّب فصل حقيقي على ثانية صوت،
وبعدين بس بنحوّل الفولدر لمكانه. أي فشل في أي خطوة بيسيب البرنامج زي ما هو.

الملف ده من غير tkinter قصدًا، عشان الاختبارات تشغّله من غير واجهة.
"""

import json
import childproc
import diag
import math
import os
import shutil
import struct
import subprocess
import sys
import threading
import time
import traceback
import wave

# النسخ اللي اتجربت مع بعض. torch من PyPI على ويندوز نسخة CPU بس (مفيش CUDA).
PACKAGES = ("demucs==4.1.0", "torch==2.14.1")
NEED_FREE_MB = 900
FOLDER = "packages"
MARKER = "demucs-pack.json"
LOCK = "demucs-pack.lock"
# pip في _install_packages بيقعد لحد 5400 ثانية، فقفل ساعتين كان بيتلغى
# والقفل ده لسه شغال. بنرفعها لـ4 ساعات، والقفل بيتجدّد وهو شغال (Lock.touch).
STALE_LOCK_SECONDS = 14400

READY = "ready"
MODEL_MISSING = "model-missing"
MISSING = "missing"

# أسباب عدم القدرة على التجهيز
NO_PYTHON = "no-python"
NO_PIP = "no-pip"
WRONG_VERSION = "wrong-version"
FROZEN = "frozen"


def pack_dir(app_data):
    return os.path.join(app_data, FOLDER)


def temp_dir(app_data):
    return pack_dir(app_data) + ".new"


def marker_path(app_data):
    return os.path.join(app_data, MARKER)


def lock_path(app_data):
    return os.path.join(app_data, LOCK)


def read_marker(app_data):
    try:
        with open(marker_path(app_data), "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def model_ready(app_data):
    """العلامة بتقول إن تجربة الفصل نجحت. فولدر من غير علامة = تسطيب ما اكتملش."""
    folder = os.path.isdir(pack_dir(app_data))
    data = read_marker(app_data)
    if not folder:
        # تسطيب قديم في site-packages نفسه: مفيش فولدر ومفيش علامة
        return True
    if not data:
        return False
    return bool(data.get("model", False))


def state(app_data, available):
    """ready / model-missing / missing.

    available: دالة بتقول هل demucs بيتستورد فعلًا من الفولدر المشترك.
    الاستيراد لوحده مش كفاية: لازم العلامة تقول إن تجربة الفصل نجحت.
    """
    try:
        ok = bool(available())
    except Exception:
        ok = False
    data = read_marker(app_data)
    if ok and model_ready(app_data):
        return READY
    if os.path.isdir(pack_dir(app_data)) and data and not data.get("model", False):
        return MODEL_MISSING
    return MISSING


def _quick(cmd, timeout=60):
    try:
        done = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=timeout,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return done.returncode, (done.stdout or b"").decode("utf-8", "replace")
    except Exception as error:
        return 1, str(error)


def pip_prefix(python_exe, frozen=False, run=_quick, version=None):
    """أمر pip المناسب: نفس البايثون اللي شغّل البرنامج، مش أي بايثون على الجهاز.

    بيرجع (prefix, reason). reason فاضي يعني تمام.
    """
    if frozen:
        return [sys.executable, "--pip"], ""
    if not python_exe:
        return [], NO_PYTHON
    version = version if version is not None else sys.version_info[:2]
    if tuple(version) != (3, 11):
        return [], WRONG_VERSION
    code, _ = run([python_exe, "-m", "pip", "--version"])
    if code == 0:
        return [python_exe, "-m", "pip"], ""
    # النسخة المحمولة ممكن تكون بايثون مدمج من غير pip: بنجرب بايثون النظام
    py = shutil.which("py")
    if py:
        code, _ = run([py, "-3.11", "-m", "pip", "--version"])
        if code == 0:
            return [py, "-3.11", "-m", "pip"], ""
    return [], NO_PIP


def looks_like_network(text):
    """نص pip بيقول إن المشكلة في الاتصال، مش في الحزم؟"""
    low = (text or "").lower()
    for mark in ("connection", "timed out", "timeout", "getaddrinfo", "temporary failure",
                 "name or service", "network is unreachable", "newconnectionerror",
                 "proxy", "ssl", "certificate", "read timed out", "failed to establish"):
        if mark in low:
            return True
    return False


def _remove(path):
    try:
        if os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
        elif os.path.exists(path):
            os.remove(path)
    except Exception:
        diag.swallowed()


class Lock:
    """قفل واحد للفولدر المشترك: النسختين ممكن تشتغل في نفس الوقت."""

    def __init__(self, path, stale_seconds=STALE_LOCK_SECONDS):
        self.path = path
        self.stale = stale_seconds
        self.held = False

    def take(self):
        try:
            if os.path.exists(self.path):
                if time.time() - os.path.getmtime(self.path) > self.stale:
                    _remove(self.path)
                else:
                    return False
        except Exception:
            diag.swallowed()
        try:
            handle = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            try:
                os.write(handle, ("%d" % os.getpid()).encode("ascii"))
            finally:
                os.close(handle)
            self.held = True
            return True
        except Exception:
            return False

    def touch(self):
        """بيجدّد وقت القفل: تنزيل بطيء مش معناه قفل ميت."""
        try:
            if self.held:
                os.utime(self.path, None)
        except Exception:
            diag.swallowed()

    def release(self):
        if self.held:
            _remove(self.path)
            self.held = False


def swap_in(app_data):
    """بيحوّل الفولدر المؤقت لمكانه النهائي، وبيرجّع القديم لو الفشل في النص.

    قبل كده كان بيمسح الفولدر النهائي الأول وبعدها يعمل rename: لو الـrename
    فشل (فولدر مفتوح، أو مساحة) المستخدم كان بيخسر التسطيبة القديمة كمان.
    """
    final = pack_dir(app_data)
    tmp = temp_dir(app_data)
    old = final + ".old"
    if not os.path.isdir(tmp):
        return False
    _remove(old)
    moved_old = False
    if os.path.isdir(final):
        try:
            os.rename(final, old)
            moved_old = True
        except Exception:
            return False
    try:
        os.rename(tmp, final)
    except Exception:
        if moved_old:
            try:
                os.rename(old, final)
            except Exception:
                diag.swallowed()
        return False
    _remove(old)
    return True


def write_test_wav(path, seconds=1.0, rate=44100):
    """ملف اختبار صغير: نغمة 440 هرتز ستيريو، عشان نجرب الفصل بيه."""
    frames = max(1, int(seconds * rate))
    with wave.open(path, "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        data = bytearray()
        for index in range(frames):
            value = int(12000 * math.sin(2 * math.pi * 440.0 * index / rate))
            data += struct.pack("<hh", value, value)
        handle.writeframes(bytes(data))
    return path


def find_vocals(root):
    """أول ملف vocals.wav تحت فولدر الناتج (demucs بيحطه في <out>/<model>/<name>/)."""
    for folder, _dirs, files in os.walk(root):
        for name in files:
            if name.lower() == "vocals.wav":
                candidate = os.path.join(folder, name)
                try:
                    if os.path.getsize(candidate) > 1000:
                        return candidate
                except Exception:
                    diag.swallowed()
    return ""


def stream_run(cmd, env=None, timeout=3600, on_line=None, owner=None):
    """بيشغّل أمر وبيقرأ سطوره. بيرجع (code, output).

    الطفل بيتولد في مجموعة خاصة بيه (childproc) عشان ينفع يتقتل هو وكل اللي
    طلّعه: demucs بيقوم بمفسّر تاني تحته، وقتل الأب لوحده بيسيب الابن بيحرق
    المعالج بعد ما الشاشة قالت إن الشغل اتلغى.
    """
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                **childproc.spawn_kwargs(env=env))
    except Exception as error:
        return 1, str(error)
    if owner is not None:
        owner.proc = proc
    lines = []
    started = time.time()
    try:
        for raw in iter(proc.stdout.readline, b""):
            # الإلغاء بيتشاف جوّه الحلقة كمان: الطفل اللي بيطبع سطور بيفضل
            # شغال، والقراءة اللي مستنية EOF مش هتشوف الإلغاء غير بعد ما يخلص.
            if owner is not None and owner.cancel.is_set():
                childproc.kill_tree(proc)
                break
            line = raw.decode("utf-8", "replace").rstrip()
            if line:
                lines.append(line)
                if on_line is not None:
                    on_line(line)
            if time.time() - started > timeout:
                break
    finally:
        try:
            proc.stdout.close()
        except Exception:
            diag.swallowed()
    if owner is not None and owner.cancel.is_set():
        childproc.kill_tree(proc)
    try:
        code = proc.wait(timeout=30)
    except Exception:
        try:
            childproc.kill_tree(proc)
            code = proc.wait(timeout=10)
        except Exception:
            code = 1
    return code, "\n".join(lines)


class MusicPack:
    """التنزيل الاختياري: مساحة، pip في فولدر مؤقت، استيراد، تجربة، استبدال.

    on_change(state_text, detail) بتتنادى من خيط الشغل، والواجهة بتحوّلها
    للخيط الرئيسي بـui_call.
    """

    def __init__(self, app_data, python_exe, frozen=False, demucs_cmd=None,
                 log=None, on_change=None, run=None, quick=None, available=None,
                 version=None, disk_free=None):
        self.app_data = app_data
        self.python_exe = python_exe
        self.frozen = frozen
        self.demucs_cmd = demucs_cmd or (lambda args: [])
        self.log = log or (lambda text: None)
        self.on_change = on_change or (lambda phase, detail="": None)
        self.run = run or stream_run
        self.quick = quick or _quick
        self.available = available or (lambda: False)
        self.version = version
        self.disk_free = disk_free or (lambda: shutil.disk_usage(self.app_data).free)
        self.phase = "idle"
        self.detail = ""
        self.proc = None
        self.cancel = threading.Event()
        self.started = 0.0
        self.model_only = False
        self.thread = None

    # ---------- الحالة
    def busy(self):
        return self.phase == "running"

    def state(self):
        return state(self.app_data, self.available)

    def elapsed(self):
        return int(time.time() - self.started) if self.started else 0

    def _set(self, phase, detail=""):
        self.phase = phase
        self.detail = detail
        try:
            self.on_change(phase, detail)
        except Exception:
            self.log("Music pack callback failed:\n" + traceback.format_exc())

    # ---------- التشغيل
    def start(self, model_only=False):
        if self.busy():
            return False
        self.cancel.clear()
        self.proc = None
        self.model_only = bool(model_only)
        self.started = time.time()
        self._set("running", "starting")
        self.thread = threading.Thread(target=self._work, args=(bool(model_only),),
                                       daemon=True)
        self.thread.start()
        return True

    def stop(self):
        """إلغاء: بنقتل العملية وبننضّف الفولدر المؤقت."""
        self.cancel.set()
        proc = self.proc
        if proc is not None:
            try:
                proc.kill()
            except Exception:
                diag.swallowed()
        self.log("Music pack: cancel requested")

    def _work(self, model_only):
        lock = Lock(lock_path(self.app_data))
        self._lock = lock
        try:
            if not lock.take():
                self._set("failed", "busy")
                return
            if not model_only:
                if not self._install_packages():
                    return
            if not self._check_import():
                self._set("failed", "packages")
                return
            if not model_only:
                self._set("running", "installing")
                if not swap_in(self.app_data):
                    self._set("failed", "swap")
                    return
                # الحزم بقت في مكانها النهائي: من هنا ورايح التجربة والاستيراد
                # لازم يشتغلوا على pack_dir مش على الفولدر المؤقت اللي اتمسح
                self.model_only = True
            if not self._test_model():
                if self.cancel.is_set():
                    self._set("failed", "cancelled")
                    return
                self._write_marker(False)
                self._set("model", "model")
                return
            self._write_marker(True)
            self._set("done", "done")
        except Exception:
            self.log("Music pack failed:\n" + traceback.format_exc())
            self._set("failed", "unexpected")
        finally:
            lock.release()
            if not self.model_only:
                _remove(temp_dir(self.app_data))
            if self.phase == "running":
                self._set("failed", "unexpected")

    def _target(self):
        """مكان الحزم اللي الأمر بيتشغّل منه.

        العيب اللي كان هنا: بعد swap_in الفولدر المؤقت مش موجود، لكن الدالة كانت
        بترجّعه، فتجربة الموديل كانت بتشتغل بـPYTHONPATH على فولدر اتمسح، تفشل،
        وتقول للمستخدم إن التنزيل فشل وهو ناجح. بنرجّع المؤقت بس لو موجود فعلاً.
        """
        if self.model_only:
            return pack_dir(self.app_data)
        tmp = temp_dir(self.app_data)
        return tmp if os.path.isdir(tmp) else pack_dir(self.app_data)

    def _touch(self):
        lock = getattr(self, "_lock", None)
        if lock is not None:
            lock.touch()

    def _env(self):
        env = dict(os.environ)
        try:
            cores = max(1, min(6, (os.cpu_count() or 2) // 2))
        except Exception:
            cores = 4
        env["OMP_NUM_THREADS"] = str(cores)
        env["MKL_NUM_THREADS"] = str(cores)
        target = self._target()
        if target:
            existing = env.get("PYTHONPATH", "")
            env["PYTHONPATH"] = target + (os.pathsep + existing if existing else "")
        return env

    def _install_packages(self):
        try:
            free = self.disk_free()
        except Exception:
            free = 0
        if free and free < NEED_FREE_MB * 1024 * 1024:
            self._set("failed", "disk")
            return False
        prefix, reason = pip_prefix(self.python_exe, frozen=self.frozen,
                                    run=self.quick, version=self.version)
        if not prefix:
            self._set("failed", reason)
            return False
        tmp = temp_dir(self.app_data)
        _remove(tmp)
        try:
            os.makedirs(tmp, exist_ok=True)
        except Exception:
            self._set("failed", "disk")
            return False
        cmd = list(prefix) + ["install", "--upgrade", "--target", tmp,
                              "--only-binary=:all:", "--timeout", "20", "--retries", "2",
                              "--progress-bar", "off", "--disable-pip-version-check",
                              "--no-warn-script-location"] + list(PACKAGES)
        self.log("Music pack: " + " ".join(cmd))
        self._set("running", "downloading")

        def on_line(line):
            self._touch()
            if line.startswith(("Collecting", "Downloading", "Installing", "Successfully")):
                self.log("pip: " + line[:200])

        code, output = self.run(cmd, env=self._env(), timeout=5400, on_line=on_line,
                                owner=self)
        for line in (output or "").splitlines()[-8:]:
            self.log("pip: " + line[:300])
        if self.cancel.is_set():
            self._set("failed", "cancelled")
            return False
        if code != 0:
            self._set("failed", "network" if looks_like_network(output) else "packages")
            return False
        return True

    def _check_import(self):
        if self.frozen:
            # جوّه الحزمة العامل بيعمل الاستيراد بنفسه، والتجربة اللي بعدها بتكشفه
            return True
        cmd = [self.python_exe, "-c",
               "import torch, demucs; print(torch.__version__, demucs.__version__)"]
        code, output = self.run(cmd, env=self._env(), timeout=180, owner=self)
        self.log("Music pack import check: code %s %s" % (code, (output or "").strip()[:200]))
        return code == 0

    def _test_model(self):
        work = os.path.join(self.app_data, "demucs-test")
        _remove(work)
        try:
            os.makedirs(work, exist_ok=True)
        except Exception:
            return False
        wav = os.path.join(work, "test.wav")
        out = os.path.join(work, "sep")
        try:
            write_test_wav(wav)
        except Exception:
            self.log("Music pack: could not write the test wav:\n" + traceback.format_exc())
            return False
        cmd = self.demucs_cmd(["--two-stems=vocals", "-o", out, wav])
        if not cmd:
            return False
        self.log("Music pack model test: " + " ".join(cmd))
        self._touch()
        self._set("running", "testing")
        code, output = self.run(cmd, env=self._env(), timeout=1800, owner=self)
        vocals = find_vocals(out)
        self.log("Music pack model test: code %s vocals %s" % (code, vocals or "none"))
        for line in (output or "").splitlines()[-6:]:
            self.log("demucs: " + line[:300])
        ok = bool(vocals)
        if ok:
            _remove(work)
        else:
            # مخرجات التجربة الفاشلة بتفضل عشان السبب يبقى مقروء بعد ما النافذة تقفل
            self.log("Music pack: kept the failed test output in " + work)
        return ok

    def _write_marker(self, model_ok):
        data = {"created": time.strftime("%Y-%m-%d %H:%M:%S"),
                "packages": list(PACKAGES),
                "python": sys.version.split()[0],
                "model": bool(model_ok)}
        try:
            os.makedirs(self.app_data, exist_ok=True)
            with open(marker_path(self.app_data), "w", encoding="utf-8") as handle:
                json.dump(data, handle, ensure_ascii=False, indent=1)
        except Exception:
            self.log("Music pack: could not write the marker:\n" + traceback.format_exc())
