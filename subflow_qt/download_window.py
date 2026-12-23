# -*- coding: utf-8 -*-
"""نافذة تنزيل حزمة الترجمة: مسار، ونسبة بالبايت، ووقف/إكمال/تغيير.

قبل كده التنزيل كان بيمشي في الخلفية وسطر الحالة بيقول «بيتنزّل ٤٢٪»، من
غير مسار ولا عدد بايت، ومفيش زرار وقف يخص التنزيل نفسه. اللي بيقفل الشاشة
أو يفتكر إن التنزيل اتلغى كان بيلاقي نفسه بيبدأ من الأول.

النافذة دي modeless: الشغل بيفضل ماشي وهي مفتوحة أو مقفولة. قفلها بيسيب
التنزيل شغال، والزرار اللي بيوقف هو «وقف» وخلاص - عشان «قفلت النافذة» و«وقفت
التنزيل» ما يبقوش نفس الحاجة من غير ما حد يقول.
"""
from PySide6 import QtCore, QtWidgets

from . import bidi
from .strings import tr
from .widgets import button, label


def format_bytes(count):
    """حجم مقروء: بايت، كيلو، ميجا. بالعربي بيتشكّل بالـbidi في الواجهة."""
    try:
        count = float(count or 0)
    except (TypeError, ValueError):
        count = 0.0
    for unit, size in (("GB", 1024.0 ** 3), ("MB", 1024.0 ** 2), ("KB", 1024.0)):
        if count >= size:
            return "%.1f %s" % (count / size, unit)
    return "%d B" % int(count)


class DownloadWindow(QtWidgets.QWidget):
    """نافذة التنزيل. الإشارات بس: هي ما بتعرفش المحرك ولا الخيط."""

    stopRequested = QtCore.Signal()
    changeRequested = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent, QtCore.Qt.Window)
        self.setObjectName("DownloadWindow")
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose, False)
        self.setWindowModality(QtCore.Qt.NonModal)
        self.setMinimumWidth(420)
        self._total = 0
        self._read = 0
        self._stopping = False
        self._finished = False
        # حالة نهائية: خلص، وقف، أو فشل. بعدها ما ينفعش حد يكتب فوق النص
        self._terminal = False

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(8)

        self.title = label("", "PanelTitle")
        self.path_caption = label("", "Muted")
        self.path = label("", "Muted")
        self.path.setWordWrap(True)
        # اسم الحزمة سطر لوحده: العنوان فوق بيوعد بمسار، والاسم مش مسار.
        self.package = label("", "Muted")
        self.package.setWordWrap(True)
        self.bar = QtWidgets.QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bytes_line = label("", "Muted")
        self.state = label("", "Hint")
        self.state.setWordWrap(True)

        row = QtWidgets.QHBoxLayout()
        row.setSpacing(6)
        self.stop_btn = button("", "Danger")
        self.change_btn = button("", "Mini")
        self.stop_btn.clicked.connect(self._on_stop)
        self.change_btn.clicked.connect(self.changeRequested.emit)
        row.addWidget(self.stop_btn)
        row.addWidget(self.change_btn)
        row.addStretch(1)

        root.addWidget(self.title)
        root.addWidget(self.path_caption)
        root.addWidget(self.path)
        root.addWidget(self.package)
        root.addWidget(self.bar)
        root.addWidget(self.bytes_line)
        root.addWidget(self.state)
        root.addLayout(row)
        self.retranslate()

    # ---------- نصوص ----------
    def retranslate(self):
        self.setWindowTitle(tr("download_window_title"))
        self.title.setText(tr("download_window_title"))
        self.path_caption.setText(tr("download_path_caption"))
        self.stop_btn.setText(tr("download_stop"))
        self.change_btn.setText(tr("download_change"))
        self._say_bytes()

    def _say_bytes(self):
        if not self._total and not self._read:
            self.bytes_line.setText("")
            return
        if not self._total:
            # قبل ما التنزيل يقول حجمه الحقيقي مفيش نسبة: الحجم اللي جاي من
            # المحرك تقدير بالميجا، والنسبة عليه بتطلع غلط (وأحيانًا فوق ١٠٠٪).
            self.bytes_line.setText(bidi.isolate(format_bytes(self._read)))
            return
        # كل رقم بيعزل لوحده، والكلمة اللي بينهم (من) بتفضل بره العزل:
        # عزل السطر كله كان بيقلب ترتيب «من» في العربي.
        said = tr("download_bytes") % (bidi.isolate(format_bytes(self._read)),
                                       bidi.isolate(format_bytes(self._total)))
        percent = min(100, int(self._read * 100 / self._total))
        said += "  " + bidi.isolate(tr("download_percent") % percent)
        self.bytes_line.setText(said)

    # ---------- الحالة ----------
    def begin(self, path, total=0, already=0, package=""):
        """بداية تنزيل: المسار اللي بيتكتب فيه، والحجم الكلي، واللي نزل قبل كده.

        الحجم اللي بييجي هنا تقدير من ميجات الموديل، مش مجموع بايتات التنزيل،
        فمش بتتحسب عليه نسبة ولا موضع للشريط: الاتنين بيبدأوا من أول ما التنزيل
        يقول حجمه الحقيقي. عشان كده الوسيط `total` بيتقري وما بيتخزنش.
        """
        self._finished = False
        self._stopping = False
        self._terminal = False
        self._total = 0
        self._read = int(already or 0)
        self.path.setText(str(path or ""))
        self.package.setText(str(package or ""))
        self.bar.setValue(0)
        self.state.setText(tr("download_resuming") % format_bytes(self._read) if self._read else "")
        self.stop_btn.setEnabled(True)
        self.change_btn.setEnabled(False)
        self._say_bytes()
        # من غير activateWindow: النافذة بتظهر وتطلع فوق البرنامج، بس مش
        # بتسحب التركيز من اللي بيكتب في برنامج تاني عشان تنزيل بدأ.
        self.show()
        self.raise_()

    def begin_package(self, package, total=0):
        """حزمة جديدة في نفس الجلسة: العدّاد والشريط بيرجعوا من صفر معاها.

        العدّاد بيتقاس لكل حزمة، مش مجموع، لأن المحرك بيبعت تقدّم كل حزمة
        لوحدها. لو الشريط فضل مجمّع والعدّاد بيرجع من صفر، الاتنين بيقولوا
        حاجتين مختلفين عن نفس التنزيل.
        """
        self._read = 0
        self._total = int(total or 0)
        self.bar.setValue(0)
        self.package.setText(str(package or ""))
        self.state.setText("")
        self._say_bytes()

    def progress(self, read, total=0):
        self._read = int(read or 0)
        if total:
            self._total = int(total)
        self.bar.setValue(int(self._read * 100 / self._total) if self._total else 0)
        self._say_bytes()

    def is_terminal(self):
        """خلص/وقف/فشل: النص اللي على الشاشة نهائي، مفيش حد يكتب فوقه."""
        return self._terminal

    def finish(self, message=""):
        self._finished = True
        self._terminal = True
        self.bar.setValue(100 if self._total and self._read >= self._total else self.bar.value())
        self.stop_btn.setEnabled(False)
        self.change_btn.setEnabled(True)
        self.state.setText(message or tr("download_window_done"))

    def stopped(self):
        """الوقفة مش فشل: اللي نزل بيفضل، والزرار بيرجع يتاح.

        النص هنا نهائي: «بنوقف...» بتاعة اللحظة اللي بين الضغط والوقفة الفعلية،
        ولو فضلت على الشاشة بعد ما التنزيل وقف تبقى الواجهة بتقول إن فيه حاجة
        لسه بتحصل وهي خلصت. اللي بيتقال بدالها: التنزيل وقف، واللي نزل في
        مكانه، والمرة الجاية بتكمّل منه.
        """
        self._stopping = False
        self._terminal = True
        self.stop_btn.setEnabled(False)
        self.change_btn.setEnabled(True)
        # شريط على ١٠٠٪ معناه «خلص». الوقفة مش خلص، حتى لو آخر بايت وصل قبل
        # ما الوقفة تلحق، فالشريط بيتقفل على ٩٩ والنص هو اللي بيقول الحقيقة.
        if self.bar.value() >= 100:
            self.bar.setValue(99)
        self.state.setText(tr("download_stopped"))

    def _on_stop(self):
        if self._finished or self._stopping:
            return
        self._stopping = True
        self.stop_btn.setEnabled(False)
        self.state.setText(tr("download_stopping"))
        self.stopRequested.emit()

    # ---------- الإقفال ----------
    def closeEvent(self, event):
        """قفل النافذة ما بيلغيش التنزيل: بيتخبى، والشغل بيكمل."""
        event.ignore()
        self.hide()
        self.state.setText(tr("download_keeps_running"))
