# -*- coding: utf-8 -*-
"""تنزيل حزمة الترجمة: الكتابة على القرص، والاستكمال من نفس البايت.

الحزمة ٨٠ ميجا. قبل كده كانت بتتجمع في الذاكرة (io.BytesIO) وتتكتب مرة
واحدة، فلو النت قطع أو المستخدم وقّف، كل اللي نزل بيروح والمرة الجاية
بتبدأ من الصفر. دلوقتي التنزيل بيتكتب جزء جزء على القرص، والجزء الناقص
بيفضل في مكانه مع علامة (url + الحجم الكلي + etag)، والمرة الجاية بيكمّل
بـRange من نفس البايت.

الاختبارات هنا بتشتغل على سيرفر وهمي (urlopen مستبدل) عشان تشوف السلوك
نفسه: كم بايت اتنزّل، هل الاستكمال طلب نفس البايت، وهل العلامة التالفة أو
المختلفة بتبدأ من الأول بدل ما تلزق نصين.
"""
import io
import json
import os
import tempfile
import unittest
import zipfile

import translate


def blob_of(package):
    """البلوب اللي جوّه الحزمة: للمقارنة بين اللي نزل والنسخة اللي السيرفر بعتها."""
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        return archive.read("model/blob.bin")


def make_package(size=200000):
    """زيب فيه ملف بحجم معروف: نفس شكل .argosmodel من غير نت."""
    buffer = io.BytesIO()
    # من غير ضغط: الحزمة الحقيقية ٨٠ ميجا، ولازم الحجم هنا يبقى كبير فعلًا
    # عشان الإلغاء يحصل في نص التنزيل مش بعد ما خلص.
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        archive.writestr("model/package.json", b'{"ok": true}')
        archive.writestr("model/blob.bin", os.urandom(size))
    return buffer.getvalue()


class FakeResponse(object):
    def __init__(self, payload, status=200, etag='"abc"', length=None,
                 content_range=None):
        self.payload = payload
        self.status = status
        self.headers = {"ETag": etag}
        if length is not None:
            self.headers["Content-Length"] = str(length)
        if content_range is not None:
            self.headers["Content-Range"] = content_range

    def read(self, size=-1):
        if size is None or size < 0:
            chunk, self.payload = self.payload, b""
            return chunk
        chunk, self.payload = self.payload[:size], self.payload[size:]
        return chunk

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FakeServer(object):
    """سيرفر بيحترم Range زي argos-net، وبيعرف يرفضه أو يرد بنطاق غلط."""

    def __init__(self, payload, honour_range=True, etag='"abc"', misaligned=False):
        self.payload = payload
        self.honour_range = honour_range
        self.etag = etag
        self.misaligned = misaligned
        self.requests = []

    def __call__(self, request, timeout=None):
        headers = dict(request.header_items())
        self.requests.append(headers)
        start = 0
        value = headers.get("Range") or headers.get("range")
        tag = headers.get("If-Range") or headers.get("If-range") or headers.get("if-range")
        if tag and tag != self.etag:
            # النسخة اللي على العنوان مش اللي البايتات دي منها: الملف كله
            return FakeResponse(self.payload, status=200, etag=self.etag,
                                length=len(self.payload))
        if value and self.honour_range:
            start = int(value.split("=")[1].split("-")[0])
            body = self.payload[start:]
            reported = 0 if self.misaligned else start
            return FakeResponse(body, status=206, etag=self.etag, length=len(body),
                                content_range="bytes %d-%d/%d"
                                % (reported, reported + len(body) - 1,
                                   len(self.payload)))
        body = self.payload[start:]
        return FakeResponse(body, status=200, etag=self.etag, length=len(body))


class DownloadTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.target = os.path.join(self.folder, "model.tmp")
        self.payload = make_package()
        self._real = translate.urllib.request.urlopen
        translate.PACKAGES.setdefault("en-ar", "1")
        translate.BASE_URL = "https://example.test/v1/"

    def tearDown(self):
        translate.urllib.request.urlopen = self._real

    def serve(self, server):
        translate.urllib.request.urlopen = server
        return server

    def test_it_writes_to_disk_and_extracts_the_package(self):
        server = self.serve(FakeServer(self.payload))
        seen = []
        translate.download("en-ar", self.target, progress=lambda read, total: seen.append((read, total)))
        self.assertEqual(1, len(server.requests), "the download made more than one request")
        self.assertFalse(os.path.exists(self.target + ".part"),
                         "the part file was left behind after a complete download")
        self.assertTrue(os.path.isdir(os.path.join(self.target, "model")))
        self.assertEqual(seen[-1][0], seen[-1][1], "progress did not reach the total")
        self.assertEqual(len(self.payload), seen[-1][1])

    def test_a_cancelled_download_keeps_what_it_got_and_resumes_from_there(self):
        import threading
        cancel = threading.Event()
        payload = self.payload
        part = self.target + ".part"

        class CancelAfterTwoReads(FakeResponse):
            def __init__(inner, response):
                FakeResponse.__init__(inner, payload, status=response.status,
                                      length=len(payload))
                inner.reads = 0

            def read(inner, size=-1):
                chunk = FakeResponse.read(inner, size)
                inner.reads += 1
                if inner.reads >= 2:
                    cancel.set()          # زي ما المستخدم دوس «وقف»
                return chunk

        inner = FakeServer(payload)
        translate.urllib.request.urlopen = lambda request, timeout=None: CancelAfterTwoReads(
            inner(request, timeout))
        with self.assertRaises(RuntimeError):
            translate.download("en-ar", self.target, cancel=cancel)
        self.assertTrue(os.path.exists(part), "a cancelled download threw its work away")
        kept = os.path.getsize(part)
        self.assertGreater(kept, 0, "nothing was kept on disk after the cancel")
        self.assertLess(kept, len(payload), "the download finished before it was cancelled")

        state = translate.download_state("en-ar", self.target)
        self.assertTrue(state["resumable"], "the part file is not resumable")
        self.assertEqual(kept, state["bytes"])

        server2 = self.serve(FakeServer(payload))
        translate.download("en-ar", self.target)
        self.assertIn("Range", server2.requests[0],
                      "the resume did not ask for a byte range")
        self.assertEqual("bytes=%d-" % kept, server2.requests[0]["Range"])
        self.assertTrue(os.path.isdir(os.path.join(self.target, "model")))

    def test_a_server_that_refuses_the_range_starts_clean_instead_of_splicing(self):
        """سيرفر بيرد الملف كله: التنزيل يبدأ من الأول، مش يضيف على اللي على القرص.

        الفحص على الطلبات والبايتات، مش على إن الفك نجح: zipfile بيقرا الفهرس
        من آخر الملف، فملف متلزوق قدامه بايتات زيادة بيتفك عادي - واختبار
        بيعتمد على الفك كان بيعدّي والاستكمال لسه بيلزق نصين.
        """
        part = self.target + ".part"
        with open(part, "wb") as handle:
            handle.write(b"old-bytes")
        with open(part + ".json", "w", encoding="utf-8") as handle:
            json.dump({"url": translate.BASE_URL + "translate-en-ar-1.argosmodel",
                       "total": len(self.payload), "etag": '"abc"'}, handle)
        server = self.serve(FakeServer(self.payload, honour_range=False))
        # البايتات اللي على القرص لحظة الفك: لازم تبقى الحزمة نفسها بالظبط
        seen = []
        real_zip = translate.zipfile.ZipFile

        def watching_zip(path, *args, **kwargs):
            with open(path, "rb") as handle:
                seen.append(handle.read())
            return real_zip(path, *args, **kwargs)

        translate.zipfile.ZipFile = watching_zip
        try:
            translate.download("en-ar", self.target)
        finally:
            translate.zipfile.ZipFile = real_zip

        self.assertIn("Range", server.requests[0],
                      "the resume did not ask for a range in the first place")
        self.assertEqual(2, len(server.requests),
                         "the refused range was not followed by a clean restart")
        self.assertNotIn("Range", server.requests[1],
                         "the restart asked for a range again")
        self.assertEqual([self.payload], seen,
                         "the bytes on disk were not the package: the refused body "
                         "was appended to what was already there")

    def test_a_corrupt_marker_is_treated_as_absent(self):
        part = self.target + ".part"
        with open(part, "wb") as handle:
            handle.write(b"half")
        with open(part + ".json", "w", encoding="utf-8") as handle:
            handle.write("{not json")
        server = self.serve(FakeServer(self.payload))
        translate.download("en-ar", self.target)
        self.assertNotIn("Range", server.requests[0],
                         "a corrupt marker was trusted and a range was requested")
        self.assertTrue(os.path.isdir(os.path.join(self.target, "model")))

    def test_a_marker_for_another_url_is_not_resumed(self):
        part = self.target + ".part"
        with open(part, "wb") as handle:
            handle.write(b"bytes-from-another-file")
        with open(part + ".json", "w", encoding="utf-8") as handle:
            json.dump({"url": "https://example.test/v1/translate-en-ar-0.argosmodel",
                       "total": len(self.payload), "etag": '"zzz"'}, handle)
        server = self.serve(FakeServer(self.payload))
        translate.download("en-ar", self.target)
        self.assertNotIn("Range", server.requests[0],
                         "a marker written for another url was resumed into this one")

    def test_a_package_that_changed_at_the_same_url_is_not_spliced(self):
        """نفس العنوان، نسخة جديدة: البايتات القديمة ما تتلزقش في الجديدة.

        العلامة فيها etag النسخة اللي البايتات دي منها، والاستكمال بيبعته في
        If-Range. سيرفر النسخة القديمة بيرد 200 بالملف كله، والكود بيرجع من
        الأول بدل ما يكمّل على نص من نسخة تانية.
        """
        part = self.target + ".part"
        old = make_package()
        with open(part, "wb") as handle:
            handle.write(old[:5000])
        with open(part + ".json", "w", encoding="utf-8") as handle:
            json.dump({"url": translate.BASE_URL + "translate-en-ar-1.argosmodel",
                       "total": len(old), "etag": '"old"'}, handle)
        server = self.serve(FakeServer(self.payload, etag='"new"'))
        translate.download("en-ar", self.target)
        self.assertEqual('"old"', server.requests[0].get("If-range"),
                         "the resume did not say which version its bytes came from")
        with open(os.path.join(self.target, "model", "blob.bin"), "rb") as handle:
            landed = handle.read()
        self.assertEqual(blob_of(self.payload), landed,
                         "the file on disk is a mix of two package versions")

    def test_a_range_that_starts_somewhere_else_is_thrown_away(self):
        """206 من بايت غير اللي طلبناه مش استكمال: الجسم بيترمي ونبدأ من الأول."""
        part = self.target + ".part"
        with open(part, "wb") as handle:
            handle.write(b"x" * 1000)
        with open(part + ".json", "w", encoding="utf-8") as handle:
            json.dump({"url": translate.BASE_URL + "translate-en-ar-1.argosmodel",
                       "total": len(self.payload), "etag": '"abc"'}, handle)
        server = self.serve(FakeServer(self.payload, misaligned=True))
        translate.download("en-ar", self.target)
        self.assertEqual(2, len(server.requests),
                         "a range that starts at another offset was accepted")
        self.assertNotIn("Range", server.requests[1],
                         "the restart after a misaligned range still asked for a range")
        with open(os.path.join(self.target, "model", "blob.bin"), "rb") as handle:
            self.assertEqual(blob_of(self.payload), handle.read(),
                             "the bytes before the restart survived into the package")

    def test_a_marker_without_a_strong_validator_is_not_resumed(self):
        """من غير etag قوي مفيش حاجة تربط البايتات بالنسخة، فمفيش استكمال."""
        part = self.target + ".part"
        with open(part, "wb") as handle:
            handle.write(b"bytes-with-no-version")
        with open(part + ".json", "w", encoding="utf-8") as handle:
            json.dump({"url": translate.BASE_URL + "translate-en-ar-1.argosmodel",
                       "total": len(self.payload), "etag": 'W/"weak"'}, handle)
        self.assertFalse(translate.download_state("en-ar", self.target)["resumable"],
                         "a part file with only a weak validator was called resumable")
        server = self.serve(FakeServer(self.payload))
        translate.download("en-ar", self.target)
        self.assertNotIn("Range", server.requests[0],
                         "a marker with no strong validator was resumed")
        self.assertTrue(os.path.isdir(os.path.join(self.target, "model")))

    def test_a_short_body_is_an_error_not_a_quiet_partial(self):
        payload = self.payload
        server = self.serve(FakeServer(payload))
        real = server.__call__

        def truncated(request, timeout=None):
            response = real(request, timeout)
            response.payload = response.payload[: len(payload) // 2]
            return response

        translate.urllib.request.urlopen = truncated
        with self.assertRaises(RuntimeError):
            translate.download("en-ar", self.target)
        self.assertTrue(os.path.exists(self.target + ".part"),
                        "a truncated download should stay on disk to resume")


if __name__ == "__main__":
    unittest.main(verbosity=2)
