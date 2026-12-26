# -*- coding: utf-8 -*-
"""إدارة Hy-MT3 المحلية: تنزيل آمن + llama.cpp على localhost فقط.

القواعد الحاكمة:
- لا تنزيل صامت: لازم موافقة صريحة وmanifest فيه URL وحجم وSHA-256.
- Argos يفضل شغال لحد ما النموذج يتحقق والخدمة ترد فعليًا.
- الخادم مربوط بـ127.0.0.1 فقط وبمفتاح جلسة عشوائي لا يتسجل.
- أي فشل يرجع بخطأ مصنّف يغذّي قاطع الدائرة، لا نجاح زائف.
"""
import brand
import hashlib
import json
import os
import secrets
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

ENGINE_ID = "hy-mt3"

def _language_name(code):
    """اسم اللغة الكامل من جدول translate الوحيد، بلا استيراد دائري.

    translate بيستورد hymt3 في أوله، فالاستيراد هنا لازم يكون وقت النداء
    مش وقت تحميل الوحدة، وإلا بيرجع للبديل الصامت ويبعت الكود الخام تاني.
    ومفيش بديل صامت لو الاستيراد فشل: الفشل ده عيب بناء، والرجوع فيه للكود
    الخام هو نفس العيب اللي بيخلي الهدف العربي يطلع فارسي.
    """
    import translate
    return translate.language_name(code)
MANIFEST_NAME = "hymt3.json"
DEFAULT_FILENAME = "hy-mt3.gguf"


def _ownership_stop(port, where=""):
    """رسالة التوقف اللي المستخدم بيقراها لما البورت يبقى مش بتاعنا.

    بتقول تلات حاجات: إيه اللي وقف، وإن مفيش نص اتبعت للعملية التانية،
    وإن اللي على القرص هو اللي كان قبل المحاولة دي.
    """
    return ("Translation stopped%s: the program could no longer confirm that "
            "the engine answering on port %s is the one it started, so it "
            "stopped sending text. Nothing was sent to that other program, "
            "and the files on disk are the ones from before this run."
            % (where, port))


class HyMT3Error(RuntimeError):
    """خطأ بمصنّف لقاطع الدائرة: kind من engine_resilience."""

    def __init__(self, message, kind="unavailable", code=None):
        super().__init__(message)
        self.kind = kind
        self.code = code


@dataclass(frozen=True)
class ModelSpec:
    url: str = ""
    filename: str = DEFAULT_FILENAME
    size: int = 0
    sha256: str = ""
    repo: str = ""
    revision: str = ""
    license: str = ""

    @property
    def configured(self):
        return bool(self.url and self.size > 0 and len(self.sha256) == 64)


def _read_manifest(path):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle) or {}
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _bundled_manifest_path():
    """hymt3.json المثبّت مع التطبيق: بجانب الوحدة أو داخل حزمة PyInstaller."""
    bases = [os.path.dirname(os.path.abspath(__file__))]
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass:
        bases.append(meipass)
    for base in bases:
        path = os.path.join(base, MANIFEST_NAME)
        if os.path.isfile(path):
            return path
    return ""


def load_spec(models_dir, environ=None):
    """manifest مثبّت رسمي افتراضيًا، ويتجاوزه hymt3.json في مجلد النماذج
    أو متغيرات بيئة صريحة. التنزيل نفسه ما زال بموافقة صريحة فقط."""
    environ = os.environ if environ is None else environ
    data = _read_manifest(_bundled_manifest_path())
    override = _read_manifest(os.path.join(models_dir or "", MANIFEST_NAME))
    if override:
        data = dict(data, **override)
    return ModelSpec(
        url=str(environ.get("SUBFLOW_HYMT3_URL") or data.get("url") or ""),
        filename=os.path.basename(str(
            environ.get("SUBFLOW_HYMT3_FILE") or data.get("filename")
            or DEFAULT_FILENAME)),
        size=int(environ.get("SUBFLOW_HYMT3_SIZE") or data.get("size") or 0),
        sha256=str(environ.get("SUBFLOW_HYMT3_SHA256")
                   or data.get("sha256") or "").lower(),
        repo=str(data.get("repo") or ""),
        revision=str(data.get("revision") or ""),
        license=str(data.get("license") or ""),
    )


def model_path(models_dir, spec):
    return os.path.join(models_dir, spec.filename)


def sha256_file(path, chunk_size=1024 * 1024):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def verify_model(models_dir, spec):
    """تحقق كامل: وجود + حجم + بصمة. بلا بصمة معروفة لا تفعيل."""
    if not spec.configured:
        return False
    path = model_path(models_dir, spec)
    try:
        if os.path.getsize(path) != spec.size:
            return False
    except OSError:
        return False
    return sha256_file(path) == spec.sha256


# ---------- تنزيل قابل للاستئناف ----------

def _meta_path(part_path):
    return part_path + ".json"


def _read_meta(part_path):
    try:
        with open(_meta_path(part_path), encoding="utf-8") as handle:
            return json.load(handle) or {}
    except Exception:
        return {}


def _write_meta(part_path, meta):
    tmp = _meta_path(part_path) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(meta, handle)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, _meta_path(part_path))


def download_model(models_dir, spec, consent=False, progress=None,
                   cancel=None, opener=None, timeout=60):
    """ينزّل إلى .part ويستأنف بـRange/ETag، ويفعّل بعد حجم+بصمة فقط.

    progress(done, total, stage). الإلغاء/الفشل يترك .part الصالح.
    """
    if not consent:
        raise HyMT3Error("Hy-MT3 download needs explicit consent",
                         kind="policy")
    if not spec.configured:
        raise HyMT3Error("Hy-MT3 manifest incomplete: url/size/sha256",
                         kind="config")
    os.makedirs(models_dir, exist_ok=True)
    final = model_path(models_dir, spec)
    if verify_model(models_dir, spec):
        return final
    part = final + ".part"
    meta = _read_meta(part)
    have = os.path.getsize(part) if os.path.exists(part) else 0
    if have > spec.size or meta.get("url") != spec.url \
            or meta.get("sha256") != spec.sha256:
        have = 0
        meta = {}
        if os.path.exists(part):
            os.remove(part)
    headers = {"User-Agent": brand.PRODUCT_NAME}
    if have:
        headers["Range"] = "bytes=%d-" % have
        if meta.get("etag"):
            headers["If-Range"] = meta["etag"]
    request = urllib.request.Request(spec.url, headers=headers)
    open_url = opener or urllib.request.urlopen
    try:
        response = open_url(request, timeout=timeout)
    except urllib.error.HTTPError as error:
        if error.code == 416 and have == spec.size:
            response = None
        else:
            raise HyMT3Error("Hy-MT3 download HTTP %s" % error.code,
                             kind="transient", code=error.code)
    except Exception as error:
        raise HyMT3Error("Hy-MT3 download connection failed: %s" % error,
                         kind="transient")
    if response is not None:
        with response:
            status = getattr(response, "status", None) or response.getcode()
            resp_headers = response.headers
            if have and status == 206:
                content_range = resp_headers.get("Content-Range") or ""
                start = content_range.split("/", 1)[0].split("-")[0]
                start = start.replace("bytes", "").strip()
                if not start.isdigit() or int(start) != have:
                    raise HyMT3Error(
                        "Hy-MT3 resume Content-Range mismatch",
                        kind="transient")
                mode = "ab"
            elif status == 200:
                # الخادم تجاهل Range: ابدأ من الصفر، لا تلحق كاملًا بجزئي.
                have = 0
                mode = "wb"
            else:
                raise HyMT3Error("Hy-MT3 download HTTP %s" % status,
                                 kind="transient", code=status)
            etag = resp_headers.get("ETag") or meta.get("etag") or ""
            _write_meta(part, {"url": spec.url, "sha256": spec.sha256,
                               "size": spec.size, "etag": etag})
            done = have
            started = time.monotonic()
            with open(part, mode) as handle:
                while True:
                    if cancel is not None and cancel.is_set():
                        handle.flush()
                        os.fsync(handle.fileno())
                        raise HyMT3Error("Hy-MT3 download cancelled",
                                         kind="unavailable")
                    chunk = response.read(262144)
                    if not chunk:
                        break
                    handle.write(chunk)
                    done += len(chunk)
                    if done > spec.size:
                        raise HyMT3Error("Hy-MT3 download larger than "
                                         "manifest size", kind="transient")
                    if progress:
                        elapsed = max(0.001, time.monotonic() - started)
                        progress(done, spec.size, "downloading",
                                 (done - have) / elapsed)
                handle.flush()
                os.fsync(handle.fileno())
    if os.path.getsize(part) != spec.size:
        raise HyMT3Error("Hy-MT3 download incomplete: %d/%d bytes; "
                         "partial kept for resume"
                         % (os.path.getsize(part), spec.size),
                         kind="transient")
    if progress:
        progress(spec.size, spec.size, "verifying", 0)
    if sha256_file(part) != spec.sha256:
        # الحجم اتأكد فوق، فالجزء ده كامل ومش النموذج: مفيش بايت ناقص نستكمله.
        # الاحتفاظ بيه «للاستكمال» معناه إن كل محاولة جاية بتقرا نفس البايتات
        # الغلط وتفشل، والنموذج ما يتركبش أبدًا من غير ما المستخدم يمسح الملف
        # بإيده. فبيتشال هنا، والمحاولة الجاية تبدأ من الأول.
        for stale in (part, _meta_path(part)):
            try:
                os.remove(stale)
            except OSError:
                pass
        raise HyMT3Error("Hy-MT3 SHA-256 mismatch; the file was deleted so the "
                         "next attempt starts from the beginning",
                         kind="transient")
    os.replace(part, final)
    try:
        os.remove(_meta_path(part))
    except OSError:
        pass
    if progress:
        progress(spec.size, spec.size, "ready", 0)
    return final


# ---------- خادم llama.cpp ----------

def find_server_binary(models_dir=None, environ=None):
    environ = os.environ if environ is None else environ
    candidates = []
    if environ.get("SUBFLOW_LLAMA_SERVER"):
        candidates.append(environ["SUBFLOW_LLAMA_SERVER"])
    here = os.path.dirname(os.path.abspath(__file__))
    for base in (here, os.path.join(here, "tools"), models_dir or ""):
        if base:
            candidates.append(os.path.join(base, "llama-server.exe"))
            candidates.append(os.path.join(base, "llama-server"))
    for candidate in candidates:
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def _port_owner_pid(port):
    """PID العملية اللي بتسمع على البورت ده، لو النظام يقدر يقول. None = مش عارف."""
    try:
        port = int(port)
    except (TypeError, ValueError):
        return None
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


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _assign_job_object(process):
    """Windows: KILL_ON_JOB_CLOSE حتى لا يبقى يتيمًا بعد موت التطبيق."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [(n, ctypes.c_ulonglong) for n in (
                "ReadOperationCount", "WriteOperationCount",
                "OtherOperationCount", "ReadTransferCount",
                "WriteTransferCount", "OtherTransferCount")]

        class BASIC_LIMIT(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong),
                        ("PerJobUserTimeLimit", ctypes.c_longlong),
                        ("LimitFlags", wintypes.DWORD),
                        ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t),
                        ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t),
                        ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class EXTENDED_LIMIT(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", BASIC_LIMIT),
                        ("IoInfo", IO_COUNTERS),
                        ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t),
                        ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]

        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            return None
        info = EXTENDED_LIMIT()
        info.BasicLimitInformation.LimitFlags = 0x2000  # KILL_ON_JOB_CLOSE
        if not kernel32.SetInformationJobObject(
                job, 9, ctypes.byref(info), ctypes.sizeof(info)):
            kernel32.CloseHandle(job)
            return None
        handle = int(process._handle)  # noqa: SLF001 - Popen على Windows
        if not kernel32.AssignProcessToJobObject(job, handle):
            kernel32.CloseHandle(job)
            return None
        return job
    except Exception:
        return None


class LlamaServer:
    def __init__(self, binary, model, popen=subprocess.Popen,
                 health_timeout=120.0, opener=None):
        self.binary = binary
        self.model = model
        self.popen = popen
        self.health_timeout = health_timeout
        self.opener = opener or urllib.request.urlopen
        self.process = None
        self.port = None
        self.api_key = secrets.token_urlsafe(32)
        self._job = None

    @property
    def base_url(self):
        return "http://127.0.0.1:%d" % self.port

    def _health(self):
        request = urllib.request.Request(
            self.base_url + "/health",
            headers={"Authorization": "Bearer " + self.api_key})
        try:
            with self.opener(request, timeout=2) as response:
                return (getattr(response, "status", None)
                        or response.getcode()) == 200
        except Exception:
            return False

    def _port_belongs_to_us(self):
        """اللي بيرد على البورت هو العملية اللي إحنا شغلناها؟

        /health بيرد 200 من أي خادم، فحدوده الوحيدة إن «فيه حد بيرد». قبل ما
        نبعت نص المستخدم لازم نتأكد إن اللي بيرد هو خادمنا: العملية اللي كسبت
        سباق البورت بين _free_port والتنفيذ كانت هتاخد الترجمة كلها. النظام
        اللي مش قادر يقول صاحب البورت ما بيوقفش التنزيل - الغياب مش دليل.
        """
        owner = _port_owner_pid(self.port)
        if owner is None:
            # مش قادرين نعرف مين ماسك البورت: بنقبل بس لو العملية اللي شغلناها
            # لسه عايشة، يعني فيه خادم بتاعنا ممكن يكون هو اللي بيرد. لو ماتت،
            # اللي بيرد على البورت مش بتاعنا مهما كان.
            return self.process is not None and self.process.poll() is None
        pid = getattr(self.process, "pid", None)
        return bool(pid) and int(owner) == int(pid)

    def start(self, attempts=3):
        if self.process is not None and self.process.poll() is None:
            return self
        last = None
        for _ in range(max(1, attempts)):
            self.port = _free_port()
            args = [self.binary, "--host", "127.0.0.1",
                    "--port", str(self.port), "--model", self.model,
                    "--api-key", self.api_key]
            try:
                self.process = self.popen(
                    args, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL)
            except Exception as error:
                raise HyMT3Error("llama-server failed to start: %s" % error,
                                 kind="unavailable")
            self._job = _assign_job_object(self.process)
            deadline = time.monotonic() + self.health_timeout
            while time.monotonic() < deadline:
                if self.process.poll() is not None:
                    last = "llama-server exited early (port race?)"
                    break
                if self._health():
                    if self._port_belongs_to_us():
                        return self
                    # حد تاني بيرد: مش بنبعتله نص المستخدم، وبنحاول على بورت تاني
                    last = "another process answered on the local port"
                    break
                time.sleep(0.2)
            else:
                last = "llama-server health timeout"
            self.stop()
        raise HyMT3Error(last or "llama-server unavailable",
                         kind="transient")

    def stop(self):
        process, self.process = self.process, None
        if process is not None and process.poll() is None:
            try:
                process.terminate()
                process.wait(timeout=5)
            except Exception:
                try:
                    process.kill()
                except Exception:
                    pass
        if self._job is not None:
            try:
                import ctypes
                ctypes.WinDLL("kernel32").CloseHandle(self._job)
            except Exception:
                pass
            self._job = None


# ---------- عميل ترجمة ----------

class HyMT3Client:
    def __init__(self, server, opener=None, timeout=120.0):
        self.server = server
        self.opener = opener or urllib.request.urlopen
        self.timeout = timeout

    def translate_one(self, text, src, dst, prev_text="", next_text=""):
        # قبل كل سطر: البورت اللي هنبعت عليه لسه بتاع الخادم اللي إحنا شغلناه؟
        # الفحص وقت التشغيل مش كفاية: لو خادمنا مات وسط الشغل وحد تاني خد
        # البورت، السطر الجاي كان هيتبعتله هو.
        if not self.server._port_belongs_to_us():
            raise HyMT3Error(_ownership_stop(self.server.port), kind="config")
        # كارت الموديل (tencent/Hy-MT3-1.8B-GGUF) بيقول صريح إن target_lang
        # لازم يكون اسم اللغة الكامل، وبيقدم قالب واحد للترجمة الافتراضية.
        # قبل كده كنا بنبعت الكود الخام («from en to ar»)، والموديل كان
        # بيرد بالفارسية لهدف العربية: الكود مش اسم لغة بالنسباله.
        try:
            target = _language_name(dst)
        except Exception as error:
            # خطأ إعداد مش خطأ مؤقت: مفيش إعادة محاولة، والسلسلة تنزل للمحرك
            # اللي بعده بدل ما تبعت كود خام وتاخد لغة تانية.
            raise HyMT3Error("Hy-MT3 has no language name for %r: %s" % (dst, error),
                             kind="config")
        if prev_text or next_text:
            # السياق مش من قوالب الكارت: بنبعته كـJSON عشان الموديل ما
            # يترجمش السطور المجاورة، والقالب نفسه هو قالب الكارت.
            payload_text = json.dumps(
                {"previous": prev_text, "target": text, "next": next_text},
                ensure_ascii=False)
            prompt = (
                "Translate the \"target\" field of the following JSON into "
                "%s. The previous/next fields are context only and must not "
                "be translated. Note that you should only output the "
                "translated result without any additional explanation: %s"
                % (target, payload_text))
        else:
            prompt = (
                "Translate the following text into %s. Note that you should "
                "only output the translated result without any additional "
                "explanation: %s"
                % (target, text))
        payload = {"model": "hy-mt3", "temperature": 0,
                   "messages": [{"role": "user", "content": prompt}]}
        request = urllib.request.Request(
            self.server.base_url + "/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer " + self.server.api_key})
        try:
            with self.opener(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            kind = "transient" if error.code == 429 or error.code >= 500 \
                else "config"
            raise HyMT3Error("Hy-MT3 HTTP %s" % error.code,
                             kind=kind, code=error.code)
        except Exception as error:
            raise HyMT3Error("Hy-MT3 connection timeout/failed: %s" % error,
                             kind="transient")
        try:
            value = data["choices"][0]["message"]["content"].strip()
        except Exception:
            raise HyMT3Error("Hy-MT3 returned unusable output",
                             kind="output")
        if not value:
            raise HyMT3Error("Hy-MT3 returned empty output", kind="output")
        # حماية بنية: سطر واحد فقط، ولا تسرب علامات سياق
        lines = [line.strip() for line in value.splitlines() if line.strip()]
        leaked = any(neighbor and len(neighbor) >= 12
                     and neighbor.casefold() in value.casefold()
                     for neighbor in (prev_text, next_text))
        if len(lines) != 1 or leaked or '"target"' in value:
            raise HyMT3Error("Hy-MT3 broke line structure", kind="output")
        return lines[0]

    def translate_texts(self, texts, src, dst, progress=None, cancel=None,
                        context=None):
        if context is None:
            context = os.environ.get("SUBFLOW_HYMT3_CONTEXT", "0") == "1"  # opt-in أولًا
        texts = list(texts)
        output = []
        for index, text in enumerate(texts):
            if cancel is not None and cancel.is_set():
                raise HyMT3Error("Translation cancelled", kind="unavailable")
            if not str(text or "").strip():
                output.append(text)
            else:
                if not self.server._port_belongs_to_us():
                    raise HyMT3Error(
                        _ownership_stop(self.server.port,
                                        " at line %d of %d" % (index + 1, len(texts))),
                        kind="config")
                prev_text = str(texts[index - 1]) if context and index else ""
                next_text = (str(texts[index + 1])
                             if context and index + 1 < len(texts) else "")
                try:
                    output.append(self.translate_one(
                        str(text), src, dst, prev_text=prev_text,
                        next_text=next_text))
                except HyMT3Error as error:
                    if (prev_text or next_text) and error.kind == "output":
                        # بنية اتكسرت بالسياق: إعادة السطر وحده
                        output.append(self.translate_one(str(text), src, dst))
                    else:
                        raise
            if progress:
                progress(0, 1, index + 1, len(texts))
        if len(output) != len(texts):
            raise HyMT3Error("Hy-MT3 line count changed", kind="output")
        return output


# ---------- مدير ----------

class HyMT3Manager:
    """حالة واحدة: نموذج متحقق + خادم يرد = جاهز، وغير ذلك Argos."""

    def __init__(self, models_dir, spec=None, server_factory=None,
                 client_factory=None):
        self.models_dir = models_dir
        self.spec = spec or load_spec(models_dir)
        self.server_factory = server_factory
        self.client_factory = client_factory
        self.server = None
        self._verified = None

    def status(self):
        binary = find_server_binary(self.models_dir)
        return {"configured": self.spec.configured,
                "model_verified": self.model_verified(),
                "server_binary": bool(binary),
                "server_running": bool(self.server and self.server.process
                                       and self.server.process.poll()
                                       is None),
                "ready": self.ready()}

    def model_verified(self):
        if self._verified is None:
            self._verified = verify_model(self.models_dir, self.spec)
        return self._verified

    def install(self, consent=False, progress=None, cancel=None,
                opener=None):
        path = download_model(self.models_dir, self.spec, consent=consent,
                              progress=progress, cancel=cancel,
                              opener=opener)
        self._verified = True
        return path

    def ready(self):
        """جاهزية واصف: نموذج متحقق + ثنائي خادم موجود.

        بدء الخدمة الفعلي عند أول ترجمة؛ فشله يرجع مصنّفًا فيسقط
        لقاطع الدائرة وArgos بدل ادعاء جاهزية كاذبة.
        """
        return self.model_verified() and bool(
            find_server_binary(self.models_dir))

    def ensure_server(self):
        if not self.model_verified():
            raise HyMT3Error("Hy-MT3 model not installed/verified",
                             kind="unavailable")
        if self.server is None:
            binary = find_server_binary(self.models_dir)
            if not binary:
                raise HyMT3Error("llama-server binary not found",
                                 kind="unavailable")
            factory = self.server_factory or (
                lambda b, m: LlamaServer(b, m))
            self.server = factory(binary,
                                  model_path(self.models_dir, self.spec))
        return self.server.start()

    def translate_texts(self, texts, src, dst, progress=None, cancel=None,
                        context=None):
        server = self.ensure_server()
        factory = self.client_factory or (lambda s: HyMT3Client(s))
        return factory(server).translate_texts(
            texts, src, dst, progress=progress, cancel=cancel,
            context=context)

    def close(self):
        if self.server is not None:
            self.server.stop()
            self.server = None


_MANAGERS = {}


def manager_for(models_dir):
    key = os.path.abspath(models_dir or ".")
    if key not in _MANAGERS:
        _MANAGERS[key] = HyMT3Manager(models_dir)
    return _MANAGERS[key]
