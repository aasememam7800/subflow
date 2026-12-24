# -*- coding: utf-8 -*-
"""التنزيل الحقيقي هو اللي بيحرّك نافذة التنزيل.

نافذة التنزيل متختبرة على قيم بيحطها التست، والتنزيل متختبر على سيرفر وهمي،
والوصل بينهم - إن اللي بينده `progress` هو التنزيل بنفسه، بالبايت اللي جه من
السلك - مكانش متأكد منه حد. نافذة مثالية ما بيغذّيهاش التنزيل الحقيقي حاجة
شكلها شغالة وهي مش شغالة.

التست هنا بيشغّل `translate.download` نفسه على سيرفر HTTP محلي على 127.0.0.1
(مش urlopen مستبدل)، وبيوصل النافذة كـprogress، وبيقرا اللي النافذة بتعرضه.
والوقفة بتتضغط من زرار النافذة، والتنزيل هو اللي لازم يقف.
"""
import hashlib
import http.server
import io
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import translate  # noqa: E402
from test_qt import HAVE_QT, WorkspaceFixture  # noqa: E402
from subflow_qt.download_window import format_bytes  # noqa: E402

PAIR = "en-ar"


def package_bytes(size=1500000):
    """زيب بحجم معروف: نفس شكل الحزمة الحقيقية من غير نت."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        archive.writestr("model/package.json", b'{"ok": true}')
        archive.writestr("model/blob.bin", os.urandom(size))
    return buffer.getvalue()


class _Handler(http.server.BaseHTTPRequestHandler):
    """سيرفر محلي بيفهم Range، زي أي سيرفر تنزيل حقيقي.

    قبل كده كان بيرد 200 بالجسم كله على أي طلب: الاستكمال كان بيتبعت، ويتجاهل،
    ويتنزّل من الأول، والاختبار كان بيوصل لملف كامل ويطلع أخضر. يعني الفحص
    كان بيقول إن حاجة اتحققت وهو ما شافش الطلب أصلًا.

    الطلب من غير Range بيمشي زي الأول بالظبط (200 والجسم كله)، فالاختبارات
    التلاتة اللي كانت هنا ما بتتغيّرش. الطلب اللي فيه Range من بايت غير الصفر
    بيرد 206 وContent-Range، وIf-Range بيترد عليه 200 لو الـetag اتغيّر.
    """

    payload = b""
    delay = 0.0
    requests = []
    ETAG = '"test-package"'

    def _range_start(self):
        """بايت البداية المطلوب، أو 0 لما الطلب مفيش فيه Range صالح."""
        header = self.headers.get("Range") or ""
        if not header.startswith("bytes="):
            return 0
        wanted = header[len("bytes="):].split(",")[0].strip()
        if not wanted.endswith("-"):
            return 0
        try:
            return int(wanted[:-1])
        except ValueError:
            return 0

    def do_GET(self):
        body = self.payload
        self.requests.append(self.headers.get("Range") or "")
        start = self._range_start()
        if start:
            if_range = self.headers.get("If-Range")
            if if_range and if_range != self.ETAG:
                start = 0
            elif start >= len(body):
                self.send_response(416)
                self.send_header("Content-Range", "bytes */%d" % len(body))
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
        if start:
            chunk = body[start:]
            self.send_response(206)
            self.send_header("Content-Range",
                             "bytes %d-%d/%d" % (start, len(body) - 1, len(body)))
        else:
            chunk = body
            self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Length", str(len(chunk)))
        self.send_header("ETag", self.ETAG)
        self.end_headers()
        try:
            for offset in range(0, len(chunk), 65536):
                self.wfile.write(chunk[offset:offset + 65536])
                self.wfile.flush()
                if self.delay:
                    time.sleep(self.delay)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # التنزيل اللي الاختبار بيقطعه عن قصد بيوصل هنا كإغلاق اتصال.
            # على ويندوز الشكل اللي بيطلع هو ConnectionAbortedError
            # (WinError 10053)؛ من غير ما يتمسك بيه بيهرب لـsocketserver،
            # اللي بيطبع traceback في اللوج والوظيفة نفسها بتفضل OK.
            # ده ضجيج في لوج أخضر، مش نجاح كاذب: نتيجة الاختبار ما بتتأثرش.
            pass
        except OSError as error:
            # أي OSError تاني مش إغلاق اتصال بيتقال، مش بيتخفي.
            if not isinstance(error, (BrokenPipeError, ConnectionResetError,
                                      ConnectionAbortedError)):
                raise

    def log_message(self, *args):
        pass


class _Server(object):
    def __init__(self, payload, delay=0.0):
        handler = type("_Bound", (_Handler,),
                       {"payload": payload, "delay": delay, "requests": []})
        self.requests = handler.requests
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self._stopped = False

    def quiet(self):
        """بلا تأخير وبسجل طلبات نضيف: الساق التانية تتحسب لوحدها.

        السيرفر نفسه، مش سيرفر جديد: البورت بيدخل في الـURL، والـURL بيدخل في
        شرط الاستكمال، فسيرفر على بورت تاني معناه تنزيل من الأول - والاختبار
        كان هيعدّي على استكمال مش حاصل.
        """
        self.httpd.RequestHandlerClass.delay = 0.0
        self.requests.clear()

    @property
    def base(self):
        return "http://127.0.0.1:%d/" % self.httpd.server_address[1]

    def stop(self):
        """مرة واحدة بس: التنظيف بينده بعد ما الاختبار بينده، والنداء التاني مابيضرش."""
        if self._stopped:
            return
        self._stopped = True
        self.httpd.shutdown()
        self.httpd.server_close()


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class DownloadFeedsTheWindowTest(unittest.TestCase):
    def setUp(self):
        from test_qt import QtWidgets
        import i18n
        i18n.load()
        i18n.set_language("en")
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        from subflow_qt.download_window import DownloadWindow
        self.window = DownloadWindow()
        self.addCleanup(self.window.deleteLater)
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.payload = package_bytes()
        self._base_url = translate.BASE_URL
        self._packages = dict(translate.PACKAGES)
        self._pins = dict(translate.ARGOS_PINS)
        self._start_server()
        translate.PACKAGES[PAIR] = "test"
        # الحزمة هنا مصنوعة في الاختبار، فبصمتها هي بصمة البايتات دي نفسها:
        # التنزيل بقى بيتحقق من الحجم والبصمة قبل الفك.
        translate.ARGOS_PINS[PAIR] = {
            "bytes": len(self.payload),
            "sha256": hashlib.sha256(self.payload).hexdigest(),
        }
        self.addCleanup(self._restore)

    def _start_server(self, delay=0.0):
        """سيرفر جديد، ومسجّل للتنظيف في اللحظة اللي بيتعمل فيها.

        التسجيل في `setUp` بيخص أول سيرفر بس؛ اختبار الوقفة بيستبدله،
        والسيرفر التاني كان بيفضل شغّال بسوكيت مفتوح.
        """
        self.server = _Server(self.payload, delay=delay)
        self.addCleanup(self.server.stop)
        translate.BASE_URL = self.server.base
        return self.server

    def _restore(self):
        translate.BASE_URL = self._base_url
        translate.PACKAGES.clear()
        translate.PACKAGES.update(self._packages)
        translate.ARGOS_PINS.clear()
        translate.ARGOS_PINS.update(self._pins)

    @staticmethod
    def _percent_in(label):
        """الرقم اللي قبل % في السطر، بعد ما نشيل علامات العزل بتاعة الاتجاه."""
        plain = label.replace("\u2066", "").replace("\u2069", "")
        found = re.findall(r"(\d+)%", plain)
        return int(found[-1]) if found else None

    def _target(self):
        return os.path.join(self.folder, "en-ar")

    def test_the_bytes_line_and_the_bar_move_because_the_download_moved_them(self):
        """حالتين متوسطتين مختلفتين على الأقل، من بايت جه من السلك."""
        states = []

        def watched(read, total):
            self.window.progress(read, total)
            states.append((self.window.bytes_line.text(), self.window.bar.value()))

        self.window.begin(self._target(), total=0, package="translate-en-ar-test.argosmodel")
        translate.download(PAIR, self._target(), progress=watched)

        self.assertGreaterEqual(len(states), 2,
                                "the downloader called progress %d time(s), so one "
                                "intermediate state is all there is: %r" % (len(states), states))
        distinct = {state for state in states}
        self.assertGreaterEqual(len(distinct), 2,
                                "every intermediate state looked the same: %r" % (states,))
        middle = [state for state in states if 0 < state[1] < 100]
        self.assertTrue(middle, "no intermediate percentage was ever shown: %r" % (states,))
        self.assertEqual(100, self.window.bar.value(),
                         "the bar did not reach 100 when the download finished")
        # والشريط لوحده ما بيثبتش إن العدّاد بيتحرك: الشريط بيتحرك لوحده،
        # فاختبار كان بيعدّي والنص فاضي. الأربعة دول بيمسكوا النص نفسه.
        labels = [label for label, _value in states]
        self.assertTrue(all(labels), "the bytes line stayed blank: %r" % (states,))
        self.assertGreaterEqual(len(set(labels)), 2,
                                "the bytes line never changed: %r" % (labels,))
        for label, value in states:
            self.assertEqual(value, self._percent_in(label),
                             "the line and the bar disagree: %r" % ((label, value),))
        # والحجم الكلي لازم يتقال في نص الطريق كمان، مش بس في الآخر: آخر
        # قراية بتساوي الحجم الكلي، فـ«1.4 MB» في آخر سطر بتطلع صح حتى لو
        # السطر مابقاش بيقول الحجم الكلي خالص.
        middle_labels = [label for label, value in states if 0 < value < 100]
        self.assertTrue(middle_labels, "no intermediate state to read the total from")
        for label in middle_labels:
            self.assertIn(format_bytes(len(self.payload)), label,
                          "the line does not name the total size: %r" % (label,))

    def test_stopping_from_the_window_stops_the_download_itself(self):
        """الوقفة من الزرار بتوصل للتنزيل، والتنزيل بيسيب اللي نزل."""
        cancel = threading.Event()
        self.window.stopRequested.connect(lambda: (cancel.set(), self.window.stopped()))
        seen = []

        def watched(read, total):
            self.window.progress(read, total)
            seen.append(read)

        self.window.begin(self._target(), total=0, package="translate-en-ar-test.argosmodel")
        errors = []

        def run():
            try:
                translate.download(PAIR, self._target(), progress=watched, cancel=cancel)
            except Exception as error:      # noqa: BLE001 - the test asserts on it
                errors.append(error)

        self.server.stop()
        self._start_server(delay=0.02)
        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        deadline = time.time() + 20
        while not seen and time.time() < deadline:
            time.sleep(0.01)
        self.assertTrue(seen, "the download never reported a byte, so nothing could be stopped")
        self.window.stop_btn.click()
        worker.join(20)
        self.assertFalse(worker.is_alive(), "the download kept running after Stop")
        self.assertTrue(errors, "the download finished instead of stopping")
        self.assertIn("cancel", str(errors[0]).lower(), str(errors[0]))
        part = self._target() + ".part"
        self.assertTrue(os.path.exists(part), "the partial file was thrown away instead of kept")
        self.assertLess(os.path.getsize(part), len(self.payload),
                        "the download had finished before the stop landed")


    def test_a_stopped_download_resumes_from_the_byte_it_kept(self):
        """الوقفة بتسيب بايت، والاستكمال بيطلب من نفس البايت بـRange، مرة واحدة.

        الاختبار ده كان مستحيل يعدّي قبل ما السيرفر يفهم Range: كان بيرد 200
        بالجسم كله على كل طلب، فالتنزيل كان بيتبعت له bytes=N-، يتجاهله،
        ويبدأ من الأول، والاختبار يوصل لملف كامل ويطلع أخضر - الفحص كان بيثبت
        إن الملف اكتمل، مش إن الاستكمال اشتغل.
        """
        cancel = threading.Event()
        self.window.stopRequested.connect(lambda: (cancel.set(), self.window.stopped()))
        seen = []
        target = self._target()

        def watched(read, total):
            self.window.progress(read, total)
            seen.append(read)

        errors = []

        def first_leg():
            try:
                translate.download(PAIR, target, progress=watched, cancel=cancel)
            except Exception as error:      # noqa: BLE001 - the test asserts on it
                errors.append(error)

        self.server.stop()
        self._start_server(delay=0.02)
        worker = threading.Thread(target=first_leg, daemon=True)
        worker.start()
        deadline = time.time() + 20
        while not seen and time.time() < deadline:
            time.sleep(0.01)
        self.assertTrue(seen, "the first leg never reported a byte")
        self.window.stop_btn.click()
        worker.join(20)
        self.assertFalse(worker.is_alive(), "the first leg kept running after Stop")
        self.assertTrue(errors, "the first leg finished instead of stopping")

        part = target + ".part"
        self.assertTrue(os.path.exists(part), "the partial file was thrown away")
        kept = os.path.getsize(part)
        self.assertGreater(kept, 0, "the first leg kept no byte at all")
        self.assertLess(kept, len(self.payload), "the first leg had finished before Stop")

        self.server.quiet()
        self.window.begin(target, total=0, package="translate-en-ar-test.argosmodel")
        translate.download(PAIR, target, progress=watched)

        self.assertEqual(["bytes=%d-" % kept], self.server.requests,
                         "the resume did not ask from the byte it kept, or asked more "
                         "than once: %r (kept %d of %d)"
                         % (self.server.requests, kept, len(self.payload)))
        self.assertFalse(os.path.exists(part), "the .part was left behind after the resume")
        self.assertEqual(100, self.window.bar.value(),
                         "the window did not reach 100 after the resumed download")
        with zipfile.ZipFile(io.BytesIO(self.payload)) as archive:
            expected = archive.read("model/blob.bin")
        with open(os.path.join(target, "model", "blob.bin"), "rb") as handle:
            self.assertEqual(expected, handle.read(),
                             "the resumed download did not produce the package's bytes")


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class DownloadBridgeTest(WorkspaceFixture, unittest.TestCase):
    """المسار اللي التطبيق بيمشي فيه: التنزيل -> الإشارة -> النافذة.

    الاختبار اللي فوق بينادي `window.progress` على طول، فالإشارة ووصلها -
    و`_DownloadBytes` اللي بينقل البايتات من خيط التنزيل لخيط الواجهة -
    كانوا بره أي اختبار. الاختبار ده بيدخل من نفس الباب.
    """

    def test_the_bytes_reach_the_window_through_the_signal_and_a_new_package_resets_it(self):
        engine, window = self.make()
        download = window._download_window_or_make()
        download.begin("/tmp/en-ar", total=0, package="translate-en-ar-test.argosmodel")
        signals = window._download_bytes_signals()

        signals.read.emit("en-ar", 300000, 1500000)
        first = download.bytes_line.text()
        self.assertTrue(first, "the signal reached nothing: the line is blank")
        self.assertEqual(20, download.bar.value(), "the bar did not follow the signal")

        signals.read.emit("en-ar", 900000, 1500000)
        self.assertNotEqual(first, download.bytes_line.text(),
                            "the line did not move on the second signal")
        self.assertEqual(60, download.bar.value())

        # حزمة تانية: العدّاد والشريط بيرجعوا من صفر، والحجم بيتغير
        signals.read.emit("ar-en", 100000, 900000)
        self.assertEqual(11, download.bar.value(),
                         "the bar did not restart for the new package")
        self.assertIn(format_bytes(900000), download.bytes_line.text(),
                      "the line still names the old package's size: %r"
                      % (download.bytes_line.text(),))
