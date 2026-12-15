# -*- coding: utf-8 -*-
"""اختبارات التحديث: منطق صافي بلا شبكة، وطبقة HTTP مزيّفة.

مفيش اتصال بأي حاجة هنا: كل نداء شبكة بيتبدّل بدالة بترد ببيانات جاهزة، عشان
الحالات الصعبة (مفيش نت، GitHub رافض، بصمة غلط) تختبر من غير ما نستنى شبكة.
"""

import hashlib
import os
import shutil
import tempfile
import unittest

import updates

SHA = "b" * 64


class FakeResponse:
    """رد مزيّف: نفس الواجهة اللي التنزيل بيستخدمها."""

    def __init__(self, data, length=None):
        self.data = data
        self.position = 0
        self.headers = {"Content-Length": str(len(data) if length is None else length)}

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


def asset(name, size=2048, digest="", url=None):
    return {"name": name, "size": size, "digest": digest,
            "browser_download_url": url or "https://example.invalid/" + name}


def release(tag, assets=(), draft=False):
    return {"tag_name": tag, "draft": draft, "html_url": "https://example.invalid/tag/" + tag,
            "assets": list(assets)}


class Versions(unittest.TestCase):
    def test_numbers_compare_as_numbers(self):
        self.assertTrue(updates.is_newer("3.4.10", "3.4.9"))
        self.assertFalse(updates.is_newer("3.4.9", "3.4.10"))

    def test_prefixes_are_ignored(self):
        self.assertTrue(updates.is_newer("v3.5", "3.4.36"))
        self.assertFalse(updates.is_newer("v3.4.36", "3.4.36"))

    def test_shorter_version_is_padded(self):
        self.assertTrue(updates.is_newer("3.5", "3.4.99"))
        self.assertFalse(updates.is_newer("3.4", "3.4.1"))

    def test_garbage_is_never_newer(self):
        self.assertFalse(updates.is_newer("", "3.4.36"))
        self.assertFalse(updates.is_newer("latest", "3.4.36"))
        self.assertFalse(updates.is_newer("3.4.36", "nightly"))


class Evaluate(unittest.TestCase):
    def test_no_releases(self):
        self.assertEqual(updates.evaluate([], "3.4.36")["state"], updates.NO_RELEASES)

    def test_bad_reply_shape(self):
        self.assertEqual(updates.evaluate({"message": "Not Found"}, "3.4.36")["state"],
                         updates.BAD_REPLY)

    def test_current_when_nothing_is_newer(self):
        result = updates.evaluate([release("v3.4.36", [asset("SubFlow-3.4.36-setup.exe")])],
                                  "3.4.36")
        self.assertEqual(result["state"], updates.CURRENT)

    def test_newer_release_with_installer(self):
        result = updates.evaluate([release("v3.4.37",
                                           [asset("SubFlow-3.4.37-setup.exe", size=1048576,
                                                  digest="sha256:" + SHA)])], "3.4.36")
        self.assertEqual(result["state"], updates.OK)
        self.assertEqual(result["version"], "v3.4.37")
        self.assertEqual(result["sha256"], SHA)
        self.assertEqual(result["size"], 1048576)
        self.assertIn("3.4.37", result["url"])

    def test_sha256_sidecar_is_found(self):
        result = updates.evaluate([release("v3.4.37", [
            asset("SubFlow-3.4.37-setup.exe"),
            asset("SubFlow-3.4.37-setup.exe.sha256")])], "3.4.36")
        self.assertEqual(result["state"], updates.OK)
        self.assertEqual(result["sha256"], "")
        self.assertTrue(result["sha_url"].endswith(".sha256"))

    def test_release_without_installer_asset(self):
        result = updates.evaluate([release("v3.4.37", [asset("notes.txt")])], "3.4.36")
        self.assertEqual(result["state"], updates.NO_ASSET)
        self.assertEqual(result["version"], "v3.4.37")

    def test_drafts_are_skipped(self):
        result = updates.evaluate([release("v3.9.0", [asset("SubFlow-3.9.0-setup.exe")],
                                           draft=True)], "3.4.36")
        self.assertEqual(result["state"], updates.CURRENT)

    def test_asset_name_must_match_the_pattern(self):
        result = updates.evaluate([release("v3.4.37", [asset("SubFlow-setup.exe")])], "3.4.36")
        self.assertEqual(result["state"], updates.NO_ASSET)


class Check(unittest.TestCase):
    def test_ok(self):
        fake = lambda _url: [release("v3.4.37", [asset("SubFlow-3.4.37-setup.exe",
                                                       digest="sha256:" + SHA)])]
        result = updates.check_for_update("3.4.36", get_json=fake)
        self.assertEqual(result["state"], updates.OK)

    def test_rate_limited(self):
        def fake(_url):
            raise updates.UpdateError(updates.RATE_LIMITED, "HTTP 403")
        result = updates.check_for_update("3.4.36", get_json=fake)
        self.assertEqual(result["state"], updates.RATE_LIMITED)

    def test_no_network(self):
        def fake(_url):
            raise updates.UpdateError(updates.NO_NETWORK, "name resolution")
        self.assertEqual(updates.check_for_update("3.4.36", get_json=fake)["state"],
                         updates.NO_NETWORK)

    def test_unexpected_exception_is_a_state_not_a_traceback(self):
        def fake(_url):
            raise ValueError("boom")
        self.assertEqual(updates.check_for_update("3.4.36", get_json=fake)["state"],
                         updates.BAD_REPLY)

    def test_messages_are_plain_text(self):
        self.assertIn("3.4.37", updates.message({"state": updates.OK, "version": "v3.4.37",
                                                 "size": 5 * 1024 * 1024}))
        for state in (updates.CURRENT, updates.NO_RELEASES, updates.RATE_LIMITED,
                      updates.NO_NETWORK, updates.NO_ASSET, updates.BAD_REPLY, updates.BAD_HASH):
            text = updates.message({"state": state})
            self.assertTrue(text)
            self.assertNotIn("Traceback", text)


class Download(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.target = os.path.join(self.folder, "SubFlow-3.4.37-setup.exe")
        self.payload = b"pretend this is an installer" * 100
        self.good_sha = hashlib.sha256(self.payload).hexdigest()

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def stream(self, data=None, length=None):
        body = self.payload if data is None else data
        return lambda _url: FakeResponse(body, length)

    def test_matching_hash_is_accepted(self):
        path = updates.download_installer("https://example.invalid/x", self.target,
                                          self.good_sha, open_stream=self.stream())
        self.assertEqual(path, self.target)
        with open(path, "rb") as handle:
            self.assertEqual(handle.read(), self.payload)
        self.assertFalse(os.path.exists(self.target + ".part"))

    def test_wrong_hash_is_rejected_and_deleted(self):
        with self.assertRaises(updates.UpdateError) as caught:
            updates.download_installer("https://example.invalid/x", self.target,
                                       "c" * 64, open_stream=self.stream())
        self.assertEqual(caught.exception.state, updates.BAD_HASH)
        self.assertFalse(os.path.exists(self.target))
        self.assertFalse(os.path.exists(self.target + ".part"))

    def test_no_published_hash_means_no_download(self):
        with self.assertRaises(updates.UpdateError) as caught:
            updates.download_installer("https://example.invalid/x", self.target, "",
                                       open_stream=self.stream())
        self.assertEqual(caught.exception.state, updates.BAD_HASH)
        self.assertFalse(os.path.exists(self.target))

    def test_size_mismatch_is_rejected(self):
        with self.assertRaises(updates.UpdateError) as caught:
            updates.download_installer("https://example.invalid/x", self.target,
                                       self.good_sha, open_stream=self.stream(),
                                       size=len(self.payload) + 1)
        self.assertEqual(caught.exception.state, updates.BAD_HASH)
        self.assertFalse(os.path.exists(self.target))

    def test_sha_can_come_from_the_sidecar(self):
        path = updates.download_installer(
            "https://example.invalid/x", self.target, "",
            open_stream=self.stream(), get_sha=lambda: self.good_sha)
        self.assertTrue(os.path.exists(path))

    def test_cancel_leaves_nothing_behind(self):
        class Cancelled:
            def is_set(self):
                return True
        with self.assertRaises(updates.UpdateError):
            updates.download_installer("https://example.invalid/x", self.target,
                                       self.good_sha, open_stream=self.stream(),
                                       cancel=Cancelled())
        self.assertFalse(os.path.exists(self.target))
        self.assertFalse(os.path.exists(self.target + ".part"))

    def test_sha_file_parsing(self):
        text = ("%s  SubFlow-3.4.37-setup.exe\n" % self.good_sha).encode("utf-8")
        value = updates.read_sha_file("https://example.invalid/x.sha256",
                                      get_stream=lambda _url: FakeResponse(text))
        self.assertEqual(value, self.good_sha)

    def test_sha_file_without_a_hash(self):
        value = updates.read_sha_file("https://example.invalid/x.sha256",
                                      get_stream=lambda _url: FakeResponse(b"nope"))
        self.assertEqual(value, "")


class Launch(unittest.TestCase):
    def test_non_windows_refuses_quietly(self):
        if os.name == "nt":
            self.skipTest("Windows: the installer path is real here")
        ok, reason = updates.launch_installer("C:/does/not/exist.exe")
        self.assertFalse(ok)
        self.assertTrue(reason)


if __name__ == "__main__":
    unittest.main()
