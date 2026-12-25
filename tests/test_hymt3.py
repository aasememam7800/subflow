# -*- coding: utf-8 -*-
import diagstub  # noqa: E402
import hashlib
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import hymt3  # noqa: E402

DATA = b"fake-gguf-model-bytes" * 100


def spec_for(data=DATA):
    return hymt3.ModelSpec(url="https://example.invalid/model.gguf",
                           filename="hy-mt3.gguf", size=len(data),
                           sha256=hashlib.sha256(data).hexdigest())


class FakeResponse:
    def __init__(self, body, status=200, headers=None):
        self._buf = io.BytesIO(body)
        self.status = status
        self.headers = headers or {}

    def read(self, n=-1):
        return self._buf.read(n)

    def getcode(self):
        return self.status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def test_no_consent_no_download(self):
        with self.assertRaises(hymt3.HyMT3Error) as ctx:
            hymt3.download_model(self.dir, spec_for(), consent=False)
        self.assertEqual(ctx.exception.kind, "policy")
        self.assertFalse(os.listdir(self.dir))

    def test_fresh_download_verifies_and_activates(self):
        stages = []
        path = hymt3.download_model(
            self.dir, spec_for(), consent=True,
            progress=lambda d, t, s, r: stages.append(s),
            opener=lambda req, timeout=0: FakeResponse(
                DATA, headers={"ETag": '"v1"'}))
        self.assertEqual(open(path, "rb").read(), DATA)
        self.assertIn("verifying", stages)
        self.assertTrue(hymt3.verify_model(self.dir, spec_for()))

    def test_resume_206_with_etag(self):
        spec = spec_for()
        part = os.path.join(self.dir, "hy-mt3.gguf.part")
        open(part, "wb").write(DATA[:500])
        hymt3._write_meta(part, {"url": spec.url, "sha256": spec.sha256,
                                 "size": spec.size, "etag": '"v1"'})
        seen = {}

        def opener(req, timeout=0):
            seen.update(dict(req.header_items()))
            return FakeResponse(DATA[500:], status=206, headers={
                "Content-Range": "bytes 500-%d/%d" % (len(DATA) - 1,
                                                      len(DATA)),
                "ETag": '"v1"'})

        hymt3.download_model(self.dir, spec, consent=True, opener=opener)
        self.assertEqual(seen.get("Range"), "bytes=500-")
        self.assertEqual(seen.get("If-range"), '"v1"')
        self.assertTrue(hymt3.verify_model(self.dir, spec))

    def test_200_on_resume_restarts_not_appends(self):
        spec = spec_for()
        part = os.path.join(self.dir, "hy-mt3.gguf.part")
        open(part, "wb").write(b"X" * 500)
        hymt3._write_meta(part, {"url": spec.url, "sha256": spec.sha256,
                                 "size": spec.size, "etag": '"old"'})
        hymt3.download_model(
            self.dir, spec, consent=True,
            opener=lambda req, timeout=0: FakeResponse(DATA, status=200))
        self.assertTrue(hymt3.verify_model(self.dir, spec))

    def test_bad_sha_never_activates_and_drops_the_complete_part(self):
        """حجم صح وبصمة غلط: الجزء ده كامل ومش النموذج، فما يفضلش على القرص.

        الحجم بيتأكد قبل البصمة، فالوصول للبصمة معناه إن مفيش بايت ناقص
        نستكمله. الاحتفاظ بيه كان بيخلي كل محاولة جاية تقرا نفس البايتات
        الغلط وتفشل، والنموذج ما يتركبش أبدًا.
        """
        bad = b"Z" * len(DATA)
        with self.assertRaises(hymt3.HyMT3Error):
            hymt3.download_model(
                self.dir, spec_for(), consent=True,
                opener=lambda req, timeout=0: FakeResponse(bad))
        self.assertFalse(os.path.exists(
            os.path.join(self.dir, "hy-mt3.gguf")))
        self.assertFalse(os.path.exists(
            os.path.join(self.dir, "hy-mt3.gguf.part")),
            "the part that failed the fingerprint was kept for a resume that "
            "can never succeed")

    def test_a_part_that_can_never_match_is_dropped_and_the_next_attempt_installs(self):
        """الباب هنا هو باب الاستكمال: جزء كامل موجود على القرص قبل الطلب.

        السيرفر الحقيقي بيرد 416 على Range بيبدأ عند آخر بايت، والكود القديم
        كان بيقرا 416 على إنها «الملف كامل» وبعدين يفشل على البصمة ويسيب
        الجزء - فالمحاولة اللي بعدها بتعمل نفس الحاجة بالظبط.
        """
        spec = spec_for()
        part = os.path.join(self.dir, "hy-mt3.gguf.part")
        with open(part, "wb") as handle:
            handle.write(b"Z" * len(DATA))
        hymt3._write_meta(part, {"url": spec.url, "sha256": spec.sha256,
                                 "size": spec.size, "etag": '"v1"'})
        asked = []

        def server(request, timeout=0):
            headers = {key.lower(): value for key, value in request.header_items()}
            asked.append(headers)
            if headers.get("range"):
                raise urllib.error.HTTPError(
                    spec.url, 416, "range not satisfiable", {}, None)
            return FakeResponse(DATA, headers={"ETag": '"v1"'})

        with self.assertRaises(hymt3.HyMT3Error):
            hymt3.download_model(self.dir, spec, consent=True, opener=server)
        self.assertFalse(os.path.exists(part),
                         "the part was kept, so every later attempt re-reads it")
        hymt3.download_model(self.dir, spec, consent=True, opener=server)
        self.assertNotIn("range", asked[-1],
                         "the second attempt asked for a range instead of starting over")
        self.assertTrue(hymt3.verify_model(self.dir, spec))

    def test_cancel_keeps_partial_for_resume(self):
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(hymt3.HyMT3Error):
            hymt3.download_model(
                self.dir, spec_for(), consent=True, cancel=cancel,
                opener=lambda req, timeout=0: FakeResponse(DATA))
        self.assertTrue(os.path.exists(
            os.path.join(self.dir, "hy-mt3.gguf.part")))


class FakeProcess:
    def __init__(self, pid=4242):
        self._poll = None
        self.pid = pid

    def poll(self):
        return self._poll

    def terminate(self):
        self._poll = 0

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self._poll = -9


class ServerClientTests(unittest.TestCase):
    def _owner(self, pid):
        """صاحب البورت اللي النظام هيقوله. None = النظام مش عارف."""
        real = hymt3._port_owner_pid
        hymt3._port_owner_pid = lambda port: pid
        self.addCleanup(lambda: setattr(hymt3, "_port_owner_pid", real))

    def test_server_localhost_key_and_health(self):
        calls = []
        self._owner(4242)

        def popen(args, **kw):
            calls.append(args)
            return FakeProcess()

        server = hymt3.LlamaServer(
            "llama-server", "model.gguf", popen=popen, health_timeout=2,
            opener=lambda req, timeout=0: FakeResponse(b"{}", 200))
        server.start()
        args = calls[0]
        self.assertIn("127.0.0.1", args)
        self.assertEqual(args[args.index("--host") + 1], "127.0.0.1")
        self.assertTrue(args[args.index("--api-key") + 1])
        server.stop()
        self.assertIsNone(server.process)

    def test_client_parses_and_classifies(self):
        class Srv:
            base_url = "http://127.0.0.1:9"
            api_key = "secret-key"
            port = 9

            def _port_belongs_to_us(self):
                return True

        body = json.dumps({"choices": [
            {"message": {"content": " مرحبا 123 "}}]}).encode()
        client = hymt3.HyMT3Client(
            Srv(), opener=lambda req, timeout=0: FakeResponse(body))
        self.assertEqual(client.translate_one("hello 123", "en", "ar"),
                         "مرحبا 123")

        def boom(req, timeout=0):
            raise TimeoutError("timed out")

        client = hymt3.HyMT3Client(Srv(), opener=boom)
        with self.assertRaises(hymt3.HyMT3Error) as ctx:
            client.translate_one("x", "en", "ar")
        self.assertEqual(ctx.exception.kind, "transient")


class PortOwnerTests(unittest.TestCase):
    """البورت اللي بنبعت عليه نص المستخدم لازم يكون بتاع خادمنا.

    /health بيرد 200 من أي خادم، فحدوده الوحيدة إن «فيه حد بيرد». العملية اللي
    كسبت سباق البورت بين `_free_port` والتنفيذ كانت بتاخد الترجمة كلها.
    """

    def _owner(self, pid):
        real = hymt3._port_owner_pid
        hymt3._port_owner_pid = lambda port: pid
        self.addCleanup(lambda: setattr(hymt3, "_port_owner_pid", real))

    def _server(self, calls):
        def popen(args, **kw):
            calls.append(args)
            return FakeProcess(pid=4242)

        return hymt3.LlamaServer(
            "llama-server", "model.gguf", popen=popen, health_timeout=0.4,
            opener=lambda req, timeout=0: FakeResponse(b"{}", 200))

    def test_a_server_that_is_not_ours_on_the_port_is_refused(self):
        calls = []
        self._owner(999999)
        server = self._server(calls)
        with self.assertRaises(hymt3.HyMT3Error) as caught:
            server.start()
        self.assertIn("another process", str(caught.exception))
        self.assertEqual(3, len(calls), "it did not retry on a fresh port")
        self.assertIsNone(server.process, "a refused server was left running")

    def test_our_own_server_on_the_port_is_accepted(self):
        calls = []
        self._owner(4242)
        server = self._server(calls)
        self.assertIs(server, server.start())
        self.assertEqual(1, len(calls))
        server.stop()

    def test_a_platform_that_cannot_name_the_owner_still_starts(self):
        """مش قادرين نعرف صاحب البورت ≠ فيه حد تاني: الغياب مش دليل."""
        calls = []
        self._owner(None)
        server = self._server(calls)
        self.assertIs(server, server.start())
        server.stop()

    def test_an_unknown_owner_with_a_dead_server_is_not_accepted(self):
        """لما السؤال مش له جواب، الحكم على العملية اللي شغلناها.

        الباب هنا `_port_belongs_to_us` نفسها، واللي بينادي عليها `start`.
        الحالة اللي بتفرق: النظام مش عارف مين ماسك البورت، والعملية اللي
        شغلناها ماتت - يعني اللي بيرد مش بتاعنا مهما كان.
        """
        self._owner(None)
        server = self._server([])
        server.port = 1234
        server.process = FakeProcess(pid=4242)
        self.assertTrue(server._port_belongs_to_us(),
                        "a live process of ours was refused when the owner is unknown")
        server.process._poll = 0
        self.assertFalse(server._port_belongs_to_us(),
                         "a dead server of ours was accepted because the owner was unknown")


class ManagerTests(unittest.TestCase):
    def test_not_ready_until_verified_and_binary(self):
        with tempfile.TemporaryDirectory() as d:
            manager = hymt3.HyMT3Manager(d, spec=spec_for())
            self.assertFalse(manager.ready())
            manager.install(consent=True,
                            opener=lambda req, timeout=0: FakeResponse(DATA))
            self.assertTrue(manager.model_verified())
            self.assertFalse(manager.ready())  # لا llama-server بعد
            open(os.path.join(d, "llama-server"), "w").write("x")
            self.assertTrue(manager.ready())

    def test_translate_fallback_descriptor_ready_only_when_real(self):
        diagstub.install()
        import translate
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(translate.engine_ready("hy-mt3", d, "en", "ar"))
            descriptors = translate._engine_descriptors(d, "en", "ar")
            hy = [x for x in descriptors if x.engine_id == "hy-mt3"][0]
            self.assertFalse(hy.ready)


class BundledManifestTests(unittest.TestCase):
    def test_official_manifest_pinned_and_configured(self):
        with tempfile.TemporaryDirectory() as d:
            spec = hymt3.load_spec(d, environ={})
        self.assertTrue(spec.configured)
        self.assertEqual(spec.repo, "tencent/Hy-MT3-1.8B-GGUF")
        self.assertEqual(
            spec.revision, "02969629feae5b30a9c084179517a5de188f8862")
        self.assertEqual(spec.filename, "Hy-MT3-1.8B-Q4_K_M.gguf")
        self.assertEqual(spec.size, 1348432160)
        self.assertEqual(
            spec.sha256,
            "bae6e591103654ff43ef0de7d1492f6e6df1f955505f6bb2cc52e86fc399a942")
        self.assertEqual(spec.license, "Apache-2.0")
        self.assertEqual(
            spec.url,
            "https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF/resolve/"
            "02969629feae5b30a9c084179517a5de188f8862/"
            "Hy-MT3-1.8B-Q4_K_M.gguf")

    def test_models_dir_manifest_overrides_bundled(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "hymt3.json"), "w",
                      encoding="utf-8") as handle:
                json.dump({"url": "https://example.invalid/x.gguf",
                           "filename": "x.gguf", "size": 3,
                           "sha256": "a" * 64}, handle)
            spec = hymt3.load_spec(d, environ={})
        self.assertEqual(spec.filename, "x.gguf")
        self.assertEqual(spec.size, 3)
        # حقول النسب تبقى من المثبّت إن لم يتجاوزها المحلي
        self.assertEqual(spec.license, "Apache-2.0")

    def test_env_overrides_bundled(self):
        with tempfile.TemporaryDirectory() as d:
            spec = hymt3.load_spec(
                d, environ={"SUBFLOW_HYMT3_SIZE": "42"})
        self.assertEqual(spec.size, 42)
        self.assertEqual(spec.repo, "tencent/Hy-MT3-1.8B-GGUF")

class MidSessionTakeoverTests(unittest.TestCase):
    """خادمنا بيموت وسط الشغل، وحد تاني بياخد البورت: السطر الجاي ما يتبعتش.

    الفحص وقت التشغيل لوحده كان بيخلّي العنوان أوسع من الميكانيزم: العنوان
    بيقول «مش بيبعت غير لخادمه»، والكود كان بيسأل مرة واحدة عند التشغيل.
    """

    def _free_port(self):
        probe = socket.socket()
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        return port

    def _foreign_listener(self):
        """عملية تانية بجد ماسكة البورت - مش محاكاة."""
        port = self._free_port()
        script = (
            "import socket, sys, time\n"
            "s = socket.socket()\n"
            "s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)\n"
            "s.bind(('127.0.0.1', %d))\n"
            "s.listen(1)\n"
            "sys.stdout.write('ready\\n')\n"
            "sys.stdout.flush()\n"
            "time.sleep(60)\n" % port)
        child = subprocess.Popen([sys.executable, "-c", script],
                                 stdout=subprocess.PIPE)

        def stop_child():
            child.kill()
            child.wait()
            child.stdout.close()

        self.addCleanup(stop_child)
        line = child.stdout.readline()
        self.assertEqual(b"ready", line.strip(), "the listener never bound")
        return port, child

    def _server(self, port, pid=4242, dead=False):
        server = hymt3.LlamaServer("llama-server", "model.gguf",
                                   health_timeout=0.2)
        server.port = port
        server.process = FakeProcess(pid=pid)
        if dead:
            server.process._poll = 0
        return server

    def test_a_dead_server_and_a_stranger_on_the_port_stops_the_next_send(self):
        port, child = self._foreign_listener()
        server = self._server(port, pid=child.pid + 1, dead=True)
        sent = []

        def opener(request, timeout=0):
            sent.append(request)
            return FakeResponse(b"{}", 200)

        client = hymt3.HyMT3Client(server, opener=opener)
        with self.assertRaises(hymt3.HyMT3Error) as caught:
            client.translate_one("hello", "en", "ar")
        self.assertEqual([], sent, "the text was sent to the process on the port")
        message = str(caught.exception)
        self.assertIn(str(port), message, "the message does not name the port")
        self.assertIn("Nothing was sent", message)
        self.assertIn("files on disk", message)
        self.assertEqual("config", caught.exception.kind,
                         "a takeover must stop the run, not be retried")

    def test_an_owner_that_is_not_ours_stops_the_send_even_while_ours_lives(self):
        port = self._free_port()
        server = self._server(port, pid=4242)
        real = hymt3._port_owner_pid
        hymt3._port_owner_pid = lambda candidate: 999999
        self.addCleanup(lambda: setattr(hymt3, "_port_owner_pid", real))
        sent = []
        client = hymt3.HyMT3Client(
            server, opener=lambda request, timeout=0: sent.append(request))
        with self.assertRaises(hymt3.HyMT3Error) as caught:
            client.translate_one("hello", "en", "ar")
        self.assertEqual([], sent)
        self.assertIn("Nothing was sent", str(caught.exception))

    def test_the_refusal_names_the_line_and_the_lines_before_it_were_sent(self):
        port = self._free_port()
        server = self._server(port, pid=4242)
        answers = [4242, 4242, 999999]          # ours for line 1, a stranger after
        real = hymt3._port_owner_pid

        def owner(candidate):
            return answers.pop(0) if answers else 999999

        hymt3._port_owner_pid = owner
        self.addCleanup(lambda: setattr(hymt3, "_port_owner_pid", real))
        body = json.dumps({"choices": [{"message": {"content": "مرحبا"}}]}).encode()
        sent = []

        def opener(request, timeout=0):
            sent.append(request)
            return FakeResponse(body, 200)

        client = hymt3.HyMT3Client(server, opener=opener)
        with self.assertRaises(hymt3.HyMT3Error) as caught:
            client.translate_texts(["one", "two", "three"], "en", "ar")
        self.assertEqual(1, len(sent), "the second line was sent to the stranger")
        self.assertIn("line 2 of 3", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
