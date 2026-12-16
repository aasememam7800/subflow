# -*- coding: utf-8 -*-
import hashlib
import io
import json
import os
import sys
import tempfile
import threading
import unittest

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

    def test_bad_sha_never_activates_and_keeps_part(self):
        bad = b"Z" * len(DATA)
        with self.assertRaises(hymt3.HyMT3Error):
            hymt3.download_model(
                self.dir, spec_for(), consent=True,
                opener=lambda req, timeout=0: FakeResponse(bad))
        self.assertFalse(os.path.exists(
            os.path.join(self.dir, "hy-mt3.gguf")))
        self.assertTrue(os.path.exists(
            os.path.join(self.dir, "hy-mt3.gguf.part")))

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
    def __init__(self):
        self._poll = None

    def poll(self):
        return self._poll

    def terminate(self):
        self._poll = 0

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self._poll = -9


class ServerClientTests(unittest.TestCase):
    def test_server_localhost_key_and_health(self):
        calls = []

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
        sys.modules.setdefault("diag", type(sys)("diag"))
        import translate
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(translate.engine_ready("hy-mt3", d, "en", "ar"))
            descriptors = translate._engine_descriptors(d, "en", "ar")
            hy = [x for x in descriptors if x.engine_id == "hy-mt3"][0]
            self.assertFalse(hy.ready)


if __name__ == "__main__":
    unittest.main()
