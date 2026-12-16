# -*- coding: utf-8 -*-
"""تشغيل المحرك المحلي: تنزيل ببصمة، سيرفر بيتفتح لوحده، وفشل بيرجع بسسب مقروء.

مفيش شبكة هنا: التنزيل بياخد دالة بتفتح "اتصال" على بيانات جاهزة، والسيرفر
بياخد دالة بتفتح عملية وهمية ودالة فحص صحة.
"""

import errno
import hashlib
import io
import os
import shutil
import tempfile
import unittest
import zipfile
from unittest import mock

import localmodel
import translate


class FakeResponse:
    def __init__(self, data):
        self.data = data
        self.position = 0
        self.headers = {"Content-Length": str(len(data))}

    def read(self, size=-1):
        if size is None or size < 0:
            size = len(self.data) - self.position
        chunk = self.data[self.position:self.position + size]
        self.position += len(chunk)
        return chunk

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


class FakeProcess:
    def __init__(self, pid=4242, exit_code=None):
        self.pid = pid
        self.exit_code = exit_code
        self.terminated = False
        self.killed = False

    def poll(self):
        return self.exit_code

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        return 0


def runtime_zip(name="llama-b12723/llama-server.exe"):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, b"pretend binary")
    return buffer.getvalue()


class InstallRuntime(unittest.TestCase):
    def setUp(self):
        self.app_data = tempfile.mkdtemp()
        self.payload = runtime_zip()
        self.pin = {"file": "llama.zip", "url": "file:///tmp/llama.zip",
                    "sha256": hashlib.sha256(self.payload).hexdigest(),
                    "bytes": len(self.payload), "licence": "MIT",
                    "source": "https://example.invalid/runtime"}

    def tearDown(self):
        shutil.rmtree(self.app_data, ignore_errors=True)

    def opener(self, data=None):
        body = self.payload if data is None else data
        return lambda _url: FakeResponse(body)

    def test_windows_platform_installs_and_returns_the_binary(self):
        with mock.patch.object(localmodel, "platform_supported", return_value=True):
            path = localmodel.install_runtime(self.app_data, pin=self.pin,
                                              open_stream=self.opener())
        self.assertTrue(os.path.isfile(path))
        self.assertTrue(localmodel.runtime_ready(self.app_data))
        self.assertIn(localmodel.RUNTIME_DIR_NAME, path)

    def test_a_wrong_checksum_is_rejected_and_leaves_nothing(self):
        bad = dict(self.pin)
        bad["sha256"] = "0" * 64
        with mock.patch.object(localmodel, "platform_supported", return_value=True):
            with self.assertRaises(RuntimeError):
                localmodel.install_runtime(self.app_data, pin=bad, open_stream=self.opener())
        self.assertFalse(localmodel.runtime_ready(self.app_data))
        self.assertFalse(os.path.isdir(localmodel.runtime_dir(self.app_data)))

    def test_an_archive_without_the_server_is_rejected(self):
        empty = io.BytesIO()
        with zipfile.ZipFile(empty, "w") as archive:
            archive.writestr("readme.txt", b"nothing useful")
        payload = empty.getvalue()
        pin = dict(self.pin)
        pin["sha256"] = hashlib.sha256(payload).hexdigest()
        with mock.patch.object(localmodel, "platform_supported", return_value=True):
            with self.assertRaises(RuntimeError):
                localmodel.install_runtime(self.app_data, pin=pin,
                                           open_stream=self.opener(payload))
        self.assertFalse(localmodel.runtime_ready(self.app_data))

    def test_other_platforms_say_so_plainly(self):
        with mock.patch.object(localmodel, "platform_supported", return_value=False):
            with self.assertRaises(RuntimeError) as caught:
                localmodel.install_runtime(self.app_data, pin=self.pin,
                                           open_stream=self.opener())
        self.assertIn("Windows", str(caught.exception))

    def test_the_pinned_runtime_is_the_one_we_ship(self):
        pin = translate.RUNTIME_PIN
        self.assertRegex(pin["sha256"], r"^[0-9a-f]{64}$")
        self.assertTrue(pin["url"].startswith("https://"))
        self.assertIn("win-cpu-x64", pin["file"])


class ServerStart(unittest.TestCase):
    def setUp(self):
        localmodel.reset()
        self.app_data = tempfile.mkdtemp()
        self.model = os.path.join(self.app_data, "model.gguf")
        with open(self.model, "wb") as handle:
            handle.write(b"model")
        os.makedirs(localmodel.llm_dir(self.app_data), exist_ok=True)

    def tearDown(self):
        localmodel.reset()
        shutil.rmtree(self.app_data, ignore_errors=True)

    def test_missing_model_is_a_plain_reason(self):
        server = localmodel.Server(self.app_data, "hymt", "/does/not/exist.gguf",
                                   check_health=lambda _url: False)
        ok, reason = server.start()
        self.assertFalse(ok)
        self.assertIn("model", reason.lower())

    def test_missing_runtime_is_a_plain_reason(self):
        server = localmodel.Server(self.app_data, "hymt", self.model,
                                   check_health=lambda _url: False)
        ok, reason = server.start()
        self.assertFalse(ok)
        self.assertIn("runtime", reason.lower())

    def test_a_server_that_dies_immediately_is_reported(self):
        binary = os.path.join(self.app_data, "llama-server.exe")
        open(binary, "wb").close()
        process = FakeProcess(exit_code=1)
        server = localmodel.Server(self.app_data, "hymt", self.model, binary=binary,
                                   popen=lambda *a, **k: process,
                                   check_health=lambda _url: False, spawn_wait=1)
        ok, reason = server.start()
        self.assertFalse(ok)
        self.assertIn("stopped", reason)

    def test_a_healthy_server_starts_and_writes_a_pid(self):
        binary = os.path.join(self.app_data, "llama-server.exe")
        open(binary, "wb").close()
        process = FakeProcess()
        state = {"spawned": False}

        def fake_popen(*_args, **_kwargs):
            state["spawned"] = True
            return process
        server = localmodel.Server(self.app_data, "hymt", self.model, binary=binary,
                                   popen=fake_popen,
                                   check_health=lambda _url: state["spawned"])
        ok, reason = server.start()
        self.assertTrue(ok, reason)
        self.assertTrue(os.path.exists(localmodel.pid_path(self.app_data, "hymt")))
        server.stop()
        self.assertFalse(os.path.exists(localmodel.pid_path(self.app_data, "hymt")))
        self.assertTrue(process.terminated)

    def test_one_server_per_model_for_the_session(self):
        binary = os.path.join(self.app_data, "llama-server.exe")
        open(binary, "wb").close()
        calls = []
        state = {"spawned": False}

        def fake_popen(*args, **kwargs):
            calls.append(args)
            state["spawned"] = True
            return FakeProcess()

        def fake_health(_url):
            return state["spawned"]

        with mock.patch.object(localmodel, "server_path", return_value=binary):
            ok, reason = localmodel.ensure_server(self.app_data, "hymt", self.model,
                                                  popen=fake_popen,
                                                  check_health=fake_health)
            self.assertTrue(ok, reason)
            first = localmodel.server_for("hymt")
            localmodel.ensure_server(self.app_data, "hymt", self.model,
                                     popen=fake_popen, check_health=fake_health)
        self.assertIs(first, localmodel.server_for("hymt"))
        self.assertEqual(len(calls), 1, "the server was started more than once")

    def test_stale_pid_is_cleaned_when_nothing_answers(self):
        path = localmodel.pid_path(self.app_data, "hymt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("999999")
        cleaned = localmodel.cleanup_stale(self.app_data, "hymt",
                                           check_health=lambda _url: False)
        self.assertTrue(cleaned)
        self.assertFalse(os.path.exists(path))

    def test_a_live_server_is_left_alone(self):
        path = localmodel.pid_path(self.app_data, "hymt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("999999")
        cleaned = localmodel.cleanup_stale(self.app_data, "hymt",
                                           check_health=lambda _url: True)
        self.assertFalse(cleaned)
        self.assertTrue(os.path.exists(path))

    def _exercise_adoption(self, owner_pid=4242, stored_pid=None, stop=True):
        path = localmodel.pid_path(self.app_data, "hymt")
        if stored_pid is None:
            try:
                os.remove(path)
            except OSError:
                pass
        else:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(str(stored_pid))
        state = {"alive": True, "terminated": []}

        def fake_kill(pid, sig):
            if int(pid) != int(owner_pid):
                raise AssertionError("attempted to signal the wrong process")
            if sig == 0:
                if not state["alive"]:
                    raise ProcessLookupError(errno.ESRCH, "no such process")
            else:
                state["terminated"].append(int(pid))
                state["alive"] = False

        with mock.patch.object(localmodel, "_port_owner_pid", return_value=owner_pid), \
                mock.patch.object(localmodel, "_managed_runtime_pid",
                                  side_effect=lambda pid, _app: int(pid) == int(owner_pid)), \
                mock.patch.object(localmodel.os, "kill", side_effect=fake_kill):
            ok, reason = localmodel.ensure_server(
                self.app_data, "hymt", self.model,
                check_health=lambda _url: True)
            server = localmodel.server_for("hymt")
            adopted_pid = getattr(server.process, "pid", None)
            with open(path, "r", encoding="utf-8") as handle:
                saved_pid = handle.read().strip()
            alive_before_stop = state["alive"]
            if stop:
                localmodel.stop_all()
        return ok, reason, adopted_pid, saved_pid, alive_before_stop, state["alive"], state["terminated"]

    def test_adopted_server_is_stopped_by_stop_all(self):
        result = self._exercise_adoption(stored_pid=4242)
        self.assertTrue(result[0], result[1])
        self.assertEqual(result[2], 4242)
        self.assertEqual(result[4:7], (True, False, [4242]))

    def test_healthy_port_is_adopted_when_pid_file_is_missing(self):
        result = self._exercise_adoption(stored_pid=None)
        self.assertTrue(result[0], result[1])
        self.assertEqual(result[2], 4242)
        self.assertEqual(result[3], "4242")
        self.assertEqual(result[4:7], (True, False, [4242]))

    def test_stale_pid_file_is_replaced_without_killing_healthy_server(self):
        result = self._exercise_adoption(stored_pid=9999, stop=False)
        self.assertTrue(result[0], result[1])
        self.assertEqual(result[2], 4242)
        self.assertEqual(result[3], "4242")
        self.assertEqual(result[4:7], (True, True, []))

    def test_crash_left_child_is_stopped_on_the_next_exit_path(self):
        path = localmodel.pid_path(self.app_data, "hymt")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("4242")
        localmodel.reset()  # a new app process has no in-memory Popen handle
        result = self._exercise_adoption(stored_pid=4242)
        self.assertTrue(result[0], result[1])
        self.assertEqual(result[2], 4242)
        self.assertEqual(result[4:7], (True, False, [4242]))

    def test_windows_port_owner_pid_is_parsed(self):
        output = ("  Proto  Local Address          Foreign Address        State           PID\n"
                  "  TCP    127.0.0.1:8765       0.0.0.0:0              LISTENING       4242\n")
        with mock.patch.object(localmodel.os, "name", "nt"), \
                mock.patch.object(localmodel.subprocess, "check_output", return_value=output):
            self.assertEqual(localmodel._port_owner_pid(8765), 4242)

    def test_stop_all_does_not_raise(self):
        localmodel.stop_all()

    def test_command_is_local_only(self):
        command = localmodel.server_command("llama-server", "m.gguf", 8765, threads=4)
        self.assertEqual(command[0], "llama-server")
        self.assertIn("--host", command)
        self.assertIn("127.0.0.1", command)
        self.assertIn("8765", command)
        self.assertIn("m.gguf", command)


class FallsBackWhenTheServerCannotStart(unittest.TestCase):
    """لو السيرفر مش قادر يقوم، الترجمة بتكمّل على المحرك اللي بعده."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.added = []
        localmodel.reset()

    def tearDown(self):
        for name in self.added:
            translate.ENGINE_SPECS.pop(name, None)
            translate.ENGINE_CALLS.pop(name, None)
            translate.CAPABILITIES.pop(name, None)
            translate.ENGINE_LABEL.pop(name, None)
        localmodel.reset()
        shutil.rmtree(self.folder, ignore_errors=True)

    def register(self, mode, name):
        class Fake:
            def __call__(self, texts, ctx):
                if mode == "raise":
                    raise translate.EngineError("the local engine is not available")
                return ["t:" + text for text in texts]
        translate.ENGINE_SPECS[name] = {"label": name, "kind": "free_online", "batch": 2,
                                        "context": False, "glossary": False,
                                        "formality": False, "bar_passed": True}
        translate.CAPABILITIES[name] = {"context": False, "glossary": False,
                                        "formality": False, "batch": 2}
        translate.ENGINE_LABEL[name] = name
        translate.ENGINE_CALLS[name] = Fake()
        self.added.append(name)

    def test_local_engine_without_app_data_says_why(self):
        original = dict(translate.API_KEYS)
        try:
            translate.API_KEYS.pop("app_data", None)
            translate.API_KEYS.pop("llama_server", None)
            ok, reason = translate._ensure_local_server("hymt", self.folder)
        finally:
            translate.API_KEYS.clear()
            translate.API_KEYS.update(original)
        self.assertFalse(ok)
        self.assertIn("data folder", reason)

    def test_configured_server_that_is_down_is_respected(self):
        original = dict(translate.API_KEYS)
        try:
            translate.API_KEYS["llama_server"] = "http://127.0.0.1:9"
            ok, reason = translate._ensure_local_server("hymt", self.folder)
        finally:
            translate.API_KEYS.clear()
            translate.API_KEYS.update(original)
        self.assertFalse(ok)
        self.assertIn("127.0.0.1:9", reason)

    def test_the_chain_moves_on_when_the_local_engine_fails(self):
        self.register("raise", "fake_local")
        self.register("good", "fake_good")
        with mock.patch.object(translate, "ENGINES", ["fake_local", "fake_good"]), \
                mock.patch.object(translate, "AUTO_ORDER", ("fake_local", "fake_good")):
            rows = [[0, 900, "Hello"], [1000, 1900, "Bye"]]
            result, used, failures = translate.translate_rows_with_fallback(
                self.folder, "en", "ar", rows)
        self.assertEqual(used, "fake_good")
        self.assertEqual([row[2] for row in result], ["t:Hello", "t:Bye"])
        self.assertEqual(failures[0][0], "fake_local")


class OneClickSetup(unittest.TestCase):
    """خطوة واحدة من الواجهة: الموديل والمشغّل بيتنزّلوا سوا.

    engine.py بيستورد الواجهة القديمة اللي محتاجة tkinter، وtkinter مش موجود في
    بيئة البناء دي، فبنفحص الربط من المصدر نفسه بدل ما نستورد الملف.
    """

    @staticmethod
    def _source():
        with open(os.path.join(os.path.dirname(os.path.dirname(
                os.path.abspath(__file__))), "engine.py"), encoding="utf-8") as handle:
            return handle.read()

    @staticmethod
    def _function_body(source, name):
        start = source.index("def %s(" % name)
        rest = source[start + 4:]
        end = rest.find("\ndef ")
        return rest if end < 0 else rest[:end]

    def test_download_installs_the_runtime_in_the_same_step(self):
        body = self._function_body(self._source(), "download_local_model")
        self.assertIn("localmodel.install_runtime", body)
        self.assertIn("download_model", body)

    def test_stop_on_exit_closes_the_local_servers(self):
        body = self._function_body(self._source(), "local_engine_stop")
        self.assertIn("localmodel.stop_all", body)

    def test_the_app_tells_the_engine_where_its_data_lives(self):
        source = self._source()
        self.assertIn('"app_data": _vc.APP_DATA', source)
        self.assertIn('"models_dir": _vc.MODELS_DIR', source)

    def test_exit_path_stops_the_servers_before_quitting(self):
        with open(os.path.join(os.path.dirname(os.path.dirname(
                os.path.abspath(__file__))), "video_clean.py"), encoding="utf-8") as handle:
            source = handle.read()
        body = self._function_body(source, "hard_exit") if "def hard_exit(" in source else source
        self.assertIn("stop_all", body)


class FreeAndKeyless(unittest.TestCase):
    def test_the_setup_path_only_touches_free_engines(self):
        for name in translate.LOCAL_MODEL_ENGINES:
            self.assertIn(name, translate.FREE_ENGINES, name)
            self.assertFalse(translate.is_paid(name), name)
            self.assertNotIn(name, translate.PAID_ENGINES, name)

    def test_the_runtime_is_pinned_and_offline_after_setup(self):
        pin = translate.RUNTIME_PIN
        self.assertTrue(pin["licence"])
        self.assertGreater(int(pin["bytes"]), 0)
        self.assertEqual(localmodel.DEFAULT_PORTS["hymt"], 8765)


if __name__ == "__main__":
    unittest.main()
