# -*- coding: utf-8 -*-
"""تشغيل المحرك المحلي من غير أي إعداد يدوي.

التلاتة اللي بيعملهم الملف ده:
1. تنزيل مشغّل llama.cpp (win-x64) والتأكد من بصمته وفكّه جنب الموديل.
2. تشغيل سيرفر واحد لكل موديل عند الطلب، وفحص صحته قبل الاستخدام.
3. قفله مع البرنامج، وتنضيف أي سيرفر قديم سابه انهيار.

كله مجاني ومن غير مفتاح ومن غير إنترنت بعد أول تنزيل. لو أي خطوة فشلت،
بترجع سبب مقروء والطبقة اللي فوق بتكمّل على المحرك اللي بعده.
"""

import atexit
import errno
import hashlib
import io
import os
import shutil
import signal
import subprocess
import tempfile
import time
import urllib.request
import zipfile

BUILD_TAG = "b12723"
RUNTIME_DIR_NAME = "runtime-" + BUILD_TAG
SERVER_NAME = "llama-server.exe" if os.name == "nt" else "llama-server"
DEFAULT_PORTS = {"hymt": 8765, "index": 8766}
START_TIMEOUT = 90.0
HEALTH_TIMEOUT = 1.5
USER_AGENT = "SubFlow-LocalModel"

_SERVERS = {}
_ATEXIT_DONE = [False]


def llm_dir(app_data):
    return os.path.join(str(app_data or ""), "llm")


def runtime_dir(app_data):
    return os.path.join(llm_dir(app_data), RUNTIME_DIR_NAME)


def server_path(app_data):
    """مسار مشغّل llama.cpp بعد الفك. بيرجع أول اسم موجود من الأسماء المعروفة."""
    folder = runtime_dir(app_data)
    for name in _server_names():
        candidate = os.path.join(folder, name)
        if os.path.isfile(candidate):
            return candidate
    return os.path.join(folder, SERVER_NAME)


def _server_names():
    return (SERVER_NAME, "llama-server.exe", "llama-server")


def pid_path(app_data, name):
    return os.path.join(llm_dir(app_data), "server-%s.pid" % str(name or "model"))


def platform_supported():
    """المشغّل اللي بننزّله Windows x64. على غير كده بنقول بصراحة."""
    return os.name == "nt"


def runtime_ready(app_data):
    return bool(app_data) and os.path.isfile(server_path(app_data))


def _http_stream(url, timeout=60):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(request, timeout=timeout)


def _is_local(url):
    return str(url or "").startswith("file://") or "127.0.0.1" in str(url) or "localhost" in str(url)


def install_runtime(app_data, pin=None, open_stream=None, progress=None, cancel=None):
    """بينزّل مشغّل llama.cpp ويتأكد من البصمة قبل الفك. بيرجع مسار المشغّل."""
    import translate  # عشان البصمة والتنزيل مكان واحد

    pin = dict(pin or translate.RUNTIME_PIN)
    if runtime_ready(app_data):
        return server_path(app_data)
    if not platform_supported():
        raise RuntimeError("the local engine runtime is Windows x64 only in this build")
    if not app_data:
        raise RuntimeError("the app data folder is not known")
    opener = open_stream or _http_stream
    target_dir = runtime_dir(app_data)
    os.makedirs(llm_dir(app_data), exist_ok=True)
    digest = hashlib.sha256()
    buffer = io.BytesIO()
    with opener(pin["url"]) as response:
        try:
            total = int(response.headers.get("Content-Length") or pin.get("bytes") or 0)
        except Exception:
            total = int(pin.get("bytes") or 0)
        read = 0
        while True:
            if cancel is not None and cancel.is_set():
                raise RuntimeError("cancelled")
            chunk = response.read(65536)
            if not chunk:
                break
            buffer.write(chunk)
            digest.update(chunk)
            read += len(chunk)
            if progress:
                progress(read, total)
    if digest.hexdigest() != pin["sha256"]:
        raise RuntimeError("the runtime file does not match the pinned checksum")
    buffer.seek(0)
    temp = target_dir + ".tmp"
    if os.path.isdir(temp):
        shutil.rmtree(temp, ignore_errors=True)
    os.makedirs(temp, exist_ok=True)
    with zipfile.ZipFile(buffer) as archive:
        archive.extractall(temp)
    found = _find_server(temp)
    if not found:
        shutil.rmtree(temp, ignore_errors=True)
        raise RuntimeError("the runtime archive has no %s" % SERVER_NAME)
    # الأرشيف بيفك جوّه فولدر باسم الإصدار: بنطلّع الفولدر ده نفسه مكان المشغّل
    # عشان يبقى المسار ثابت مهما كان اسم الفولدر جوّه الأرشيف.
    source_dir = os.path.dirname(found) or temp
    if os.path.isdir(target_dir):
        shutil.rmtree(target_dir, ignore_errors=True)
    os.replace(source_dir, target_dir)
    shutil.rmtree(temp, ignore_errors=True)
    return server_path(app_data)


def _find_server(folder):
    for root, _dirs, files in os.walk(folder):
        for name in files:
            if name.lower() in [item.lower() for item in _server_names()]:
                return os.path.join(root, name)
    return ""


def _port_owner_pid(port):
    """Return the PID listening on this TCP port, if the OS can identify it."""
    port = int(port)
    if os.name == "nt":
        try:
            output = subprocess.check_output(
                ["netstat", "-ano", "-p", "tcp"], stderr=subprocess.DEVNULL,
                text=True, errors="replace", creationflags=0x08000000)
        except Exception:
            return None
        for line in output.splitlines():
            fields = line.split()
            if (len(fields) >= 5 and fields[0].upper() == "TCP"
                    and fields[3].upper() == "LISTENING"
                    and fields[1].rsplit(":", 1)[-1] == str(port)):
                try:
                    return int(fields[4])
                except (TypeError, ValueError):
                    return None
        return None

    inodes = set()
    for table in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            with open(table, "r", encoding="ascii") as handle:
                lines = handle.readlines()[1:]
        except Exception:
            continue
        for line in lines:
            fields = line.split()
            if len(fields) < 10 or fields[3] != "0A":
                continue
            try:
                if int(fields[1].rsplit(":", 1)[-1], 16) == port:
                    inodes.add(fields[9])
            except (TypeError, ValueError):
                continue
    if not inodes:
        return None
    try:
        pids = [name for name in os.listdir("/proc") if name.isdigit()]
    except Exception:
        return None
    for pid in pids:
        folder = "/proc/%s/fd" % pid
        try:
            descriptors = os.listdir(folder)
        except Exception:
            continue
        for descriptor in descriptors:
            try:
                target = os.readlink(os.path.join(folder, descriptor))
            except Exception:
                continue
            if target.startswith("socket:[") and target.endswith("]"):
                if target[8:-1] in inodes:
                    try:
                        return int(pid)
                    except ValueError:
                        return None
    return None


def _process_image(pid):
    """Return a process executable path without invoking a shell."""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
            kernel.OpenProcess.restype = wintypes.HANDLE
            kernel.QueryFullProcessImageNameW.argtypes = (
                wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                ctypes.POINTER(wintypes.DWORD))
            kernel.QueryFullProcessImageNameW.restype = wintypes.BOOL
            kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
            handle = kernel.OpenProcess(0x1000, False, int(pid))
            if not handle:
                return ""
            try:
                buffer = ctypes.create_unicode_buffer(32768)
                size = wintypes.DWORD(len(buffer))
                if kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
                    return buffer.value
            finally:
                kernel.CloseHandle(handle)
        except Exception:
            return ""
        return ""
    try:
        return os.readlink("/proc/%s/exe" % int(pid))
    except Exception:
        return ""


def _managed_runtime_pid(pid, app_data):
    """Only adopt a process running this install's pinned server binary."""
    try:
        image = _process_image(pid)
        expected = server_path(app_data)
        if not image or not expected:
            return False
        def normalized(path):
            value = os.path.normpath(os.path.abspath(path))
            if value.startswith("\\\\?\\"):
                value = value[4:]
            return os.path.normcase(value)
        return normalized(image) == normalized(expected)
    except Exception:
        return False


def _read_pid(app_data, name):
    try:
        with open(pid_path(app_data, name), "r", encoding="utf-8") as handle:
            pid = int(handle.read().strip())
        return pid if pid > 0 else None
    except Exception:
        return None


class AdoptedProcess:
    """Small Popen-like handle for our server left running by an earlier app process."""

    def __init__(self, pid):
        self.pid = int(pid)

    def poll(self):
        try:
            os.kill(self.pid, 0)
            return None
        except OSError as error:
            if error.errno == errno.ESRCH or getattr(error, "winerror", None) in (87, 1168):
                return 0
            return None

    def terminate(self):
        if self.poll() is None:
            os.kill(self.pid, signal.SIGTERM)

    def kill(self):
        if self.poll() is None:
            os.kill(self.pid, getattr(signal, "SIGKILL", signal.SIGTERM))

    def wait(self, timeout=None):
        deadline = None if timeout is None else time.monotonic() + float(timeout)
        while self.poll() is None:
            if deadline is not None and time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired("llama-server", timeout)
            time.sleep(0.05)
        return 0


def server_command(binary, model_path, port, threads=None):
    """أمر التشغيل: سيرفر محلي على 127.0.0.1 بس، من غير إنترنت."""
    command = [str(binary), "-m", str(model_path), "--host", "127.0.0.1",
               "--port", str(int(port)), "-c", "4096", "--no-repack", "--no-webui"]
    if threads:
        command += ["-t", str(int(threads))]
    return command


def health(url, timeout=HEALTH_TIMEOUT):
    """هل السيرفر شغال ومحمّل موديل؟"""
    try:
        request = urllib.request.Request(str(url).rstrip("/") + "/health",
                                         headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return 200 <= int(getattr(response, "status", 200)) < 300
    except Exception:
        return False


class Server:
    """سيرفر llama.cpp واحد لموديل واحد. بيتشغّل عند الطلب وبيتقفل مع البرنامج."""

    def __init__(self, app_data, name, model_path, port=None, binary=None,
                 popen=None, check_health=None, spawn_wait=START_TIMEOUT):
        self.app_data = str(app_data or "")
        self.name = str(name or "model")
        self.model_path = str(model_path or "")
        self.port = int(port or DEFAULT_PORTS.get(self.name, 8765))
        self.binary = binary or server_path(self.app_data)
        self._popen = popen or subprocess.Popen
        self._health = check_health or health
        self.spawn_wait = spawn_wait
        self.process = None
        self.last_error = ""

    def url(self):
        return "http://127.0.0.1:%d" % self.port

    def running(self):
        return self._health(self.url())

    def start(self):
        """بيشغّل السيرفر ويستنى لحد ما يبقى جاهز. بيرجع (تمام؟, سبب)."""
        if self.running():
            return True, ""
        if not self.model_path or not os.path.isfile(self.model_path):
            return False, "the model file is not downloaded yet"
        if not self.binary or not os.path.isfile(self.binary):
            return False, "the local runtime is not installed yet"
        command = server_command(self.binary, self.model_path, self.port)
        try:
            flags = 0
            if os.name == "nt":
                flags = 0x08000000  # CREATE_NO_WINDOW: من غير نافذة سوداء
            self.process = self._popen(command, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, creationflags=flags)
        except Exception as error:
            self.last_error = "could not start the local server: %s" % str(error)[:160]
            return False, self.last_error
        deadline = time.time() + self.spawn_wait
        while time.time() < deadline:
            if self.process is not None and getattr(self.process, "poll", lambda: None)() not in (None,):
                self.last_error = "the local server stopped right after it started"
                return False, self.last_error
            if self.running():
                self._write_pid()
                return True, ""
            time.sleep(0.4)
        self.last_error = "the local server did not answer in time"
        self.stop()
        return False, self.last_error

    def stop(self):
        process = self.process
        self.process = None
        self._clear_pid()
        if process is None:
            return
        try:
            process.terminate()
            process.wait(timeout=10)
        except Exception:
            try:
                process.kill()
            except Exception:
                pass

    def _write_pid(self):
        try:
            os.makedirs(llm_dir(self.app_data), exist_ok=True)
            pid = getattr(self.process, "pid", None)
            if pid:
                with open(pid_path(self.app_data, self.name), "w", encoding="utf-8") as handle:
                    handle.write(str(pid))
        except Exception:
            pass

    def _clear_pid(self):
        try:
            os.remove(pid_path(self.app_data, self.name))
        except Exception:
            pass


def cleanup_stale(app_data, name, port=None, check_health=None):
    """لو فيه سيرفر قديم سابه انهيار: بنقفله. السيرفر الشغال بنسيبه."""
    checker = check_health or health
    url = "http://127.0.0.1:%d" % int(port or DEFAULT_PORTS.get(name, 8765))
    path = pid_path(app_data, name)
    if checker(url):
        return False          # شغال فعلاً: بنستخدمه زي ما هو
    try:
        os.remove(path)
    except Exception:
        pass
    return True


def ensure_server(app_data, name, model_path, port=None, popen=None, check_health=None):
    """Reuse an owned live server or start one; never leave a live one unmanaged."""
    key = str(name or "model")
    server = _SERVERS.get(key)
    if server is None:
        server = Server(app_data, key, model_path, port=port, popen=popen,
                        check_health=check_health)
        if server.running() and not _adopt_running_server(server):
            return False, ("a server answers on the local port but its process is not "
                           "this installation's pinned runtime")
        _SERVERS[key] = server
        _register_atexit()
    else:
        server.model_path = str(model_path or server.model_path)
    cleanup_stale(app_data, key, server.port, server._health)
    return server.start()


def _adopt_running_server(server):
    """Attach a stoppable handle only when the healthy port belongs to our runtime."""
    owner_pid = _port_owner_pid(server.port)
    pid = owner_pid if owner_pid is not None else _read_pid(server.app_data, server.name)
    if not pid or not _managed_runtime_pid(pid, server.app_data):
        return False
    server.process = AdoptedProcess(pid)
    server._write_pid()
    return True


def server_for(name):
    return _SERVERS.get(str(name or "model"))


def stop_all():
    """بيقفل كل السيرفرات اللي فتحناها."""
    for server in list(_SERVERS.values()):
        try:
            server.stop()
        except Exception:
            pass


def _register_atexit():
    if _ATEXIT_DONE[0]:
        return
    _ATEXIT_DONE[0] = True
    try:
        atexit.register(stop_all)
    except Exception:
        pass


def reset():
    """للاختبارات: بنفضي الجدول من غير ما نلمس أي عملية."""
    _SERVERS.clear()

