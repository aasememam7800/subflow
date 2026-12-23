# -*- coding: utf-8 -*-
"""القفل اللي بيستنى الشغل من غير ما يجمّد خيط الواجهة.

القفل كان بيستنى ٨ ثواني على خيط الواجهة، فالنافذة بتتجمد قبل ما السؤال يظهر
أصلاً، و`processEvents` جوه الانتظار بيسيب طلب قفل تاني يدخل في نصه. الحاجة
اللي محتاجينها هي نفسها في النافذة الرئيسية والنافذة اللي بتحضن صفحة: اسأل
الشغل يقف، وخلّي مؤقت هو اللي يقرر، وخيط الواجهة ما يستناش.

المكان الواحد للقاعدة دي: `ClosingWait`. اللي بيستخدمه بيقول إيه معنى
انتهاء المهلة - سؤال، أو رفض، أو قفل غصب.
"""
from PySide6 import QtCore


class ClosingWait(QtCore.QObject):
    """Waits for work to stop without blocking the UI thread.

    `start()` asks the work to stop and starts the grace timer. `finished`
    fires when the work has stopped inside the grace; `expired` fires when the
    grace ran out with the work still going. The window decides what expiry
    means - a question, a refusal, or a force close - so the waiting itself is
    written once.
    """

    finished = QtCore.Signal()
    expired = QtCore.Signal()

    # الفحص بيتكرر كل كده: الشغل اللي بيقف بسرعة بيتقال على طول بدل ما نستنى
    # المهلة كلها، وخيط الواجهة ما بيستناش ولا مرة.
    POLL_MS = 100

    def __init__(self, still_running, grace_ms, parent=None):
        super(ClosingWait, self).__init__(parent)
        self._still_running = still_running
        self._grace_ms = int(grace_ms)
        self._waiting = False
        self._poll = QtCore.QTimer(self)
        self._poll.setInterval(self.POLL_MS)
        self._poll.timeout.connect(self._check)
        self._grace = QtCore.QTimer(self)
        self._grace.setSingleShot(True)
        self._grace.timeout.connect(self._on_expired)

    def is_waiting(self):
        return self._waiting

    def start(self, cancel=None):
        """Ask the work to stop, then let a timer watch it. Never blocks."""
        self._waiting = True
        if cancel is not None:
            try:
                cancel()
            except Exception:
                pass
        self._poll.start()
        self._grace.start(self._grace_ms)
        self._check()

    def stop(self):
        self._waiting = False
        self._poll.stop()
        self._grace.stop()

    def _check(self):
        if not self._waiting:
            return
        if not self._still_running():
            self.stop()
            self.finished.emit()

    def _on_expired(self):
        if not self._waiting:
            return
        if not self._still_running():
            self.stop()
            self.finished.emit()
            return
        self.stop()
        self.expired.emit()
