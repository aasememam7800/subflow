# -*- coding: utf-8 -*-
"""النافذة: بتحضن الشاشة الواحدة وبتوصلها بالمحرك.

الشاشة نفسها في workspace.py. هنا بس: تشغيل الدفعة، التصدير، النوافذ المساعدة
(الإعدادات، السجل، الموسيقى)، وقفل الجلسة — يعني كل حاجة بتلمس المحرك.
"""
import brand
import os
import sys
import time

from PySide6 import QtCore, QtGui, QtWidgets

import export_destination
import i18n
import filestate
from . import UI_NAME, UI_VERSION, closelog, routing, theme, widgets, worker
from . import queue as queue_module
from .lines import LinesPanel
from .logview import LogDialog
from .preflight import PreflightDialog
from . import stages as stage_defs
from .state import (Batch, DONE, FAILED, REVIEW, RUNNING, WAITING, MIXED_SOURCE, LineSet,
                   MODE_TRANSCRIBE_TRANSLATE_BURN,
                    MODE_TRANSCRIBE, MODE_TRANSCRIBE_TRANSLATE, MODE_TRANSLATE, load_lines)
from .strings import tr, language_name
from .workspace import Workspace
from .download_window import DownloadWindow
from .watch_panel import WatchPanel
from . import frozen

# الملف اللي خلص خلاص — بيتمنع إنه يتعمل تاني، وبيفضل في القايمة معلّم بحالته.
_FINISHED_STATES = tuple(state for state in filestate.ALL
                         if state != filestate.FAILED)

# الرسم أثناء التشغيل: مرة كل كده على الأكثر، مهما وصل من تقدّم.
PROGRESS_EMIT_MS = 100
from . import closing as _closing
from .worker import TaskRunner, TranscribeWorker, release_thread, track_thread

# الخروج: قد إيه بنستنى الشغل يقف، وقد إيه بنستنى بعد ما نقطع الأمر الجاري.
# الرقم الأول هو نفس المدة اللي القفل كان بيستناها قبل كده؛ التاني قصير لأن
# قطع العملية بيسيب الإلغاء يتشاف على طول.
# الحفظ التلقائي للجلسة بعد آخر تغيير. قصير عشان ما يضيعش شغل، وطويل
# عشان سحب عشرين ملف ما يكتبش عشرين مرة.
SESSION_SAVE_DELAY_MS = 1500
CLOSE_GRACE_MS = 8000
CLOSE_FORCE_MS = 2000


class _BusyPageDialog(QtWidgets.QDialog):
    """نافذة بتحضن صفحة ليها شغل في خيط: القفل ما بيقفلش على الخيط.

    السؤال بييجي الأول، وبعد كده القرار: «استنى» معناها إن الشغل بيكمّل زي ما
    هو - مفيش إلغاء قبل ما الشخص يختار «اقفل غصب». ولو اختار يقفل، الشغل
    بيتلغي والقفل بيكمّل.
    """

    def __init__(self, page, parent=None):
        super(_BusyPageDialog, self).__init__(parent)
        self.page = page
        self._force_closing = False
        self._programmatic_close = False

    def _work_running(self):
        try:
            return bool(self.page.is_busy())
        except Exception:
            return False

    def close_programmatically(self):
        """قفل من الكود - اختبار، استعادة جلسة، خروج آلي - مش من بني آدم.

        ما بيسألش حد، وبيرفض لو فيه شغل: سؤال مالوش حد يجاوبه بيتحوّل لتعليق.
        """
        self._programmatic_close = True
        try:
            return self.close()
        finally:
            self._programmatic_close = False

    def closeEvent(self, event):
        if self._force_closing or not self._work_running():
            super(_BusyPageDialog, self).closeEvent(event)
            return
        # بنرفض القفل على طول، ومفيش استناه هنا: خيط الواجهة ما بيستناش شغل.
        event.ignore()
        if self._programmatic_close or not self.isVisible():
            self._say_still_running()
            return
        self._person_asked_to_close()

    def reject(self):
        """Escape أو «إلغاء»: طلب من بني آدم، فبيسأل بدل ما يقفل على الشغل."""
        if self._work_running() and not self._force_closing:
            self._person_asked_to_close()
            return
        super(_BusyPageDialog, self).reject()

    def _person_asked_to_close(self):
        if not self.ask_wait_or_force():
            # «استنى»: الشغل ما اتلغاش، وبيكمّل لحد ما يخلص.
            self._say_still_running()
            return
        # «اقفل غصب»: دلوقتي بس بنطلب من الشغل يقف، والقفل بيكمّل. القفل
        # بيتأجّل لفة واحدة: نداء close() من جوه closeEvent بيترفض
        self._ask_the_work_to_stop()
        self._force_closing = True
        QtCore.QTimer.singleShot(0, self.close)

    def _ask_the_work_to_stop(self):
        try:
            self.page.cancel()
        except Exception:
            pass

    def _page_has_cancel_control(self):
        """على الشاشة دلوقتي فيه زرار بيوقف الشغل ده؟

        النص اللي بيتكتب بعد «استنى» بيوعد بطريق للخروج، فما ينفعش يوعد بواحد
        مش موجود. صفحة الإعدادات بتستورد الذاكرة في معاملة واحدة، ما بتتوقفش في
        النص، فمفيش زرار هناك والنص بيقول كده.
        """
        check = getattr(self.page, "has_cancel_control", None)
        if not callable(check):
            return False
        try:
            return bool(check())
        except Exception:
            return False

    def _say_still_running(self):
        status = getattr(self.page, "status", None)
        if status is not None:
            try:
                key = ("close_page_still_running_short" if self._page_has_cancel_control()
                       else "close_page_still_running_no_cancel")
                status.setText(tr(key))
            except Exception:
                pass

    def _build_the_question(self):
        """السؤال نفسه، من غير ما يتنفّذ: الاختبار بيقرا منه الزراير والنصوص."""
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Warning)
        box.setWindowTitle(UI_NAME)
        # الزرار بيقول اللي هيحصل: صفحة ما ينفعش تتلغى، الشغل فيها بيكمّل،
        # والسؤال ما ينفعش يوعد بإلغاء مش موجود
        stoppable = self._page_has_cancel_control()
        box.setText(tr("close_page_still_running" if stoppable
                       else "close_page_still_running_uncancellable"))
        wait = box.addButton(tr("close_page_wait"), QtWidgets.QMessageBox.AcceptRole)
        force = box.addButton(tr("close_page_close_anyway" if stoppable
                                 else "close_page_close_anyway_keeps_running"),
                              QtWidgets.QMessageBox.DestructiveRole)
        box.setDefaultButton(wait)
        box.setEscapeButton(wait)
        return box, wait, force

    def ask_wait_or_force(self):
        """يستنى ولا يقفل غصب؟ الزرار الافتراضي «استنى»، وEscape بيختارها."""
        box, _wait, force = self._build_the_question()
        box.exec()
        return box.clickedButton() is force


class SettingsDialog(_BusyPageDialog):
    """نافذة الإعدادات: نفس القفل، والاسم لسه بيفرق عند اللي بيقرا الكود."""


def _delivery_ready(report):
    """فحص التسليم: True عدّى، False فشل، None ما قدرناش نفحص.

    (نفس delivery_qa.ready، من غير استيراد على مستوى الملف.)
    الـNone مش «عدّى»: الاستيراد بيفشل، والفحص بيرمي، ومفيش تقرير أصلًا -
    كلها حالات ما نعرفش فيها. حارس بيفتح على «تم» لما الفحص نفسه يتعطّل
    بيسيب ملف ما اتفحصش في إيد المستخدم على إنه اتفحص.
    """
    if report is None:
        return None
    try:
        import delivery_qa
    except Exception:
        return None
    try:
        return bool(delivery_qa.ready(report))
    except Exception:
        return None


class _WatchHost(QtWidgets.QWidget):
    """اللي بانل المتابعة بيطلبه من «الصفحة» اللي اتكتب عليها.

    البانل اتعمل لصفحة التفريغ القديمة؛ في الشاشة الواحدة نفس الأربع حاجات
    موجودة في النافذة والدفعة، فالوصلة هنا بدل ما البانل يتغيّر.
    """

    watchedOutcome = QtCore.Signal(str, str, str, str, str)
    watchedDeferred = QtCore.Signal(str, str)

    def __init__(self, window):
        # بانل المتابعة بياخد الأب كـQWidget، فالوصلة نفسها widget مخفي
        super(_WatchHost, self).__init__(window)
        self.hide()
        self.window = window
        self.engine = window.engine
        self.settings = window.settings
        self.locked = False

    def _collect(self):
        return dict(self.settings)

    def is_busy(self):
        return self.window.is_busy()

    def _watch_hours(self, path):
        """ساعات الملف اللي جاي من المتابعة، من الطابور مش من ffprobe.

        الطابور بيعرف الملف ده قبل البدء، فمدة معروفة بتتحسب، ومدة 0.0 معناها
        «مش معروفة» - نفس الشكل الأمين اللي السؤال بيستخدمه، بدل ما نجيب ffprobe
        على خيط الواجهة في اللحظة اللي المفروض الملف يبدأ فيها.
        """
        for entry in self.window.batch.files:
            if getattr(entry, "path", "") == path:
                seconds = float(getattr(entry, "duration", 0.0) or 0.0)
                return seconds / 3600.0, seconds <= 0
        return 0.0, True

    def start_watched(self, path, signature):
        if self.window.is_busy():
            raise RuntimeError("The conversion engine is busy")
        # المتابعة مش بتفتح سؤال: مفيش حد قاعد قدامها. مساحة مش كفاية =
        # نتيجة مسجلة في السجل، مش نافذة مستنية.
        hours, estimated = self._watch_hours(path)
        try:
            space = self.engine.preflight([path], dict(self.settings),
                                          hours=hours, estimated=estimated)
        except Exception:
            self.engine.log_exception("watch preflight failed")
            # مساحة مش معروفة = مش معروفة، مش كفاية. المتابعة بتسجّل نتيجة
            # في السجل بدل ما تفتح نافذة، فبتسجّل اللي حصل.
            self.watchedOutcome.emit(path, "failed", "watch_space_unknown",
                                     tr("watch_space_unknown"), "")
            return False
        if not space.get("enough", True):
            self.watchedOutcome.emit(path, "failed", "watch_low_space",
                                     tr("watch_low_space") % (space.get("needed_gb", 0),
                                                              space.get("free_gb", 0)),
                                     "")
            return False
        if not self.window.add_paths([path]):
            return False
        index = len(self.window.batch.files) - 1
        started = self.window.start_batch(only=[index], watch_signature=signature)
        if started:
            # الملف ده جاي من المتابعة: نتيجته لازم ترجع للسجل، مش تفضل «شغال»
            self.window._watched_path = path
        return started


def _run_language(preset):
    """لغة التشغيل من القالب: و«مختلف» معناها «كل ملف بلغته»، مش نص بيشبه لغة."""
    if preset.src == MIXED_SOURCE:
        return "auto"
    return str(preset.src or "")


class _DownloadBytes(QtCore.QObject):
    """عداد البايتات بيرجع للواجهة كإشارة، زي أي تحديث تاني في الملف ده.

    دالة العمل بتشتغل في خيط (`worker._TaskObject.run`)، والنافذة QWidget
    عايشة في خيط الواجهة. النداء المباشر عليها من خيط التنزيل كان بيحدّث
    واجهة من خيط تاني.
    """

    read = QtCore.Signal(str, int, int)


class MainWindow(QtWidgets.QMainWindow):
    languageChanged = QtCore.Signal(str)
    folderDropped = QtCore.Signal(str)

    """الشاشة الواحدة. مفيش ويزارد ومفيش تاب لكل خطوة."""

    def __init__(self, engine, settings):
        super().__init__()
        self.engine = engine
        self.settings = settings
        render = getattr(engine, "render", None)
        if callable(render):
            worker.set_renderer(render)
        self.setObjectName("Root")
        self.ask_quit = self._ask_quit
        self.batch = Batch(engine, settings)
        self.lineset = LineSet(engine)
        self.workspace = Workspace(engine, settings, self.batch, self.lineset)
        self._rate_index = 0
        self._back_index = 0
        # وقت بداية الملف اللي بيتشغل دلوقتي، للمعدل المقاس. None يعني مفيش
        # ملف بيتشغل، فمفيش قياس.
        self._file_started_at = None
        self._bind_player_keys()
        # الشاشة ممكن تبقى أصغر من اللي التخطيط بيطلبه: الحارس بيتحدد
        # بالشاشة، والمحتوى بيسكرول جوه النافذة بدل ما النافذة تطلب مقاس
        # الشاشة ما تقدرش تديه. الـWorkspace هو نفسه اللي بيتغلف.
        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setObjectName("WorkspaceScroll")
        self.scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        self.scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        self.scroll.setWidget(self.workspace)
        # شريط التصدير بره المنطقة اللي بتسكرول: هو جزء ثابت من النافذة،
        # والمحتوى هو اللي بيسكرول تحته. قبل كده كان آخر عنصر في تخطيط
        # المساحة، فلما المساحة تبقى أطول من النافذة الشريط بيتحرّك مع
        # السكرول ويطلع برّه القاع - الأزرار كانت بتترسم مقصوصة على حرف
        # النافذة عند ١٣٦٦×٧٠٠.
        central = QtWidgets.QWidget()
        central.setObjectName("Root")
        column = QtWidgets.QVBoxLayout(central)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self.scroll, 1)
        bar = getattr(self.workspace, "export_bar", None)
        if bar is not None:
            bar.setParent(central)
            column.addWidget(bar, 0)
        self.setCentralWidget(central)
        # المتابعة: بانل تحت الطابور، لأن ناتجه ملف بيدخل الطابور.
        # مقفولة لحد قرار الفتح: البانل نفسه مش بيتبني، فمفيش مدخل يوصله
        # المستخدم - لا بالماوس ولا بالكيبورد ولا بتخطيط محفوظ.
        # الحالة اللي الـslots بتقراها لازم تكون موجودة قبل بناء أي بانل: scan
        # بيوصل من الـevent loop، والبانل بيتبني قبل ما النافذة تخلص، فقراية
        # سمة لسه ما اتعملتش بترمي AttributeError من جوّه الـslot. Qt بيطبعها
        # ويكمّل، والـscan بيتشال بصمت - وملف المستخدم ممكن ما يتلقّطش خالص.
        self.thread = None
        self.worker = None
        self.busy = False
        # كل خيوط المهام بتتحفظ هنا: مرجع محلي بيتلم من الذاكرة وQThread بيتدمر
        # وهو شغال (Qt بيعمل abort). بنشيله بس لما finished توصل.
        self._runners = []
        self._burn_runner = None
        self._syncing = False
        self._paused_at = None
        # التقدّم بيوصل سطر ورا سطر من المحرك، وكل واحد كان بيرسم الصف من
        # الأول. المؤقّت بيلمّهم: الحالة بتتحدّث كل مرة، والرسم مرة كل
        # PROGRESS_EMIT_MS على الأكثر.
        self._progress_index = None
        self._progress_emit = QtCore.QTimer(self)
        self._progress_emit.setSingleShot(True)
        self._progress_emit.setInterval(PROGRESS_EMIT_MS)
        self._progress_emit.timeout.connect(self._flush_progress)
        self._download_window = None
        self._download_runner = None
        self._download_pair = None
        self._sync_runner = None
        self._setup_panel = None
        self._setup_shown = False

        self.watch_host = _WatchHost(self)
        self.watch = WatchPanel(self.watch_host)
        if frozen.enabled("folder_watch"):
            self.workspace.add_watch_panel(self.watch)
            self.watch.notice.connect(self._watch_notice)
            self.watch.configured.connect(self._sync_tray)
        self._quitting = False
        # «مين طلب الخروج» مش «فيه خروج مطلوب»: البرنامج بيقفل نفسه كمان
        self._quit_asked_by_a_person = False
        # قفل بيستنى الشغل يقف من غير ما يجمّد الواجهة: الحالة دي بتخلي
        # الواجهة بتترسم، والمؤقت بيسأل «اقفل دلوقتي» لو الشغل طول
        self._close_pending = False
        # وقت ما القفل اتطلب: منه بيتقاس waited_ms، وبيتصفّر مع الحالة
        self._close_wait_started = None
        self._force_closing = False
        # مين طلب القفل اللي مستني: بني آدم ولا كود. بيحدد إذا كان في سؤال
        # عند انتهاء المهلة، لأن اللي مالوش حد يجاوب مايتسألش.
        self._close_asked_by_a_person = False
        self._close_saved = False
        # الطابور بيتحفظ أثناء الشغل كمان، مش عند القفل بس: القفل مرتب
        # (بياخد أول ضغطة)، والانهيار أو القتل أو قطع الكهرباء مش مرتب. من
        # غير ده، كل اللي في الطابور والسطور بيضيع مع أول انهيار.
        self._closing_started = False
        self._session_timer = QtCore.QTimer(self)
        self._session_timer.setSingleShot(True)
        self._session_timer.setInterval(SESSION_SAVE_DELAY_MS)
        self._session_timer.timeout.connect(self._save_session_now)
        for signal in (self.batch.changed, self.batch.fileChanged,
                       self.lineset.changed):
            signal.connect(self._schedule_session_save)
        # الانتظار نفسه في closing.py، زي نافذة الصفحة: مؤقت، مش خيط واجهة
        # واقف. القرارات هنا، والقاعدة هناك.
        self._closing = _closing.ClosingWait(self._close_work_running,
                                             CLOSE_GRACE_MS, self)
        self._closing.expired.connect(self._close_wait_expired)
        self._closing.finished.connect(self._maybe_finish_pending_close)
        self._tray_hidden = False
        self._last_watch_notice = float("-inf")
        self._previous_quit_policy = True
        self._init_tray()
        # النافذة كلها بتستقبل السحب: الإطار الشفاف هو اللي بيوضّح إنها
        # بقت هدف، وبيتشال أول ما السحب يخرج
        self.setAcceptDrops(True)
        self._drop_frame = QtWidgets.QFrame(self)
        self._drop_frame.setObjectName("WindowDropFrame")
        self._drop_frame.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        self._drop_frame.hide()
        # السحب بيوصل للتحويل حتى لو نزل على خانة كتابة بتقبل سحب نص بنفسها
        # (خانة البحث، خانة تعديل سطر): الفلتر بياخد سحب الملفات بس
        QtWidgets.QApplication.instance().installEventFilter(self)
        # النافذتين اللي السحب بيفتحهم: بيفضلوا مرجعين هنا عشان ما يتقفلوش
        self._drop_settings = None
        self._translate_dialog = None
        self.setWindowTitle(brand.say("{product} %s") % UI_VERSION)
        width, height = self._start_size()
        self.resize(width, height)
        # المقاس الأدنى بيتحسب من التخطيط في _apply_minimum_size، ومكانه
        # الحقيقي بعد ما النافذة تظهر: قبل كده التخطيط لسه ما اتحسبش والقياس
        # بيرجّع الأرضية مش اللي المحتوى محتاجه. السطر ده أرضية مؤقتة بس،
        # عشان النافذة ما تتفتحش صغيرة في اللحظة اللي قبل أول show.
        self.setMinimumSize(self.minimumSizeHint())

        self._runner = self._spawn_runner()
        self._runner.status.connect(self._on_task_status)
        self._runner.result.connect(self._on_task_result)
        self._runner.failed.connect(self._on_task_failed)
        self._runner.finished.connect(self._on_task_finished)

        ws = self.workspace
        ws.addFilesRequested.connect(self.choose_files)
        ws.clearQueueRequested.connect(self.clear_queue)
        ws.startRequested.connect(self.start_batch)
        ws.pauseRequested.connect(self.pause_batch)
        ws.redoRequested.connect(self.redo_file)
        ws.cancelRequested.connect(self.cancel)
        ws.fileSelected.connect(self.show_file)
        ws.logRequested.connect(self.open_log)
        ws.setupRequested.connect(self.open_setup)
        ws.retryRequested.connect(self.retry_file)
        ws.exportRequested.connect(self.export)
        ws.previewRequested.connect(lambda: self.burn_preview())
        ws.recheckRequested.connect(self.recheck_last_burn)
        ws.subtitleEditRequested.connect(self.open_in_subtitle_edit)
        ws.lastRunRequested.connect(self.open_last_run)
        ws.seekRequested.connect(self._seek)
        ws.settingsRequested.connect(self.open_settings)
        ws.presetRequested.connect(self.open_preflight)
        ws.presetPicked.connect(self.pick_preset)
        ws.presetSaveRequested.connect(self.save_template_as)
        ws.pathRequested.connect(self.choose_output)
        ws.openFileRequested.connect(self.open_output)

        self.workspace.lines.saveAsRequested.connect(self.save_subtitles_as)
        # معاينة الكارت: الستايل من بانل الحرق، والفيديو من الملف المعروض
        self.workspace.lines.preview.set_style_provider(self._preview_burn_style)
        # «اختار فيديو» في رأس المعاينة بيفتح نفس اختيار الفيديو بتاع البرنامج،
        # فالفيديو اللي بيتضاف هو اللي بيتعرض في المحرر والمعاينة.
        self.workspace.lines.preview.pickRequested.connect(self.choose_files)
        self.workspace.lines.syncRequested.connect(self.sync_with_video)
        self.workspace.lines.tidyRequested.connect(self.tidy_lines)
        self.workspace.lines.checkRequested.connect(self.check_quality)
        self.set_sync_state()
        self.set_export_formats()
        self.refresh_last_run()
        self.lineset.saved.connect(lambda _p: self.workspace.refresh_counts())
        self.lineset.saveFailed.connect(self._on_save_failed)
        try:
            engine.configure_keys(settings)
        except Exception:
            engine.log_exception("configure_keys failed")

        # كل ثانية: وقت المرحلة الشغالة في الطابور وفي النص
        self.stage_timer = QtCore.QTimer(self)
        self.stage_timer.setInterval(1000)
        self.stage_timer.timeout.connect(self._tick_stages)
        self.stage_timer.start()

        self._standing_down = False
        # ملفات جاية من قايمة كليك يمين في المستكشف: المحرك بيسيبها في طابور،
        # والنافذة بتسحبه هنا على خيط الواجهة (خيط البورت ما ينفعش يلمس Qt)
        self.open_timer = QtCore.QTimer(self)
        self.open_timer.setInterval(300)
        self.open_timer.timeout.connect(self._take_open_paths)
        self.open_timer.start()
        # نبض الجلسة: بنسأل المحرك كل ٥ ثواني لو نسخة تانية خدت الجلسة
        self.session_timer = QtCore.QTimer(self)
        self.session_timer.setInterval(5000)
        self.session_timer.timeout.connect(self._watch_session)
        self.session_timer.start()
        self.retranslate()
        self.workspace.refresh()
        # الجلسة اللي فاتت: الطابور والسطور بيفضلوا، ومفيش حاجة بتبدأ لوحدها
        self.restore_session()

    # ---------- جلسة الشاشة ----------
    def session_path(self):
        """ملف الجلسة في مجلد بيانات البرنامج، مش في مجلد السجلات.

        المحرك بيقول مكان بياناته بنفسه (data_dir). قبل كده كنا بناخد أبو
        مجلد السجلات، وأي محرك اختبار بيرجّع مجلد مؤقت من غير logs كان كل
        النوافذ بتتقاسم /tmp/session.json.
        """
        from . import session_store
        try:
            base = self.engine.data_dir()
        except Exception:
            base = ""
        if not base:
            try:
                base = os.path.dirname(str(self.engine.logs_dir()))
            except Exception:
                return ""
        return session_store.session_path(base) if base else ""

    def _schedule_session_save(self, *_args):
        """تغيير في الطابور أو السطور: حفظ واحد بعد ما يهدى الشغل.

        المؤقت بيتعاد تشغيله مع كل تغيير، فسحب عشرين ملف بيكتب مرة واحدة
        بعد آخرهم - مش عشرين مرة، وكل مرة بتكتب الملف كله.
        """
        if self._closing_started:
            return
        timer = getattr(self, "_session_timer", None)
        if timer is not None:
            timer.start()

    def _save_session_now(self):
        """الحفظ اللي المؤقت بيوصله. القفل بيوقف المؤقت، عشان ترتيبه."""
        if self._closing_started:
            return
        try:
            self.lineset.save()
        except Exception:
            self.engine.log_exception("Session: saving the edited lines failed")
        self.save_session()

    def save_session(self):
        """بيحفظ الطابور والسطور. الكتابة ذرّية، والفشل بيتسجل مش بيوقف القفل."""
        from . import session_store
        path = self.session_path()
        if not path:
            return False
        try:
            data = session_store.snapshot(self.batch.files, self.batch.mode,
                                          self.batch.preset.as_dict(),
                                          self.batch.index)
        except Exception:
            self.engine.log_exception("Session: building the snapshot failed")
            return False
        if not session_store.save(path, data):
            self.engine.log("Session: could not write %s - the previous one is untouched" % path)
            return False
        return True

    def restore_session(self):
        """بيرجّع الطابور والسطور من آخر مرة، من غير ما يبدأ أي شغل."""
        from . import session_store
        path = self.session_path()
        if not path:
            return 0
        data, why = session_store.load(path)
        if data is None:
            if why not in ("", "missing"):
                # الملف التالف بيفضل مكانه للفحص، والبرنامج بيفتح فاضي
                self.engine.log("Session: %s was not readable (%s) - opening empty, "
                                "the file is left as it is" % (path, why))
            return 0
        entries, index, missing = session_store.restore(data)
        added = 0
        refused = []
        for row in entries:
            if not self.batch.add([row["path"]]):
                # الطابور رفض الملف (امتداد مش مدعوم، أو الملف نفسه مش صالح):
                # ما ينفعش يختفي من غير كلمة - المستخدم شايفه امبارح ومش شايفه النهاردة
                refused.append(row["path"])
                continue
            entry = self.batch.files[-1]
            entry.state = row["state"]
            entry.srt, entry.txt = row["srt"], row["txt"]
            entry.translated, entry.burned = row["translated"], row["burned"]
            entry.language, entry.rows = row["language"], row["rows"]
            entry.phase = row["phase"]
            entry.live = list(row["live"])
            added += 1
        if added:
            self.batch.changed.emit()
            self.show_file(max(0, min(int(index), added - 1)))
            self.workspace.refresh()
            # صف رجع من الجلسة وفيه فيديو محروق: الزرار بيبقى حيّ بسببه، مش
            # بذاكرة آخر تشغيل اللي ممكن تكون اتفضّت
            self.refresh_last_run()
            self.engine.log("Session: %d file(s) restored" % added)
        if missing:
            self.engine.log("Session: %d file(s) from the last session are no longer "
                            "on disk and were not restored" % missing)
        for path in refused:
            self.engine.log("Session: %s was not restored - the queue does not accept it"
                            % path)
        lost = int(missing) + len(refused)
        if lost:
            # الشريط بيفضل مقروء: الرقم والسبب، مش اختفاء صامت
            self._drop_notice(tr("session_not_restored") % lost)
        return added

    def _spawn_runner(self):
        runner = TaskRunner(self)
        self._runners.append(runner)
        runner.finished.connect(lambda r=runner: self._drop_runner(r))
        return runner

    def _drop_runner(self, runner):
        if runner in self._runners:
            self._runners.remove(runner)
        runner.deleteLater()

    # ---------- مقاسات ----------
    @staticmethod
    def _available():
        screen = QtWidgets.QApplication.primaryScreen()
        if screen is None:
            return None
        try:
            return screen.availableGeometry()
        except Exception:
            return None

    def _start_size(self):
        rect = self._available()
        if rect is None or rect.width() < 300 or rect.height() < 300:
            return 1366, 768
        return min(1440, max(640, rect.width() - 24)), min(900, max(480, rect.height() - 60))

    # ---------- المقاس الأدنى ----------
    # الحارس القديم كان بيتحسب مرة واحدة في __init__ قبل ما التخطيط يبقى
    # صالح، فكان بيرجّع الأرضية (١٠٠٠×٦٤٠) ويقفل عليها، وما كانش بيتحسب تاني
    # لما اللغة أو حجم الخط يتغيّر. يعني النافذة كانت مسموح لها بمقاس المحتوى
    # ما بيدخلش فيه: عند ١٠٠٪ المحتوى محتاج ١٠٤٨×٦٥٠ والحارس ١٠٠٠×٦٤٠، وعند
    # ١٤٠٪ عربي المحتوى محتاج أكتر من ١٠٩٠ بكسل والحارس لسه ١٠٠٠.
    def _workspace_need(self, width, height):
        """أصغر مقاس المساحة بتطلبه عند مقاس معيّن، والمقاس ده بيتفرض فعلًا.

        `workspace.resize()` مش بتأخذ مفعول: التخطيط الأب بيرجّع المساحة لمقاسها،
        فالطلب اللي بيتقاس بعدها هو طلب مقاس النافذة الحالي مش المقاس اللي
        طلبناه — وده اللي خلّى الحارس يختلف حسب مكان النافذة اللي بدأت منه.
        `setFixedSize` هي اللي بتخلي المساحة تاخد المقاس، والحدّين القدام
        بيرجعوا في finally.

        الشريط السفلي بيتقفل وقت القياس، عشان أدنى ارتفاع النافذة ما يتضمنهوش.
        """
        panel = self.workspace.burn_panel
        open_now = panel.isVisible()
        size = self.workspace.size()
        minimum = self.workspace.minimumSize()
        maximum = self.workspace.maximumSize()
        try:
            panel.setVisible(False)
            self.workspace.setFixedSize(max(1, int(width)), max(1, int(height)))
            self._activate_layouts(self.workspace)
            return self.workspace.minimumSizeHint()
        finally:
            panel.setVisible(open_now)
            self.workspace.setMinimumSize(minimum)
            self.workspace.setMaximumSize(maximum)
            self.workspace.resize(size)

    @staticmethod
    def _activate_layouts(widget):
        """تفعيل تخطيطات المساحة كلها، الأعمق الأول.

        تفعيل تخطيط المساحة لوحده مش كفاية: التخطيطات الجوّه بتفضل على هندسة
        آخر تفعيل، فطلب المحتوى بيرجّع هندسة المقاس القديم — وده اللي كان
        بيخلّي الحارس يختلف حسب مكان النافذة اللي بدأت منه (١٢٥٩×٦١٣ من
        ١٤٠٠×٩٤٠ و١١٠٩×٤٩٨ من ١٠٠٠×٦٠٠ عند نفس المقاس المفروض). بعد تفعيل
        الشجرة كلها الطلب بقى ١١٥١×٤٩٨ من المكانين.
        """
        kids = widget.findChildren(QtWidgets.QWidget)
        for child in reversed(kids):
            layout = child.layout()
            if layout is not None:
                layout.activate()
        layout = widget.layout()
        if layout is not None:
            layout.activate()

    def _content_minimum(self):
        """المحتوى بيلزم قد إيه عند العرض اللي النافذة هتاخده فعلًا.

        مفيش «مقاس أدنى للمحتوى» مستقل عن المقاس اللي بيتسأل عنده: التخطيط
        بيرجّع رقم أكبر لما العرض يقل (النص بيلفّ، والأعمدة نسبة من العرض)،
        وده اتقاس: ar 100% بيرجّع ١١٤٧ عند عرض ١ بكسل و٩٨٨ عند عرض النافذة.
        فالحارس معرّف هنا على مقاس حقيقي: عرض الفتح (أو الشاشة لو هي أضيق)،
        والطلب بيتقاس عنده هو. اللي يزيد عن كده بيسكرول جواها.

        العرض المرجعي هو min(عرض الفتح، عرض الشاشة): عرض الفتح هو اللي
        المستخدم بياخده فعلًا، والشاشة سقف. نفس الحاجة للارتفاع.
        """
        # الحواف من شريط السكرول بس، مش من مقاس النافذة الحالي: قياسها من
        # النافذة بيخلي الحارس يختلف حسب المقاس اللي النافذة كانت عليه.
        #
        # وسمك مش طول: للشريط الرأسي العرض هو السمك، وللأفقي الارتفاع هو
        # السمك. sizeHint().height() للشريط الرأسي هو طول الشريط (حوالي
        # ١٦٠ بكسل)، وكان بيتضاف لارتفاع الحارس فينفخه ١٦٠ بكسل من غير سبب.
        # وبنحجز السمك دايمًا حتى لو الشريط مخفي (AsNeeded): ظهوره بيتحدد
        # بالمقاس اللي الحارس نفسه بيفرضه، فقراءة isVisible() هنا بتخلي
        # الحارس يعتمد على حالة عابرة بدل المحتوى.
        chrome_w = 0
        chrome_h = 0
        scroll = getattr(self, "scroll", None)
        if scroll is not None:
            style = scroll.style()
            thickness = style.pixelMetric(QtWidgets.QStyle.PM_ScrollBarExtent,
                                          None, scroll)
            chrome_w += thickness
            chrome_h += thickness
        opening_w, opening_h = self._start_size()
        limit = self._screen_limit()
        ref_w = opening_w if limit is None else min(opening_w, limit.width())
        ref_h = opening_h if limit is None else min(opening_h, limit.height())
        # الشريط السفلي بقى برّه المساحة، فطوله بيتحسب هنا: المساحة بتتقاس
        # على الارتفاع اللي فضلها فعلًا (النافذة ناقص الشريط)، والحارس بيرجّع
        # الارتفاع ده + الشريط.
        bar_h = 0
        bar = getattr(self.workspace, "export_bar", None)
        if bar is not None:
            bar_h = max(0, int(bar.sizeHint().height()))
        need = self._workspace_need(max(1, ref_w - chrome_w),
                                    max(1, ref_h - chrome_h - bar_h))
        return QtCore.QSize(need.width() + chrome_w,
                            need.height() + chrome_h + bar_h)

    def _apply_minimum_size(self):
        """الحارس: النافذة ما بتنزلش تحت المحتوى، ولا تطلب أكتر من الشاشة."""
        if not self.isVisible():
            return
        updates = self.updatesEnabled()
        self.setUpdatesEnabled(False)
        try:
            need = self._content_minimum()
            limit = self._screen_limit()
            if limit is not None:
                need = QtCore.QSize(min(need.width(), limit.width()),
                                    min(need.height(), limit.height()))
        finally:
            self.setUpdatesEnabled(updates)
        if (self.minimumWidth(), self.minimumHeight()) != (need.width(), need.height()):
            self.setMinimumSize(need.width(), need.height())

    def _screen_limit(self):
        """أكبر مقاس النافذة مسموح تطلبه: الشاشة المتاحة، مش أكتر."""
        rect = self._available()
        if rect is None or rect.width() < 300 or rect.height() < 300:
            return None
        return QtCore.QSize(rect.width(), rect.height())

    def _watch_screens(self):
        """الشاشة بتتغيّر: سقف الشاشة الصغيرة ما يفضلش ثابت على الكبيرة."""
        if not getattr(self, "_screen_signals", False):
            app = QtWidgets.QApplication.instance()
            if app is not None:
                app.screenAdded.connect(self._on_screen_changed)
                app.screenRemoved.connect(self._on_screen_changed)
                self._screen_signals = True
        handle = self.windowHandle()
        if handle is not None and not getattr(self, "_screen_watched", False):
            handle.screenChanged.connect(self._on_screen_changed)
            self._screen_watched = True

    def _on_screen_changed(self, _screen=None):
        self._apply_minimum_size()

    # ---------- نصوص ومظهر ----------
    def retranslate(self):
        self.setWindowTitle(brand.say("{product} %s") % UI_VERSION)
        self.workspace.retranslate()
        # بانل المتابعة وقائمة الأيقونة نصوصهم من عندهم: من غير النداء ده
        # بيفضلوا بلغة البناء بعد ما الواجهة تتغيّر.
        watch = getattr(self, "watch", None)
        if watch is not None and hasattr(watch, "retranslate"):
            watch.retranslate()
        if hasattr(self, "retranslate_tray"):
            self.retranslate_tray()

    def apply_direction(self):
        rtl = i18n.language() == "ar"
        QtWidgets.QApplication.setLayoutDirection(QtCore.Qt.RightToLeft if rtl
                                                  else QtCore.Qt.LeftToRight)

    def set_language(self, code):
        code = "en" if str(code).startswith("en") else "ar"
        i18n.set_language(code)
        self.settings["ui_language"] = code
        self.apply_direction()
        self.retranslate()
        # النص اتغيّر، وعرضه اتغيّر معاه: الحارس لازم يتقاس تاني على المحتوى
        # الجديد، وإلا النافذة تفضل مسموح لها بمقاس يكفي اللغة القديمة.
        self._apply_minimum_size()
        self.languageChanged.emit(code)
        # الرفض بيتقال، والاختيار شغال في الذاكرة لحد ما البرنامج يقفل
        self._save_settings()

    def _save_settings(self):
        """حفظ الإعدادات من النافذة: الرفض بيتقال، مش يتبلع.

        False صريحة هي الرفض: محرك مزيّف أو قديم بيرجّع None، وده مش رفض.
        """
        if self.engine.save_settings(self.settings) is not False:
            return True
        QtWidgets.QMessageBox.warning(self, tr("nav_settings"), tr("settings_not_saved"))
        return False

    def set_dark(self, dark):
        self.settings["dark"] = bool(dark)
        theme.apply(QtWidgets.QApplication.instance(), bool(dark),
                    self.settings.get("font_scale", 100))
        self._apply_minimum_size()
        self.engine.save_settings(self.settings)

    def set_font_scale(self, scale):
        self.settings["font_scale"] = int(scale or 100)
        theme.apply(QtWidgets.QApplication.instance(), bool(self.settings.get("dark")),
                    self.settings["font_scale"])
        # الخط كبر أو صغر، واللي المحتوى محتاجه اتغيّر معاه: نفس الحارس القديم
        # كان بيفضل ١٠٠٠×٦٤٠ عند ١٤٠٪ والمحتوى محتاج أكتر منه.
        self._apply_minimum_size()

    # ---------- الطابور ----------
    def add_paths(self, paths):
        added = self.batch.add(paths)
        for entry in added:
            if not entry.language:
                entry.language = "auto"
        if added:
            self.batch.changed.emit()
            if not self.busy and self.batch.index == 0:
                self.show_file(0)
            self._measure_added(added)
        return len(added)

    def _measure_added(self, entries):
        """طول كل ملف جديد بيتقاس بره خيط الواجهة، مرة واحدة للملف.

        `video_hours` بيشغّل ffprobe، و`batch.estimate` كان بينادي عليه تاني
        لنفس الملف - يعني عشرين ملف = أربعين ffprobe على خيط الواجهة،
        والنافذة واقفة طول ما هما بيجرّوا. الرقم مش مستعجل: هو طول الفيديو
        والوقت المتوقع في ملخص الدفعة، فبيتحسب على خيط تاني والصفوف بتتحدّث
        لما يرجع.
        """
        paths = [entry.path for entry in entries if entry.path]
        if not paths:
            return

        def work(ctx):
            hours = {}
            for path in paths:
                if ctx.cancel.is_set():
                    break
                try:
                    hours[path] = float(self.engine.video_hours(path) or 0.0)
                except Exception:
                    hours[path] = 0.0
            return hours

        runner = self._spawn_runner()
        runner.result.connect(self._measured)
        runner.start(work, on_error=lambda error: {})

    def _measured(self, hours):
        """نتيجة القياس: الطول والوقت المتوقع للصفوف اللي لسه في الطابور."""
        if not isinstance(hours, dict) or not hours:
            return
        for index, entry in enumerate(self.batch.files):
            if entry.path not in hours:
                continue
            entry.duration = float(hours[entry.path]) * 3600.0
            entry.expected = self.batch.estimate_from_hours(hours[entry.path])
            self.batch.fileChanged.emit(index)

    # ---------- السحب على النافذة كلها ----------
    # النافذة كلها هدف سحب، مش صندوق واحد: المستخدم بيسحب الملف على أي حتة
    # في الشاشة الواحدة. الفولدر مالوش مكان في الطابور، فبيتقول ليه ليه.
    def dragEnterEvent(self, event):
        if any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()
            self._set_drop_hover(True)
        else:
            event.ignore()

    def eventFilter(self, obj, event):
        """سحب ملف على أي حاجة جوه النافذة بيوصل للتحويل، مش لخانة كتابة.

        بعض الودجات بتقبل سحب نص بنفسها (QLineEdit في خانة البحث وفي محرر
        السطر): من غير الفلتر ده المسار بيتكتب جوه السطر والملف يضيع. الفلتر
        بياخد سحب الملفات بس، وسحب النص جوه التطبيق بيفضل زي ما هو.
        """
        kind = event.type()
        if kind in (QtCore.QEvent.DragEnter, QtCore.QEvent.DragMove,
                    QtCore.QEvent.Drop, QtCore.QEvent.DragLeave):
            widget = obj if isinstance(obj, QtWidgets.QWidget) else None
            if widget is not None and widget.window() is self:
                if kind == QtCore.QEvent.DragLeave:
                    self._set_drop_hover(False)
                else:
                    mime = event.mimeData()
                    if mime is not None and mime.hasUrls() and any(
                            url.isLocalFile() for url in mime.urls()):
                        if kind == QtCore.QEvent.Drop:
                            self.dropEvent(event)
                        else:
                            event.acceptProposedAction()
                            self._set_drop_hover(True)
                        return True
        return super().eventFilter(obj, event)

    def dragLeaveEvent(self, event):
        self._set_drop_hover(False)

    def dropEvent(self, event):
        self._set_drop_hover(False)
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if not paths:
            event.ignore()
            return
        event.acceptProposedAction()
        if self.is_busy():
            # سحب على نافذة مشغولة ما يضيفش ولا ملف: الطابور بيتغيّر تحت الشغل
            self._drop_notice(tr("drop_busy"))
            return
        folders = [path for path in paths if os.path.isdir(path)]
        files = [path for path in paths if path not in folders]
        messages = []
        if folders:
            # لوحة المتابعة هي اللي بتفعّل أو تغيّر مجلد المتابعة
            self.folderDropped.emit(folders[0])
            messages.append(tr("drop_folder_unconnected") % os.path.basename(folders[0]))
        if files:
            # التوجيه هو اللي بيقرر المكان، ومش بنفرضه بعدين: الفيديو للطابور،
            # والترجمة للسطور، والباقي بيقول سببه.
            messages.extend(self._route_dropped(files))
        if messages:
            self._drop_notice("  \u00b7  ".join(messages))

    # ---------- ملفات من كليك يمين في المستكشف ----------
    def _take_open_paths(self):
        take = getattr(self.engine, "take_open_paths", None)
        if not callable(take):
            return
        try:
            paths = take()
        except Exception:
            self.engine.log_exception("take_open_paths failed")
            return
        if paths:
            # السجل هو اللي بيقول إن الملف وصل للنسخة المفتوحة: من غيره ملف
            # كليك يمين بيضيع من غير أي أثر يتشاف
            self.engine.log("Open: took %d file(s) from the running-copy handoff: %s"
                            % (len(paths), ", ".join(os.path.basename(path) for path in paths)))
            self.open_paths(paths)

    def open_paths(self, paths):
        """ملف من قايمة كليك يمين: النافذة بترجع، والملف بياخد مساره.

        الفيديو والصوت بيروحوا للطابور وبيقفوا مستنيين: الضغط على كليك يمين
        طلب فتح البرنامج بالملف، مش طلب تشغيله بالإعدادات اللي كانت متسابة من
        مرة فاتت. اللي بيبدأ هو زرار البدء، زي أي ملف بيتضاف من الشاشة.
        الترجمة والنص والمستند بيروحوا لمكانهم. النوع اللي التطبيق ما بيعرفهوش
        بيتقال في رسالة، مش في سطر حالة ممكن ما يتشافش.
        """
        self._force_show("the files handed over from Explorer")
        groups = routing.split(paths, self.engine.INPUT_EXTS)
        # الفيديو والصوت بس هما اللي بيدخلوا الطابور: الترجمة كان بيدخل الطابور
        # كأنها فيديو فيتبعت للتفريغ، والنص والمستند مالهمش مكان فيه أصلًا.
        media = list(groups.get(routing.MEDIA) or [])
        # الفولدر بيتفتح زي ما main كان بيعمل: الملفات اللي جواه هي اللي بتدخل
        # الطابور، مش الفولدر نفسه.
        folders = [p for p in paths if os.path.isdir(p)]
        added = self.add_paths(media + folders) if (media or folders) else 0
        if added:
            # ترجمة جت مع الفيديو في نفس الدروب: الصف بيقول كده. الدروب بيسيب
            # الترجمة في المحرر والفيديو في الطابور، فالصف كان بيبان كأن مفيش
            # ترجمة جت معاه.
            self._note_sibling_subtitles(groups.get(routing.SUBTITLE) or [])
            # مش بنبدأ من هنا: الملف جه من كليك يمين، وده طلب فتح البرنامج
            # بالملف. اللي بيقرر يبدأ هو اللي بيشوف الطابور والإعدادات قدامه.
            self.workspace.lines.status_message(
                tr("explorer_ready") % (added, tr("start")))
        said = []
        others = [p for p in paths if p not in media and p not in folders]
        if others:
            said.extend(self._route_dropped(others))
        if said:
            self._drop_notice("  \u00b7  ".join(said))

    def _note_sibling_subtitles(self, subtitles):
        """الترجمة اللي جت مع الفيديو في نفس الدروب بتتكتب على صف الفيديو.

        السطر ده عرض بس: مش بيمنع التفريغ، ومش بيغيّر مسار التصدير، والبدء
        بيعمل اللي بيعمله سواء الترجمة دي جت مع الفيديو أو لا. اللي بيقرا
        الملف هو المحرر (والحرق بياخد الملف المفتوح في المحرر).
        """
        by_stem = {}
        for path in subtitles:
            stem = os.path.splitext(os.path.basename(path))[0].casefold()
            by_stem.setdefault(stem, path)
        if not by_stem:
            return 0
        marked = 0
        for entry in self.batch.files:
            stem = os.path.splitext(os.path.basename(entry.path))[0].casefold()
            srt = by_stem.get(stem)
            if not srt or entry.sibling_srt == srt:
                continue
            entry.sibling_srt = srt
            marked += 1
        if marked:
            self.batch.changed.emit()
        return marked

    def _subtitle_has_lines(self, path):
        """الملف بيتقرا كترجمة؟ بنسأل قبل التحميل، عشان المحرر ما يتفضّاش بملف مش مقروء."""
        from .state import load_lines
        try:
            return bool(load_lines(path))
        except Exception:
            self.engine.log_exception("Drop: reading %s as subtitles failed"
                                      % os.path.basename(path))
            return False

    def _route_dropped(self, files):
        """كل ملف بيروح لوجهته من نفس السحبة، ورسالة واحدة بتقول راح فين.

        النوع من routing (امتداد + محتوى)، والنافذة بس بتوصّل النوع بمكانه:
        الفيديو والصوت للطابور، الترجمة للمحرر، القاموس للاستيراد، الذاكرة
        للاستيراد، والمستند والنص لصفحة الترجمة في وضع النص. اللي مش مدعوم
        بيقول سببه بالظبط - مفيش ملف بيتقبل وبعدين يتشال من غير كلمة.
        """
        from . import routing
        groups = routing.split(files, getattr(self.engine, "INPUT_EXTS", ()))
        said = []
        media = groups.get(routing.MEDIA) or []
        if media:
            before = len(self.batch.files)
            added = self.add_paths(media)
            fresh = [entry.path for entry in self.batch.files[before:]]
            if added == 1:
                said.append(tr("route_queue_one") % os.path.basename(fresh[0]))
            elif added:
                said.append(tr("route_queue") % added)
            if added < len(media):
                # الملف اللي كان في الطابور أصلاً بيتقال بالاسم، مش بيتسكت عنه
                known = {os.path.abspath(path) for path in fresh}
                skipped = [path for path in media
                           if os.path.abspath(path) not in known]
                said.append(tr("route_queue_duplicate")
                            % os.path.basename(skipped[0] if skipped else media[0]))
        subtitles = groups.get(routing.SUBTITLE) or []
        if subtitles:
            name = os.path.basename(subtitles[0])
            # has_unsaved هي الاسم اللي LineSet عنده فعلًا. قبل كده كان بيتسأل عن
            # "dirty" - اسم مش موجود - فالجواب دايمًا False، والترجمة بتيجي فوق
            # تعديلات المستخدم من غير ما حد يقول حاجة.
            if self.lineset.has_unsaved():
                said.append(tr("route_subtitle_unsaved") % name)
            elif not self._subtitle_has_lines(subtitles[0]):
                # ملف مش مقروء كترجمة: بيتقال سببه، والمحرر بيفضل زي ما هو. قبل
                # كده كان بيوصل «فتحت الترجمة في المحرر» ومحرر فاضي - الملف
                # بيتجاهل بصمت تحت رسالة نجاح.
                said.append(tr("editor_broken_file") % name)
            else:
                self.lineset.load(subtitles[0])
                key = "route_subtitle_first" if len(subtitles) > 1 else "route_subtitle"
                said.append(tr(key) % name)
        pairs = groups.get(routing.PAIRS) or []
        if pairs:
            # الملف بيتجهّز في نفس خانة الاستيراد اللي في الإعدادات، والصفحة بتتفتح
            self.open_glossary(pairs[0])
            said.append(tr("route_pairs") % os.path.basename(pairs[0]))
            if len(pairs) > 1:
                said.append(tr("route_pairs_first") % (os.path.basename(pairs[0]),
                                                       os.path.basename(pairs[1])))
        memory = groups.get(routing.MEMORY) or []
        if memory:
            # الذاكرة مالهاش تجهيز مسبق: الرسالة بتسمّي الزرار بالاسم وبتفتح
            # الصفحة اللي هو فيها، فالملف مش بيتشال من غير طريق
            self.open_memory()
            said.append(tr("route_memory") % os.path.basename(memory[0]))
        documents = groups.get(routing.DOCUMENT) or []
        if documents:
            self.open_translate(documents[0])
            said.append(tr("route_document") % os.path.basename(documents[0]))
            if len(documents) > 1:
                said.append(tr("route_document_first") % (os.path.basename(documents[0]),
                                                          os.path.basename(documents[1])))
        texts = groups.get(routing.TEXT) or []
        if texts:
            # نص من غير توقيتات: مستحيل يبقى ترجمة بتوقيتات، وبيتعامل كنص في
            # صفحة الترجمة - مش سطر واحد بتوقيت مخترع
            self.open_translate(texts[0])
            said.append(tr("route_text") % os.path.basename(texts[0]))
            if len(texts) > 1:
                said.append(tr("route_document_first") % (os.path.basename(texts[0]),
                                                          os.path.basename(texts[1])))
        for kind, key in ((routing.PDF, "doc_pdf"),
                          ("encrypted", "doc_encrypted"), ("broken", "doc_broken"),
                          ("no_text", "doc_no_text"), ("legacy_word", "doc_legacy_word"),
                          ("legacy_excel", "doc_legacy_excel"),
                          ("legacy_powerpoint", "doc_legacy_powerpoint"),
                          ("presentation", "doc_presentation"),
                          ("apple_document", "doc_apple"),
                          ("unreadable", "doc_broken"),
                          (routing.UNKNOWN, "route_unknown")):
            found = groups.get(kind) or []
            if found:
                said.append(tr(key) % os.path.basename(found[0]))
        return said

    # ---------- وجهات السحب: كل وجهة بتتفتح مرة واحدة ----------
    def open_glossary(self, path):
        """القاموس بيتجهّز في صفحة الاستيراد، والصفحة بتتفتح على طول."""
        page = self._drop_settings_page()
        page.offer_glossary(path)
        page.glossary_import_btn.setFocus()
        return page

    def open_memory(self):
        """الذاكرة: الصفحة اللي فيها «استورد الذاكرة»، والزرار هو اللي بياخد التركيز."""
        page = self._drop_settings_page()
        page.tm_import_btn.setFocus()
        return page

    def _drop_settings_page(self):
        dialog = self._drop_settings
        if dialog is None:
            dialog = self.build_settings_dialog()
            self._drop_settings = dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        return dialog.page

    def open_translate(self, path):
        """صفحة الترجمة: بيفتحها السحب ومبيحطهاش في الطابور.

        الملف اللي اتسحب بيتحط في الصفحة على طول، فالمستخدم مش بيدور عليه تاني.
        """
        dialog = self._translate_dialog
        if dialog is None:
            from .pages_tools import TranslatePage
            page = TranslatePage(self.engine, self.settings)
            dialog = _BusyPageDialog(page, self)
            dialog.setWindowTitle(tr("nav_translate"))
            widgets.cap_to_screen(dialog, 760, 620)
            QtWidgets.QVBoxLayout(dialog).addWidget(page)
            self._translate_dialog = dialog
        dialog.page.picker.set_path(path)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        return dialog.page

    def _drop_notice(self, message):
        bar = self.statusBar()
        bar.setSizeGripEnabled(False)
        bar.showMessage(str(message), 8000)

    def _set_drop_hover(self, on):
        frame = getattr(self, "_drop_frame", None)
        if frame is None:
            return
        if on:
            frame.setGeometry(self.rect())
            frame.raise_()
        frame.setVisible(bool(on))

    def clear_queue(self):
        """تفضي الطابور بسؤال: الملفات نفسها على الجهاز ما بتتمسحش."""
        if not self.batch.files:
            return False
        if self.busy:
            self.workspace.lines.status_message(tr("locked_hint"))
            return False
        answer = QtWidgets.QMessageBox.question(self, UI_NAME, tr("queue_clear_confirm"))
        if answer != QtWidgets.QMessageBox.Yes:
            return False
        removed = self.batch.clear()
        self.lineset.clear()
        self.workspace.lines.status_message(tr("queue_cleared") % removed)
        self.workspace.refresh()
        return True

    def choose_files(self):
        pattern = " ".join("*" + ext for ext in getattr(self.engine, "INPUT_EXTS", (".mp4",)))
        paths, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self, tr("dialog_title"), "", "%s (%s)" % (tr("dialog_title"), pattern))
        if paths:
            self.add_paths(paths)

    def show_file(self, index):
        if not (0 <= index < len(self.batch.files)):
            return
        self.batch.index = int(index)
        entry = self.batch.files[index]
        self.workspace.queue.select(index)
        self.workspace.load_file(entry)
        # ملف لسه بيتفرّغ: سطوره الحيّة هي اللي بتتعرض، مش ملف فارغ
        live = getattr(entry, "live", None)
        if live and not entry.srt:
            self.lineset.show_live(live)
        # معاينة الكارت بتعرف الفيديو اللي هيقص منه
        try:
            self.workspace.lines.preview.set_video(entry.path)
        except Exception:
            self.engine.log_exception("preview video failed")
        self._load_peaks(entry)

    def _load_peaks(self, entry):
        if not entry or not entry.path:
            return
        peaks = getattr(entry, "_peaks", None)
        if peaks:
            self.workspace.set_waveform_peaks(peaks)
            return

        def work(_ctx):
            # الإلغاء بيمشي جوّه الحساب: الموجة بتتقري شريحة شريحة، وكل شريحة
            # بتسأل الإلغاء قبلها، فالخروج بيحصل في أقل من ثانية بدل ما يستنى
            # تفريغ الملف كله.
            return self.engine.audio_peaks(entry.path, 220,
                                           should_stop=_ctx.cancel.is_set)

        runner = self._spawn_runner()
        runner.result.connect(lambda values: self._peaks_ready(entry, values))
        runner.failed.connect(lambda _message: None)
        runner.start(work, on_error=lambda error: str(error))

    def _peaks_ready(self, entry, values):
        if not values:
            return
        entry._peaks = list(values)
        if self.batch.current() is entry:
            self.workspace.set_waveform_peaks(values)

    def retry_file(self, index):
        if self.busy:
            return
        if 0 <= index < len(self.batch.files):
            entry = self.batch.files[index]
            entry.state = WAITING
            entry.error = ""
            entry.progress = 0
            self.batch.changed.emit()
            self.start_batch([index])

    # ---------- قبل البدء ----------
    def redo_file(self, index):
        """«إعادة» على صف: الملف يرجع مستني، والبدء اللي بعده بيعمله تاني."""
        try:
            entry = self.batch.files[index]
        except IndexError:
            return
        if self.busy:
            self.workspace.lines.status_message(tr("why_start_busy"))
            return
        entry.state = WAITING
        entry.error = ""
        self.batch.changed.emit()
        self.workspace.refresh_counts()

    def pause_batch(self):
        """وقفة مؤقتة عند حدود الملف: مش إلغاء، والباقي بيفضل في القايمة."""
        if self.worker is None or not self.busy:
            return
        self.worker.pause()
        self.workspace.lines.status_message(tr("pausing"))

    def pick_preset(self, name):
        """قالب من قايمة الشيب: بيتبدّل على طول، من غير حوار."""
        try:
            switched = bool(self.batch.switch_preset(str(name or "")))
        except Exception:
            self.engine.log_exception("switching the client preset failed")
            switched = False
        if not switched:
            self.workspace.lines.status_message(tr("preset_missing") % str(name))
            return False
        self.workspace.refresh()
        self.workspace.lines.status_message(tr("preset_switched") % str(name))
        return True

    def save_template_as(self):
        """حفظ القالب الحالي باسم: القايمة بتكبر من نفس الشيب، مش من الإعدادات."""
        from .state import Preset
        current = self.batch.preset
        name, accepted = QtWidgets.QInputDialog.getText(
            self, tr("preset_save"), tr("preset_name"),
            QtWidgets.QLineEdit.Normal, current.name or "")
        name = str(name or "").strip()
        if not accepted or not name:
            self.workspace.lines.status_message(tr("preset_save_no_name"))
            return False
        saved = Preset(name=name, src=current.src, dst=current.dst,
                       engine_name=current.engine_name, style=current.style,
                       out_dir=current.out_dir, naming=current.naming)
        self.batch.store_preset(saved)
        self.workspace.refresh()
        self.workspace.lines.status_message(tr("preset_saved"))
        return True

    def open_preflight(self):
        if self.busy or not self.batch.files:
            return
        dialog = PreflightDialog(self.batch, self)
        self._fill_space_line(dialog)
        try:
            count = int(self.lineset.protected_count())
            name = os.path.basename(self.lineset.path or "")
            dialog.set_protected_lines(count, name)
        except Exception:
            self.engine.log_exception("reading the protected lines failed")
        dialog.startRequested.connect(lambda: self.start_batch())
        dialog.musicRequested.connect(self.open_music)
        dialog.downloadRequested.connect(
            lambda pairs: self.download_translation_models(pairs, dialog))
        dialog.exec()

    def _space_hours(self, entries):
        """ساعات الدفعة من المدد اللي الطابور شايلها، من غير ffprobe على خيط الواجهة.

        المدة اللي الطابور مش عارفها بتخلي الرقم حد أدنى، وده بيتبلّغ للسطر؛
        السكوت عنها كان بيخلي السطر يبان قرار وهو تخمين.
        """
        durations = [float(getattr(entry, "duration", 0.0) or 0.0) for entry in entries]
        return sum(durations) / 3600.0, any(value <= 0 for value in durations)

    def _fill_space_line(self, dialog):
        """سطر المساحة في «قبل البدء»: نفس أرقام فحص المساحة اللي بيسأل قبل التشغيل."""
        hours, estimated = self._space_hours(self.batch.files)
        try:
            info = self.engine.preflight([entry.path for entry in self.batch.files], self.settings,
                                         hours=hours, estimated=estimated)
        except Exception:
            self.engine.log_exception("preflight failed")
            dialog.set_space()
            return
        dialog.set_space(info.get("needed_gb"), info.get("free_gb"), info.get("enough", True),
                         info.get("hours_estimated", False))

    # ---------- التشغيل ----------
    def _space_is_enough(self, queue_paths=None, settings=None):
        """نفس حماية التاب القديم: مساحة أقل من المطلوب بتتسأل قبل ما تبدأ."""
        paths = list(queue_paths or [])
        entries = [entry for entry in self.batch.files if not paths or entry.path in paths]
        hours, estimated = self._space_hours(entries)
        try:
            info = self.engine.preflight(paths, settings or self.settings,
                                         hours=hours, estimated=estimated)
        except Exception:
            # فحص فشل يعني المساحة مش معروفة، مش إنها كفاية. تشغيل بيكمّل
            # على التخمين ده بيموت عند الكتابة بعد ساعات شغل.
            self.engine.log_exception("preflight failed")
            QtWidgets.QMessageBox.warning(self, tr("space_title"),
                                          tr("space_check_failed"))
            return False
        needed = float(info.get("needed_gb", 0) or 0)
        free = float(info.get("free_gb", 0) or 0)
        estimated = bool(info.get("hours_estimated", estimated))
        # مدة مش معروفة = الرقم حد أدنى، فالمقارنة المباشرة بتعدي دايمًا وهي
        # الحالة اللي بتوجع. القاعدة: أقل من ضعف الحد الأدنى بيتسأل، وأكتر منه
        # السطر بيقول إن الرقم حد أدنى والتشغيل بيكمل. المضاعف مش تقدير:
        # بيخلي الجواب ما يتعلقش برقم هو نفسه تخمين.
        tight = estimated and free < 2 * needed
        if info.get("enough", True) and not tight:
            return True
        shape = "space_ask_estimated" if estimated else "space_line"
        message = tr(shape) % (needed, free)
        answer = QtWidgets.QMessageBox.question(
            self, tr("space_title"), message + "\n\n" + tr("space_continue"),
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.No)
        return answer == QtWidgets.QMessageBox.Yes

    def is_busy(self):
        return bool(self.busy)

    def start_batch(self, only=None, watch_signature=None):
        """بيشغّل الدفعة بالوضع والقالب اللي في «قبل البدء».

        watch_signature بييجي من بانل المتابعة: النسخة دي من الملف اتشغلت
        خلاص، فالعامل بيقارنها قبل ما يبدأ تاني.
        """
        if self.busy:
            # «فيه شغل تاني شغال» رسالة، مش صمت: الزر بيقول ليه مش بيعمل حاجة
            self.workspace.lines.status_message(tr("locked_hint"))
            return False
        files = self.batch.files if only is None else [self.batch.files[i] for i in only
                                                       if 0 <= i < len(self.batch.files)]
        if not files:
            return False
        # اللي خلص ما بيتعملش تاني، في التكميل بعد وقفة وفي البدء العادي
        # زي بعض: مفيش فرق بين الاتنين هنا، والفلتر ده هو اللي بيمنع
        # إعادة الملفات. الطابور بيفضل يعرف ده بعد ما البرنامج يتقفل
        # ويتفتح، لأن الحالة محفوظة مع الجلسة. اللي عايز ملف يتعمل تاني
        # بيدوس «إعادة».
        files = [entry for entry in files if entry.state not in _FINISHED_STATES]
        if not files:
            self.workspace.lines.status_message(tr("queue_all_done"))
            return False
        self.lineset.flush()
        settings = dict(self.settings)
        preset = self.batch.preset
        settings["auto_flow"] = self.batch.mode in (MODE_TRANSCRIBE_TRANSLATE,
                                                    MODE_TRANSCRIBE_TRANSLATE_BURN)
        settings["auto_translate_to"] = preset.dst if settings["auto_flow"] else "off"
        # الحرق في نفس التشغيل: وضع رابع صريح. Tk كان بيعمل كده ب«اعمل الخطوات
        # الجاية» + «احرق» مع بعض، وافتراضيها كان مقفول (auto_flow=False).
        settings["auto_burn"] = self.batch.mode == MODE_TRANSCRIBE_TRANSLATE_BURN
        if watch_signature is not None:
            # تشغيل جاي من المتابعة: مفيش حد قدام الشاشة يفتحله مجلد الإخراج
            settings["open_output_after"] = False
        language = _run_language(preset)
        if language:
            settings["language"] = language
        if not self._space_is_enough(queue_paths=[entry.path for entry in files], settings=settings):
            return False
        self.engine.save_settings(settings)
        # المحرك اللي في بطاقة «قبل البدء» هو اللي بيحكم التشغيل ده. بيتحط بعد
        # الحفظ عن قصد: صفحة الأدوات ليها اختيارها المستقل، والتشغيل مش بيكتب
        # فوقه. قبل كده المفتاح ده ما كانش بيتحط خالص، والترجمة التلقائية كانت
        # بتقرا اختيار صفحة الأدوات وتتجاهل اختيار البطاقة.
        settings["translate_engine"] = self.batch.run_engine()
        # اللي كان هيشتغل لو البطاقة مااختارتش: رسالة الوقوف بتقوله، ومش
        # بتقول الافتراضي وهو مش اللي كان هيشتغل.
        settings["translate_engine_fallback"] = (
            str(self.settings.get("translate_engine") or "")
            or self.engine.default_engine())
        # تشغيل جديد بيمسح ذاكرة آخر تشغيل الأول، وإلا الزر كان بيفضل يفتح
        # ملفات التشغيل القديم لحد ما أول فيديو يتحرق في الجديد
        try:
            self.engine.save_last_run([])
        except Exception:
            self.engine.log_exception("clearing the last run failed")
        self.refresh_last_run()

        if self.batch.mode == MODE_TRANSLATE:
            return self._start_translate_only(files, settings)

        queue = [entry.path for entry in files]
        # المسار مش مقاس هنا: `has_video_stream` بيشغّل ffprobe بمهلة ٣٠
        # ثانية، وكان بيتنادى على خيط الواجهة مرة لكل ملف في الدفعة، فالنافذة
        # بتجمّد وتقول «مش بيستجيب». العامل بيقراه في خيطه وبيبعت الإجابة
        # قبل ما الملف يبدأ، والخطة بتتصحّح عليها هنا. الخطة الأولى بتفترض
        # إنه ممكن يكون فيديو عشان المرحلة تتعرض لو حصلت.
        self._plan_settings = dict(settings)
        for entry in files:
            entry.state = RUNNING
            entry.progress = 0
            entry.error = ""
            entry.outputs = []
            entry.plan(settings, self.batch.mode, None)
        self.batch.changed.emit()
        self.busy = True
        self._paused_at = None
        self._set_controls_busy()
        self._queue_paths = queue
        old_thread, old_worker = self.thread, self.worker
        if old_thread is not None:
            release_thread(old_thread)
            if old_worker is not None:
                old_worker.deleteLater()
            self.thread = self.worker = None
        thread = track_thread(QtCore.QThread())
        worker_ = TranscribeWorker(self.engine, queue, settings,
                                   watch_signature=watch_signature)
        worker_.per_file = {entry.path: {"language": entry.language or settings.get("language", "auto")}
                            for entry in files}
        self.thread, self.worker = thread, worker_
        worker_.moveToThread(thread)
        thread.started.connect(worker_.run)
        worker_.status.connect(self._on_status)
        worker_.progress.connect(self._on_progress)
        worker_.file_started.connect(self._on_file_started)
        worker_.file_planned.connect(self._on_file_planned)
        worker_.partial.connect(self._on_partial)
        worker_.file_done.connect(self._on_file_done)
        worker_.file_failed.connect(self._on_file_failed)
        worker_.message.connect(self._on_stage_message)
        worker_.watch_deferred.connect(self.watch_host.watchedDeferred)
        worker_.paused.connect(self._on_paused)
        worker_.all_done.connect(self._on_all_done)
        worker_.all_done.connect(thread.quit, QtCore.Qt.DirectConnection)
        thread.finished.connect(lambda t=thread, w=worker_: self._cleanup_thread(t, w))
        thread.start()
        return True

    def _start_translate_only(self, files, settings):
        """وضع «ترجمة فقط»: بيترجم ترجمة موجودة جنب الملف، وبيبلّغ لو مفيش."""
        preset = self.batch.preset
        for entry in files:
            entry.state = RUNNING
            entry.progress = 0
        self.batch.changed.emit()
        self.busy = True
        self._translate_queue = list(files)
        self._translate_settings = settings
        self._translate_next()
        # اتشغلت فعلًا: اللي بينده start_batch بيقرا القيمة دي، وNone كان
        # بيتقري كأن البدء اترفض
        return True

    def _advance_translate_queue(self):
        """بيسلّم اللي بعده، ولو فيه طابور ترجمة أصلًا.

        _translate_failed بتتنادى كمان من مسار الترجمة اللي جوه التفريغ، ومفيش
        هناك _translate_queue: النداء الأعمى كان بيرمي AttributeError ويوقّع
        التشغيل كله عند أول فشل ترجمة.
        """
        if getattr(self, "_translate_queue", None) is not None:
            self._translate_next()

    def _translate_next(self):
        pending = [entry for entry in self._translate_queue if entry.state == RUNNING]
        if not pending:
            self.busy = False
            self.batch.changed.emit()
            return
        entry = pending[0]
        source = self._subtitle_for(entry)
        if not source:
            entry.state = FAILED
            entry.error = tr("no_subtitle_next")
            self.batch.fileChanged.emit(self.batch.files.index(entry))
            self._translate_next()
            return
        preset = self.batch.preset
        # نفس الجواب اللي البطاقة سألت عنه قبل البدء: المحرك اللي التشغيل
        # بيمشي بيه (اختيار البطاقة، وإلا صفحة الأدوات، وإلا الافتراضي)، مش
        # افتراضي القالب. قبل كده «ترجمة فقط» كانت تاخد preset.engine_name،
        # فالبطاقة تسأل عن Google وتسمح بالبدء والتشغيل يمشي Argos: سؤالين
        # وجوابين على نفس السؤال.
        engine_name = str(self._translate_settings.get("translate_engine") or "")

        def work(ctx):
            def report(*args):
                # translate.py بينادي progress(position, len(pairs), done, total)،
                # ومحركات تانية بتنادي (done, total). الغلاف القديم كان بياخد
                # اتنين بس، فكل ملف في «ترجمة فقط» كان بيفشل بـTypeError قبل ما
                # يترجم سطر واحد.
                done, total = (args[-2], args[-1]) if len(args) >= 2 else (0, 0)
                ctx.progress(done, total)

            translated = self.engine.translate_file(
                source, preset.src, preset.dst, engine_name,
                report, ctx.cancel,
                **self._translate_options())
            return self._merged_translation(translated, source, preset.dst)

        self._runner = self._spawn_runner()
        self._runner.result.connect(lambda value, e=entry: self._translated(e, value))
        self._runner.failed.connect(lambda message, e=entry: self._translate_failed(e, message))
        self._runner.finished.connect(self._on_task_finished)
        self._runner.start(work, on_error=lambda error: self.engine.friendly_error(error))

    def _translate_options(self):
        """اللي بيتبعت لكل ترجمة: القاموس والتصحيحات وجودة القراءة من الإعدادات.

        الترجمة التفاعلية كانت بتبعتهم والشغل بالجملة لأ، فالملف نفسه بيطلع
        مختلف حسب مين بدأ الترجمة.
        """
        options = {}
        try:
            options["glossary"] = self.engine.parse_glossary(self.settings.get("glossary_text"))
        except Exception:
            self.engine.log_exception("parsing the glossary failed")
        try:
            options["corrections"] = self.engine.parse_corrections(
                self.settings.get("corrections_text"))
        except Exception:
            self.engine.log_exception("parsing the corrections failed")
        options["quality"] = bool(self.settings.get("reading_pass"))
        return options

    def _merged_translation(self, translated, source, target):
        """الدمج بياخد المسار لوحده، والنتيجة بترجع بنفس شكلها.

        translate_file بيرجّع (المسار، عدد السطور)، وفروع تانية بترجّع تلاتة.
        تمرير النتيجة كلها للدمج كان بيخلي الدمج يفشل في صمت ويرجّع النتيجة
        زي ما هي، فالسطور المعدّلة كانت بتضيع من غير ما حد يعرف.
        """
        path = translated[0] if isinstance(translated, (tuple, list)) else translated
        merged = path
        try:
            merged = self.engine.merge_kept_edits(path, source, target)
        except Exception:
            self.engine.log_exception("merging the kept edits after a translation failed")
        if not isinstance(translated, (tuple, list)):
            return merged or path
        head = merged if merged and str(merged) != str(path) else path
        rest = list(translated[1:])
        return tuple([head] + rest) if isinstance(translated, tuple) else [head] + rest

    def _subtitle_for(self, entry):
        if entry.srt and os.path.isfile(entry.srt):
            return entry.srt
        base = os.path.splitext(entry.path)[0]
        for ext in (".srt", ".ass", ".vtt"):
            if os.path.isfile(base + ext):
                return base + ext
        return ""

    def _say_merge_report(self):
        """بعد الترجمة: إيه اللي حصل للسطور المعدّلة، في سطر واحد.

        «مفيش حاجة تتحمي» و«الدمج فشل» و«الدمج اترفض» تلات حالات مختلفة،
        وكل واحدة ليها كلمة مختلفة، لأن اللي في إيده الملف لازم يعرف يخاف
        على إيه. السطر بيضاف للنتيجة، مش بيستبدلها: الملف بيتسلّم زي ما هو.
        """
        try:
            report = self.engine.last_merge_report() or {}
        except Exception:
            self.engine.log_exception("reading the merge report failed")
            return
        line = ""
        if report.get("failed"):
            line = tr("merge_failed_line") % (str(report.get("reason") or "").strip() or "-")
        elif report.get("refused"):
            line = tr("merge_refused_line") % (str(report.get("reason") or "").strip() or "-")
        else:
            counts = (int(report.get("kept") or 0), int(report.get("refreshed") or 0),
                      int(report.get("stale") or 0), int(report.get("translated") or 0),
                      int(report.get("unverified") or 0))
            if any(counts):
                line = tr("merge_report_counts") % counts
        if report.get("sidecar") is False:
            line = (line + " " if line else "") + tr("merge_sidecar_line")
        if line:
            self.workspace.lines.status_message(line)

    def _say_translate_report(self):
        """حاجات الترجمة اللي كانت بتتكتب في السجل بس: اسم محمي ضاع، أو فحص ما اشتغلش."""
        getter = getattr(self.engine, "last_translate_report", None)
        if not callable(getter):
            return
        try:
            report = getter() or {}
        except Exception:
            self.engine.log_exception("reading the translation report failed")
            return
        lines = []
        lost = int(report.get("glossary_lost") or 0)
        if lost:
            lines.append(tr("glossary_lost_line") % lost)
        if report.get("qa_failed"):
            lines.append(tr("qa_gate_line") % str(report.get("qa_failed"))[:120])
        if lines:
            self.workspace.lines.status_message(" ".join(lines))

    def _translated(self, entry, value):
        self._say_merge_report()
        self._say_translate_report()
        target = value[0] if isinstance(value, (tuple, list)) else value
        entry.translated = str(target or "")
        entry.srt = entry.translated or entry.srt
        entry.state = DONE
        self.batch.fileChanged.emit(self.batch.files.index(entry))
        if self.batch.current() is entry:
            self.show_file(self.batch.files.index(entry))
        # اللي خلص بيسلّم اللي بعده. من غير السطر ده «ترجمة فقط» كان بيقف عند
        # أول ملف: الصفوف التانية تفضل RUNNING وbusy ما بيتفكّش
        self._advance_translate_queue()

    def _engine_label_for(self, name, short=False):
        """اسم المحرك زي ما هو في القايمة، وإلا الكود اللي جاي زي ما هو.

        short بيشيل الشرح اللي بين قوسين: «Argos (offline)» ← «Argos»، لأن
        المكان اللي بيتكتب فيه (نتيجة مرحلة) مش واسع.
        """
        label = str(name or "")
        try:
            for text, key in self.engine.translate_engines(self.settings):
                if str(key) == label:
                    label = str(text)
                    break
        except Exception:
            self.engine.log_exception("translate_engines failed")
        if short and " (" in label:
            label = label.split(" (", 1)[0]
        return label

    def _translate_engine_label(self):
        """اسم محرك الترجمة كما يراه المستخدم، من المحرك مش من قايمة مكتوبة هنا."""
        name = str(self.settings.get("translate_engine") or "")
        if not name:
            try:
                name = str(self.engine.default_engine())
            except Exception:
                name = ""
        try:
            for label, key in self.engine.translate_engines():
                if str(key) == name:
                    return str(label)
        except Exception:
            self.engine.log_exception("translate_engines failed")
        return name

    def _translate_failed(self, entry, message):
        entry.state = FAILED
        entry.phase = "failed"
        # المحرك بالاسم: الخطأ من غير اسم المحرك مش بيقول للمستخدم يجرّب إيه
        label = self._translate_engine_label()
        entry.error = (tr("translate_failed_engine") % (label, str(message)[:140])
                       if label else str(message)[:160])
        self.batch.fileChanged.emit(self.batch.files.index(entry))
        # فشل ملف ما يوقفش اللي بعده
        self._advance_translate_queue()

    def _on_task_status(self, text):
        entry = self._running_entry()
        if entry is not None and text:
            entry.eta = entry.eta

    def _on_task_result(self, _value):
        self._translate_next()

    def _on_task_failed(self, _message):
        entry = self._running_entry()
        if entry is not None:
            entry.state = FAILED
        self._translate_next()

    def _on_task_finished(self):
        if self._running_entry() is None and self.busy and self.batch.mode == MODE_TRANSLATE:
            self.busy = False
            self._set_controls_busy()
            self._clear_locked_hint()
            self.batch.changed.emit()
        self._maybe_finish_pending_close()

    def _running_entry(self):
        for entry in self.batch.files:
            if entry.state == RUNNING:
                return entry
        return None

    def cancel(self):
        # المزامنة ولا التنزيل مش بيخلّوا busy=True، فكان الإلغاء بيرجع من غير
        # ما يعمل حاجة. الإغلاق بينده `cancel()`، فتنزيل موديل شغّال كان بيفضل
        # شغّال بعد ما النافذة تقفل، ومحدش بيملكه.
        download = self._download_runner
        running_download = download is not None and download.is_running()
        if not (self.busy or self._syncing or running_download):
            return
        if running_download:
            self._download_stop()
        if self._sync_runner is not None and self._sync_runner.is_running():
            self._sync_runner.cancel()
            self.workspace.lines.status_message(tr("sync_cancelled"))
        if self.worker is not None:
            self.worker.cancel()
        # كل عامل بيتعمل بـ_spawn_runner وبيتسجّل في _runners، والإلغاء كان
        # بينادي أربعة منهم بالاسم. العامل اللي مش في الأربعة - تصليح الأدوات
        # اللي بيتعمل بـ_spawn_runner مباشرة - كان بيفضل شغال بعد ما النافذة
        # تقفل، أو بعد ما نسخة تانية تاخد الجلسة: نفس ملفات المخرجات بتتكتب
        # من نسختين. القايمة هي المصدر، مش قايمة أسماء بتتحدّث لما حد يفتكر.
        for runner in list(self._runners):
            if runner.is_running():
                runner.cancel()
        for entry in self.batch.files:
            if entry.state == RUNNING:
                entry.state = WAITING
        self.set_sync_state()
        self.refresh_last_run()
        self.batch.changed.emit()

    # ---------- إشارات الشغل ----------
    def _entry_for(self, path):
        index = self.batch.find(path)
        if index < 0:
            return None, -1
        return self.batch.files[index], index

    def _on_partial(self, video, cues):
        """دفعة سطور من التفريغ: بتظهر في المحرر وهي لسه بتتكتب.

        التخزين في الطابور نفسه (entry.live) مش في الويدجت: الملف اللي مش
        معروض دلوقتي بيكمّل تجميع سطوره، ولما المستخدم يختاره بيلاقيها.
        """
        entry, _index = self._entry_for(video)
        if entry is None:
            return
        live = getattr(entry, "live", None)
        if live is None:
            live = entry.live = []
        for cue in list(cues or []):
            live.append(tuple(cue))
        if self.batch.current() is entry:
            self.lineset.show_live(live)

    def _on_status(self, text):
        entry = self._running_entry()
        if entry is not None:
            entry.eta = entry.eta

    def _on_progress(self, percent, eta, note, indeterminate):
        entry = self._running_entry()
        if entry is None:
            return
        entry.progress = 0 if indeterminate else max(0, min(100, int(percent)))
        try:
            entry.eta = float(eta) if eta else 0.0
        except (TypeError, ValueError):
            entry.eta = 0.0
        index = self.batch.files.index(entry)
        self._progress_index = index
        if not self._progress_emit.isActive():
            self._progress_emit.start()
        if self.batch.current() is entry:
            self.workspace.waveform.set_position(0)

    def _flush_progress(self):
        """آخر حالة اتجمعت بتوصل مرة واحدة. مفيش إسقاط: المؤقّت بيتقرأ من
        الطابور دلوقتي، مش من لحظة أول إشارة."""
        index = self._progress_index
        self._progress_index = None
        if index is None or not (0 <= index < len(self.batch.files)):
            return
        self.batch.fileChanged.emit(index)

    def _flush_progress_now(self):
        """قبل أي حالة نهائية: اللي اتجمع بيتكتب قبل ما الصف يتقفل."""
        if self._progress_emit.isActive():
            self._progress_emit.stop()
        self._flush_progress()

    def _on_file_planned(self, video, answer):
        """خطة الملف على إجابة ffprobe اللي العامل قاسها، مش على تخمين."""
        entry, index = self._entry_for(video)
        if entry is None:
            return
        settings = getattr(self, "_plan_settings", None) or dict(self.settings)
        entry.plan(settings, self.batch.mode, answer)
        if answer is None:
            # ffprobe ما قدرش يقول. مش «فيديو» ومش «صوت»: المراحل اللي
            # بتعتمد على وجود فيديو بتفضل معروضة ومعلمة بكده، والحرق بيقرر
            # بنفسه (المحرك بيمشي على الامتداد) وبيقول اللي حصل.
            note = tr("video_track_unknown")
            for stage_id in (stage_defs.CLEAN_VIDEO, stage_defs.BURN):
                stage = entry.pipeline.get(stage_id)
                if stage is not None:
                    stage.result = note
            self.workspace.lines.status_message(note)
            self.engine.log("Video track unknown: %s" % video)
        self.batch.fileChanged.emit(index)

    def _on_stage_message(self, video, value, rendered):
        """رسالة المحرك الحقيقية بتحرّك مرحلة الملف — مفيش تقدّم مخترع."""
        entry, index = self._entry_for(video)
        if entry is None:
            return
        if entry.stage_message(value, rendered):
            self.batch.fileChanged.emit(index)
            if self.batch.current() is entry:
                self.workspace.refresh_pipeline(entry)

    def _on_file_started(self, index, total, name):
        entry, position = self._entry_for(os.path.join(os.path.dirname(self._queue_paths[index - 1]),
                                                      name)) if self._queue_paths else (None, -1)
        if entry is None:
            for candidate in self.batch.files:
                if candidate.name == name:
                    entry = candidate
                    position = self.batch.files.index(candidate)
                    break
        if entry is None:
            return
        entry.state = RUNNING
        entry.progress = 0
        entry.live = []
        # بداية القياس: المعدل اللي التقدير هيتحسب منه بيتقاس من تشغيل حقيقي
        self._file_started_at = time.time()
        self.batch.fileChanged.emit(position)
        self.batch.changed.emit()
        self.show_file(position)
        # المحرر بيفضى مع بداية الملف: سطور الملف اللي قبله مش سطوره
        if self.batch.current() is entry:
            self.lineset.show_live([])


    # ---------- مفاتيح المشغّل: J/K/L/I/O ----------
    RATES = (1.0, 2.0, 4.0)
    BACK_STEPS = (1.0, 2.0, 4.0)

    def _bind_player_keys(self):
        """J/K/L/I/O زي أي برنامج فيديو، ومكتوبة في تلميح الأزرار."""
        keys = ((QtCore.Qt.Key_L, self._play_forward),
                (QtCore.Qt.Key_J, self._play_back),
                (QtCore.Qt.Key_K, self._pause_playback),
                (QtCore.Qt.Key_I, lambda: self._mark_boundary("start")),
                (QtCore.Qt.Key_O, lambda: self._mark_boundary("end")))
        for key, slot in keys:
            shortcut = QtGui.QShortcut(QtGui.QKeySequence(key), self)
            shortcut.setContext(QtCore.Qt.ShortcutContext.WindowShortcut)
            shortcut.activated.connect(slot)

    def _typing(self):
        """المفاتيح ما تشتغلش وانت بتكتب في خانة نص."""
        widget = QtWidgets.QApplication.focusWidget()
        return isinstance(widget, (QtWidgets.QLineEdit, QtWidgets.QTextEdit,
                                   QtWidgets.QPlainTextEdit, QtWidgets.QAbstractSpinBox,
                                   QtWidgets.QComboBox))

    def _surface(self):
        try:
            return self.workspace.player.surface
        except Exception:
            return None

    def _play_forward(self):
        if self._typing():
            return
        surface = self._surface()
        if surface is None:
            return
        if not surface.is_playing():
            self._rate_index = 0
            surface.set_rate(self.RATES[0])
            surface.play()
            return
        self._rate_index = (self._rate_index + 1) % len(self.RATES)
        surface.set_rate(self.RATES[self._rate_index])

    def _play_back(self):
        """خطوة لورا بالـseek. المشغّل مابيشغّلش لورا، فده مش تشغيل عكسي."""
        if self._typing():
            return
        surface = self._surface()
        if surface is None:
            return
        surface.pause()
        step = self.BACK_STEPS[self._back_index]
        self._back_index = (self._back_index + 1) % len(self.BACK_STEPS)
        surface.seek(max(0.0, surface.position_ms() / 1000.0 - step))

    def _pause_playback(self):
        if self._typing():
            return
        surface = self._surface()
        if surface is not None:
            surface.pause()

    def _mark_boundary(self, which):
        """I بتحط بداية السطر المختار، O نهايته، من مكان المشغّل."""
        if self._typing():
            return
        surface = self._surface()
        if surface is None:
            return
        index = self.lineset.selected
        if self.lineset.set_boundary(index, which, surface.position_ms() / 1000.0):
            self.workspace.lines.select_source(index)

    def _on_file_done(self, video, srt, txt, rows, info=None):
        self._flush_progress_now()
        self._record_measured_rate(video)
        entry, index = self._entry_for(video)
        if entry is None:
            return
        entry.srt = srt
        entry.txt = txt
        entry.rows = int(rows or 0)
        entry.live = []
        entry.progress = 100
        entry.eta = 0.0
        info = dict(info or {})
        auto = info.get("auto") or {}
        if auto.get("translated"):
            entry.translated = auto["translated"]
        low = 0
        # ملف من غير كلام بييجي بـsrt فاضي: قرايته بترمي FileNotFoundError على
        # مسار فاضي، وكانت بتتسجل في السجل كأن فيه عطل والتشغيل يكمل «تم».
        if srt:
            try:
                lines = load_lines(srt)
                low = sum(1 for line in lines if line.low)
            except Exception:
                self.engine.log_exception("counting low confidence lines failed")
        entry.low = low
        # حالة المحرك هي الأصل: "تم" بتحصل لو مفيش سبب للمراجعة من المحرك ولا منا
        entry.phase = str(info.get("state") or "")
        entry.tail = dict(info.get("tail") or {})
        needs_eye = bool(low) or entry.phase in ("done_check_tail",)
        if entry.phase == filestate.NO_SPEECH:
            # مفيش كلام في الملف: ده مش «تم» ومش فشل. المحرك قالها بالظبط،
            # والصف بيقولها زي ما هي بدل ما يحسبها من عدّاد فضل صفر.
            entry.state = filestate.NO_SPEECH
        else:
            entry.state = REVIEW if needs_eye else DONE
        self._finish_pipeline(entry, srt=srt, txt=txt, info=info, lines=int(rows or 0))
        # المدة هنا بتيجي من القياس اللي بيشتغل على خيط تاني (_measure_added)،
        # مش من ffprobe على خيط الواجهة: ده slot بيتنادى من إشارة العامل لما
        # الملف يخلص. لو القياس فشل، المدة تفضل 0.0 يعني «مش معروفة»، والسطر
        # بيقول كده بدل ما الشاشة تتجمّد عشان رقم تخميني.
        # الحرق التلقائي كان بيسيب أثر ناقص: مفيش entry.burned، ولا فحص تسليم،
        # ولا ذاكرة آخر تشغيل — يعني نفس الفتحة اللي شيلناها من الحرق اليدوي.
        burned = str(auto.get("burned") or "")
        if burned:
            entry.burned = burned
            try:
                entry.outputs = self.engine.outputs_for(entry.path, srt or entry.srt,
                                                        txt or entry.txt,
                                                        info.get("extras") or (), burned)
            except Exception:
                self.engine.log_exception("collecting the outputs failed")
            self._remember_last_run()
            report = self._delivery_check(entry, burned)
            verdict = _delivery_ready(report)
            if verdict is False:
                # فحص التسليم اللي ما عدّاش ما بيسيبش الصف «تم»
                entry.state = REVIEW
            elif verdict is None:
                # الفحص نفسه ما اشتغلش: الملف ما ينفعش يبقى «تم» على كلام
                # ما اتقالش. نفس حالة الحرق اليدوي لما الفحص ما يقدرش يتأكد.
                entry.phase = "delivery_unverified"
                entry.state = REVIEW
                entry.error = tr("delivery_check_could_not_run")
        self.batch.fileChanged.emit(index)
        self.batch.changed.emit()
        watched_state = entry.state
        if watched_state == DONE and not (srt or entry.srt) and not int(rows or 0):
            # مفيش كلام في الملف: ده مش فشل ومش «تم»، وده اللي السجل بيقوله
            watched_state = "no_speech"
        self._record_watched(entry, watched_state, "", entry.error or "", srt or entry.srt)
        if self.batch.current() is entry:
            self.show_file(index)

    def _record_measured_rate(self, video):
        """معدل التشغيل المقاس: ثواني صوت لكل ثانية شغل، للإعدادات دي.

        التقدير كان رقم مكتوب بالإيد (١٫٢٥ ساعة لكل ساعة)، والقياس على تشغيل
        حقيقي قال إنه بعيد بأضعاف. الرقم بيتحسب من ملف خلص فعلًا (الطول اللي
        اتقاس ÷ الوقت اللي أخده)، وبيتكتب مع الإعدادات، فالتقدير الجاي على نفس
        المحرك والموديل والجهاز منه.
        """
        started = self._file_started_at
        self._file_started_at = None
        if not started:
            return
        entry, _index = self._entry_for(video)
        audio = float(getattr(entry, "duration", 0.0) or 0.0)
        wall = time.time() - float(started)
        if audio <= 0 or wall <= 0:
            return
        if self.batch.record_rate(audio, wall):
            # لو الإعدادات مرفوض كتابتها (الملف مالوش علامة قراءة في التشغيل
            # ده) المعدل بيفضل في الذاكرة ويخدم باقي التشغيل، ومفيش وعد
            # بالحفظ في أي مكان في الواجهة.
            try:
                self.engine.save_settings(self.batch.settings)
            except Exception:
                self.engine.log_exception("saving the measured rate failed")

    def _record_watched(self, entry, state, reason, detail, output):
        """نتيجة الملف اللي جاي من المتابعة ترجع لسجلها هي، مش لأي ملف تاني."""
        if getattr(self, "_watched_path", None) != entry.path:
            return
        self._watched_path = None
        host = getattr(self, "watch_host", None)
        if host is not None:
            host.watchedOutcome.emit(entry.path, state, reason, detail, output or "")

    def _remember_last_run(self):
        """ذاكرة آخر تشغيل: نفس اللي الحرق اليدوي بيعمله، عشان الزر يفضل صح."""
        try:
            burned = [item.burned for item in self.batch.files if item.burned]
            self.engine.save_last_run(burned)
        except Exception:
            self.engine.log_exception("saving the last run failed")
        self.refresh_last_run()

    def _finish_pipeline(self, entry, srt="", txt="", info=None, lines=0):
        """بعد ما الملف يخلص: نصوص المراحل من اللي حصل فعلًا + قايمة المخارج."""
        pipeline = entry.pipeline
        info = dict(info or {})
        auto = info.get("auto") or {}
        notes = list(auto.get("notes") or [])
        done = pipeline.get(stage_defs.TRANSCRIBE)
        if done is not None and lines:
            done.result = tr("stage_result_lines") % int(lines)
        translated = pipeline.get(stage_defs.TRANSLATE)
        if translated is not None:
            if auto.get("translated"):
                # المحرك اللي ترجم فعلًا بيبان في صف الترجمة، مش في السجل بس:
                # «تلقائي» بيختار، واللي اختار مش بالضرورة اللي المستخدم شافه.
                # «auto» سلسلة مش محرك: لو السلسلة ما قالتش مين اللي ترجم
                # فعلًا، الصف بيقول «جاهز» بدل ما يكتب auto كأنه هو اللي ترجم.
                ran = str(auto.get("engine") or "")
                named = bool(ran) and ran.lower() != "auto"
                translated.result = (tr("stage_result_ready_engine") % self._engine_label_for(ran, short=True)
                                     if named else tr("stage_result_ready"))
            elif auto.get("already_in"):
                # الترجمة مش محتاجة: الملف أصلًا باللغة المطلوبة. الصف بيقول
                # السبب بدل شرطة ساكتة زي ما كان.
                translated.state = stage_defs.SKIPPED
                translated.result = tr("stage_result_already") % language_name(auto["already_in"])
            elif "model" in notes or "translate" in notes:
                translated.state = stage_defs.SKIPPED
                translated.result = tr("stage_result_skipped")
        burned = pipeline.get(stage_defs.BURN)
        if burned is not None and auto.get("burned"):
            burned.result = tr("stage_result_ready")
        separated = pipeline.get(stage_defs.SEPARATE)
        if separated is not None:
            vocals = [item for item in getattr(entry, "outputs", []) if item["kind"] == "vocals"]
            if vocals:
                separated.result = tr("stage_result_separated") % ("vocals.wav", "music.wav")
        pipeline.finish_all()
        try:
            entry.outputs = self.engine.outputs_for(entry.path, srt or entry.srt, txt or entry.txt,
                                                    info.get("extras") or (), auto.get("burned") or "")
        except Exception:
            self.engine.log_exception("collecting the outputs failed")
            entry.outputs = []

    def _on_file_failed(self, video, message, info=None):
        entry, index = self._entry_for(video)
        if entry is None:
            return
        entry.state = FAILED
        entry.error = str(message)[:160]
        # التفريغ ممكن يقع بعد ما يكون كتب ترجمة جزئية: المحرك بيقولها في التفاصيل
        partial = dict(info or {}).get("partial_srt")
        if partial:
            entry.srt = partial
        running = entry.pipeline.running_id() or stage_defs.TRANSCRIBE
        # محرك ما اشتغلش: المرحلة تقول كده. اسم المحرك المطلوب مكانه رسالة
        # الصف (وفيها إنه هو اللي اتختار)، مش المرحلة، لأن المرحلة بتحكي اللي
        # حصل فعلًا.
        if dict(info or {}).get("engine_stopped"):
            self._engine_stopped = True
        reason = (tr("stage_result_no_engine")
                  if dict(info or {}).get("engine_stopped") else str(message)[:80])
        entry.pipeline.fail(running, reason)
        entry.pipeline.finish_all(failed=True)
        entry.progress = 0
        self.batch.fileChanged.emit(index)
        self.batch.changed.emit()
        self._record_watched(entry, FAILED, "", str(message)[:160], entry.srt or "")

    def _on_paused(self, done, total, next_name):
        self._paused_at = (done, total)

    def _on_all_done(self, cancelled, failures, successes):
        self._flush_progress_now()
        self.busy = False
        self._maybe_finish_pending_close()
        # الوقفة المؤقتة مش «تم»: الملف اللي ما اشتغلش بيفضل مستني، وإلا
        # كان هيتخطى في المرة الجاية على إنه خلص وهو ما اتعملش.
        paused = self._paused_at is not None
        # وقفة بسبب محرك مش قادر يشتغل: الملفات اللي ما اشتغلتش تفضل مستنية،
        # ومش «تم». السبب بيتقال تحت في سطر الدفعة، مش بس في صف الملف.
        stopped = bool(getattr(self, "_engine_stopped", False))
        self._engine_stopped = False
        for entry in self.batch.files:
            if entry.state == RUNNING:
                entry.state = WAITING if (cancelled or paused or stopped) else DONE
        self.batch.changed.emit()
        self.workspace.refresh_counts()
        # الزراير ترجع لحالتها: البدء يقف لو كله خلص، والوقفة تختفي
        self._set_controls_busy()
        # نهاية الدفعة بتتحكي: كلها فشلت، ولا فيه فشل مع نجاح. الرسالة
        # بتسمّي أول فشل وسببه، لأن «خلص» لوحدها بتوهم إن الملفات طلعت.
        self._say_batch_outcome(cancelled, failures, successes)
        if self._paused_at:
            done, total = self._paused_at
            self._paused_at = None
            self.workspace.lines.status_message(tr("paused_after") % (done, total))

    def _say_batch_outcome(self, cancelled, failures, successes):
        if cancelled:
            return
        failed = [entry for entry in self.batch.files if entry.state == FAILED]
        if not failed:
            return
        first = failed[0]
        name = os.path.basename(first.path)
        reason = str(first.error or "").strip().splitlines()[0] if first.error else ""
        if reason:
            said = tr("counts_first_failure") % (name, reason)
        else:
            said = tr("counts_first_failure_bare") % name
        if not successes and len(failed) == len(self.batch.files):
            said = tr("all_failed") + "\n" + said
        self.workspace.lines.status_message(said)

    def _cleanup_thread(self, thread, worker_):
        try:
            worker_.deleteLater()
        except RuntimeError:
            pass
        release_thread(thread)
        if self.thread is thread:
            self.worker = None
            self.thread = None
        self._maybe_finish_pending_close()

    def wait_for_thread(self, timeout_ms=8000):
        thread = self.thread
        if thread is None:
            return True
        finished = thread.wait(timeout_ms)
        QtCore.QCoreApplication.processEvents()
        return bool(finished)

    # ---------- التصدير ----------
    def export(self, kinds):
        kinds = list(kinds or [])
        if not kinds:
            return
        self.lineset.flush()
        entry = self.batch.current()
        if entry is None or not self.lineset.path:
            # التصدير من غير ملف: نقولها بدل ما الزرار يبان إنه ما عملش حاجة
            self.workspace.lines.status_message(tr("editor_no_file"))
            return
        if "srt" in kinds:
            self._export_srt(entry)
        for kind in ("vtt", "txt", "docx", "ass", "ssa", "pdf"):
            if kind in kinds:
                self._export_as(kind)
        if "mp4" in kinds:
            self.burn_mp4(entry)

    def _export_srt(self, entry):
        try:
            folder = self.batch.preset.out_dir or self.engine.output_dir()
            target = os.path.join(folder,
                                  self.batch.preset.output_name(entry.path) + ".srt")
            rows = [[line.start, line.end, line.text] for line in self.lineset.lines]
            if not rows:
                return
            # الفولدر والتسمية الاتنين بيتكتبوا بإيد المستخدم، فممكن يجتمعوا على
            # ملف الترجمة اللي الشباك قاري منه: التصدير ساعتها بيمسح الملف
            # الأصلي بسطور الشباك، ومفيش نسخة تانية منه. بنرفض ونقول للمستخدم،
            # مش بنكتب جنبه باسم تاني هو ما اختاروش.
            try:
                export_destination.check(self.lineset.path, target)
                export_destination.check_folder(target, folder)
            except (export_destination.SourceIsTheDestination,
                    export_destination.OutsideTheFolder) as refused:
                self._say_export_refused(refused)
                return
            os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
            self.engine.save_subs(target, rows)
            # التصدير ده هو اللي بيتحرق بعدين، فلازم ياخد الحجب معاه من
            # مستند المحرر: من غير كده السطر المحجوب بيطلع للنار بنص المصدر.
            self.lineset.write_document(target, rows)
            entry.srt = target
        except Exception:
            self.engine.log_exception("exporting the srt failed")

    def _say_export_refused(self, refused):
        """الرفض بيوصل للمستخدم: نافذة بتقوله الملف اللي اتحمي، وسطر في الشريط."""
        if isinstance(refused, export_destination.OutsideTheFolder):
            message = tr("export_outside_the_folder") % refused.resolved
        else:
            message = tr("export_is_the_source") % refused.resolved
        self.workspace.lines.status_message(message)
        QtWidgets.QMessageBox.information(self, UI_NAME, message)

    def _export_as(self, kind):
        # المسار بيتقرأ هنا، على خيط الواجهة، قبل ما الخيط يبدأ. قرايته جوه
        # `work` كانت بتقرا الملف اللي المستخدم فتحه بعد ما داس تصدير: تصدير
        # vtt وفيه ملف تاني اتفتح كان بيطلّع نسخة من التاني باسم الأول.
        path = self.lineset.path

        def work(_ctx):
            return self.engine.export_subs(path, kind)

        runner = self._spawn_runner()
        # المستخدم لازم يعرف إن التصدير خلص أو فشل: مش سطر في السجل بس
        runner.result.connect(lambda _value: self.workspace.lines.status_message(
            tr("exported") % str(kind).upper()))
        runner.failed.connect(lambda message: self.workspace.lines.status_message(
            tr("export_failed") % self.engine.friendly_error(message)))
        runner.start(work, on_error=lambda error: self.engine.friendly_error(error))

    def check_quality(self):
        """نفس فحص الجودة اللي كان في المحرر القديم: بيعدّ المشاكل ويقولها."""
        rows = [[line.start, line.end, line.text] for line in self.lineset.lines]
        if not rows:
            return False
        try:
            counts = self.engine.check_rows(rows)
        except Exception:
            self.engine.log_exception("checking the lines failed")
            return False
        total = sum(value for key, value in counts.items() if key != "lines")
        if not total:
            self.workspace.lines.status_message(tr("editor_check_ok"))
            return True
        parts = []
        for kind, text in (("too_long", tr("editor_issue_long")), ("too_fast", tr("editor_issue_fast")),
                           ("too_short", tr("editor_issue_short")), ("overlap", tr("editor_issue_overlap")),
                           ("backwards", tr("editor_issue_backwards"))):
            if counts.get(kind):
                parts.append(text % counts[kind])
        self.workspace.lines.status_message(tr("editor_check_result") % ", ".join(parts))
        return True

    def recheck_last_burn(self):
        """بيفحص آخر ملف محروق تاني بنفس فحص التسليم، ويوري النتيجة."""
        entry = None
        for item in self.batch.files:
            if item.burned:
                entry = item
        if entry is None:
            self.workspace.lines.status_message(tr("recheck_none"))
            return False
        report = self._delivery_check(entry, entry.burned)
        self.workspace.refresh_pipeline(entry)
        index = self.batch.files.index(entry)
        self.batch.fileChanged.emit(index)
        return report is not None

    def open_in_subtitle_edit(self):
        entry = self.batch.current()
        target = (entry.srt if entry is not None and entry.srt else self.lineset.path)
        if not target:
            return False
        try:
            return bool(self.engine.open_in_subtitle_edit(target))
        except Exception:
            self.engine.log_exception("opening Subtitle Edit failed")
            return False

    def download_translation_models(self, pairs, dialog=None):
        """حزم الترجمة الناقصة: بتنزّل بالحجم المعروف، وبعدها الحالة المقفولة تتفتح."""
        pairs = [str(pair) for pair in (pairs or []) if pair]
        if not pairs or self.busy:
            return False

        bytes_read = self._download_bytes_signals().read

        def work(ctx):
            for pair in pairs:
                def progress(read, total, pair=pair):
                    percent = int(read * 100 / total) if total else 0
                    ctx.progress(percent)
                    ctx.status(tr("downloading") % (pair, percent))
                    # إشارة، مش نداء: الإشارة بتوصل للواجهة في خيطها
                    bytes_read.emit(str(pair), int(read or 0), int(total or 0))
                self.engine.install_model(pair, progress, ctx.cancel)
            return pairs

        self.busy = True
        self._set_controls_busy()
        runner = self._spawn_runner()
        self._download_start(pairs, runner)
        runner.result.connect(lambda _pairs: self._models_ready(dialog))
        runner.failed.connect(lambda message: self._download_failed(message))
        runner.cancelled.connect(self._download_stopped)
        runner.finished.connect(self._download_finished)
        runner.start(work, on_error=lambda error: self.engine.download_reason(error))
        return True

    # ---------- نافذة التنزيل ----------
    def _download_window_or_make(self):
        window = self._download_window
        if window is None:
            window = DownloadWindow(self)
            window.stopRequested.connect(self._download_stop)
            window.changeRequested.connect(self._download_change)
            self._download_window = window
        return window

    def _download_bytes_signals(self):
        """الإشارة اللي البايتات بترجع بيها، مرة واحدة للكل."""
        signals = getattr(self, "_download_bytes", None)
        if signals is None:
            signals = _DownloadBytes(self)
            signals.read.connect(self._download_progress)
            self._download_bytes = signals
        return signals

    def _download_start(self, pairs, runner):
        """النافذة بتفتح على المسار والحجم قبل أول بايت، مش بعد ما يخلص."""
        window = self._download_window_or_make()
        self._download_runner = runner
        self._download_pair = None
        total = 0
        try:
            total = int(self.engine.translate_model_mb(pairs)) * 1024 * 1024
        except Exception:
            total = 0
        # اسم الحزمة بيتعرض من أول لحظة لو الحزمة واحدة؛ مع أكتر من واحدة
        # النافذة بتسمّي كل حزمة أول ما تبدأ.
        window.begin(self._download_target(), total=total,
                     already=self._download_already(pairs),
                     package=pairs[0] if len(pairs) == 1 else "")

    def _download_target(self):
        """المسار اللي الحزم بتتنزّل فيه، للعنوان «بيتنزّل في» في النافذة.

        اسم الحزمة مش مسار: العنوان بيوعد بمكان، والقيمة لازم تقول المكان.
        """
        getter = getattr(self.engine, "models_dir", None)
        try:
            return str(getter()) if getter is not None else ""
        except Exception:
            return ""

    def _download_already(self, pairs):
        """اللي نزل قبل كده من الحزمة دي: بيفتح النافذة على «بيكمّل من».

        للزوج الواحد بس. عدّاد التقدّم اللي جاي من المحرك لكل زوج لوحده، فمع
        أكتر من زوج بداية العدّاد بمجموعهم بتخليه ينط لورا أول ما أول زوج
        يبعت أول رقم.
        """
        state = getattr(self.engine, "model_download_state", None)
        if state is None or len(pairs) != 1:
            return 0
        already = 0
        for pair in pairs:
            try:
                already += int(state(pair).get("bytes") or 0)
            except Exception:
                pass
        return already

    def _download_progress(self, pair, read, total):
        window = self._download_window
        if window is None:
            return
        # حزمة جديدة: العدّاد بيرجع من صفر معاها، عشان الشريط والعدّاد يبقوا
        # عن نفس الحزمة اللي بتتنزّل دلوقتي.
        if pair != self._download_pair:
            self._download_pair = pair
            window.begin_package(pair, total)
        window.progress(read, total)

    def _download_stop(self):
        runner = self._download_runner
        if runner is not None:
            runner.cancel()

    def _download_stopped(self):
        window = self._download_window
        if window is not None:
            window.stopped()
        self.workspace.lines.status_message(tr("download_stopped"))

    def _download_failed(self, message):
        reason = str(self.engine.download_reason(message))
        window = self._download_window
        if window is not None:
            window.finish(reason)
        self.workspace.lines.status_message(reason)

    def _download_change(self):
        window = self._download_window
        if window is not None:
            window.hide()
        self.open_preflight()

    def _models_ready(self, dialog=None):
        self.workspace.lines.status_message(tr("download_model_done"))
        if dialog is not None and getattr(dialog, "preset_card", None) is not None:
            try:
                dialog.preset_card.refresh_download()
            except Exception:
                pass

    def _download_finished(self):
        window = self._download_window
        # الوقفة والفشل بيكتبوا النص الحقيقي؛ finish() هنا كان بيمسحه
        # ويقول «الموديل جاهز» على تنزيل وقف نصه. والشرط على isVisible كان
        # بيسيب نافذة مقفولة على حالة «الشغل مكمل» بعد ما التنزيل خلص.
        if window is not None and not window.is_terminal():
            window.finish()
        self._download_runner = None
        self.busy = False
        self.set_sync_state()
        self.refresh_last_run()

    def tidy_lines(self):
        """«رتّب السطور» بيغيّر أكتر من الترتيب، فبيعلن اللي هيتغيّر ويستأذن قبل التنفيذ."""
        rows = [[line.start, line.end, line.text] for line in self.lineset.lines]
        if not rows:
            return False
        try:
            plan = self.engine.tidy_plan(rows)
        except Exception:
            self.engine.log_exception("planning the tidy failed")
            return False
        if not plan.get("changed"):
            self.workspace.lines.status_message(tr("editor_tidy_none"))
            return False
        if not self._confirm_tidy(plan):
            self.workspace.lines.status_message(tr("editor_tidy_kept"))
            return False
        done = self.lineset.tidy()
        if done:
            self.workspace.refresh_counts()
            self.workspace.lines.status_message(tr("editor_tidied") % done)
        return bool(done)

    def _confirm_tidy(self, plan):
        """حوار التأكيد: بيقول بالظبط كام سطر هيتحول لكام وكام توقيت هيتغير."""
        if plan.get("merged") or plan.get("split") or plan.get("retimed"):
            question = tr("editor_tidy_plan") % (plan.get("before", len(self.lineset)),
                                                 plan.get("after", len(self.lineset)),
                                                 plan.get("retimed", 0))
        else:
            question = tr("editor_tidy_sort_only") % plan.get("before", len(self.lineset))
        answer = QtWidgets.QMessageBox.question(self, tr("editor_tidy"), question)
        return answer == QtWidgets.QMessageBox.Yes

    def _open_output_if_asked(self):
        """«افتح مجلد الإخراج لما يخلص»: الإعداد اللي المستخدم شايفه في الإعدادات.

        بيتنفّذ مرة واحدة في آخر التشغيل (بعد آخر فيديو)، مش مع كل ملف، وإلا
        كان فتح نفس المجلد عشر مرات.
        """
        if not self.settings.get("open_output_after"):
            return False
        if any(entry.state in (RUNNING, WAITING) for entry in self.batch.files):
            return False
        try:
            self.engine.open_folder(self.engine.output_dir())
            return True
        except Exception:
            self.engine.log_exception("opening the output folder failed")
            return False

    def burned_on_disk(self):
        """الفيديوهات المحروقة اللي لسه على الجهاز: ذاكرة آخر تشغيل + الطابور.

        الذاكرة لوحدها مش كفاية. الطابور بيرجع بعد ما البرنامج يتقفل وفيه
        صفوف محروقة، وذاكرة آخر تشغيل ممكن تكون اتفضّت (تشغيل جديد بيمسحها
        الأول) أو الملف اتشال. ساعتها الزرار كان بيفضل مقفول والملف المحروق
        قدام المستخدم في الطابور - «معطل رغم وجوده» بالحرف.
        """
        items = []
        try:
            items.extend(str(path) for path in (self.engine.last_run() or []) if path)
        except Exception:
            self.engine.log_exception("last_run failed")
        for entry in self.batch.files:
            path = str(getattr(entry, "burned", "") or "")
            if not path or path in items:
                continue
            if os.path.exists(path):
                items.append(path)
        return items

    def last_run_action(self):
        """("open", ملف) أو ("folder", None) أو ("none", None) من اللي على الجهاز."""
        items = self.burned_on_disk()
        try:
            return self.engine.last_run_action(items)
        except Exception:
            self.engine.log_exception("last_run_action failed")
            return ("none", None)

    def refresh_last_run(self):
        """زر آخر تشغيل: بيبان لما يكون فيه فيديو محروق، ومقفول طول ما فيه شغل."""
        kind, _target = self.last_run_action()
        reason = ""
        if kind == "none":
            reason = tr("why_last_run_disabled")
        elif self.busy:
            reason = tr("why_last_run_busy")
        self.workspace.export_bar.set_last_run(kind, kind != "none" and not self.busy, reason)

    def open_last_run(self):
        """واحد: بيفتح الفيديو نفسه. أكتر: بيفتح فولدر الإخراج زي ما كان.

        الفولدر مش بيتغيّر هنا: الزرار ده بيفتح نفس الفولدر اللي الحرق بيكتب
        فيه، وقرار «فولدر مين» مالوش علاقة بعيب المدخل ده.
        """
        kind, target = self.last_run_action()
        if kind == "open":
            self.engine.reveal(target)
        elif kind == "folder":
            self.engine.open_folder(self.engine.output_dir())

    def set_export_formats(self):
        """PDF محتاج مكتبة زيادة: لو مش مسطّبة الشيب بيتقفل والسبب يبان."""
        try:
            available = bool(self.engine.pdf_available())
        except Exception:
            available = False
        self.workspace.export_bar.set_format_available(
            "pdf", available, "" if available else tr("pdf_missing"))

    def _set_controls_busy(self):
        """كل الأزرار اللي ما ينفعش تشتغل وسط مهمة: مزامنة، آخر حرق، وصلّح الناقص."""
        self._show_stop(self.busy or self._syncing)
        self.set_sync_state()
        self.refresh_last_run()
        try:
            self.workspace.tools.set_job_busy(self.busy)
        except Exception:
            pass
        try:
            self.workspace.queue.set_busy(self.busy)
        except Exception:
            pass

    def set_sync_state(self):
        """زرار المزامنة بيتقفل من غير ffsubsync، وكمان طول ما فيه شغل شغال."""
        try:
            available = bool(self.engine.sync_available())
            reason = "" if available else str(self.engine.sync_reason())
        except Exception:
            available, reason = False, ""
        # أثناء أي مهمة أو إلغاء: مفيش مزامنة، عشان ما نغيّرش الملف تحت شغل شغال
        if available and (self.busy or self._syncing):
            available, reason = False, tr("editor_sync_busy")
        self.workspace.lines.set_sync_available(available, reason)

    def save_subtitles_as(self):
        """حفظ باسم: مسار جديد للمستخدم، والملف اللي اتفتح منه ما بيتغيّرش."""
        if not self.lineset.lines:
            self.workspace.lines.status_message(tr("editor_select_first"))
            return False
        current = self.lineset.path or ""
        target, _filter = QtWidgets.QFileDialog.getSaveFileName(
            self, tr("editor_save_as"), current, "SubRip (*.srt);;All files (*)")
        if not target:
            return False
        if not target.lower().endswith(".srt"):
            target += ".srt"
        done = self.lineset.save_as(target)
        if done:
            self.workspace.lines.status_message(tr("editor_saved_as_srt") % os.path.basename(target))
            self.workspace.refresh_counts()
        return done

    def sync_with_video(self):
        """زامن الترجمة المعروضة مع صوت الفيديو، وافتح الناتج في المحرر."""
        entry = self.batch.current()
        if entry is None or not self.lineset.path:
            return False
        reason = ""
        try:
            reason = "" if self.engine.sync_available() else str(self.engine.sync_reason())
        except Exception:
            reason = ""
        if reason:
            self.workspace.lines.status_message(reason)
            return False
        if self.busy or self._syncing:
            self.workspace.lines.status_message(tr("editor_sync_busy"))
            return False
        video, srt = self._entry_video(entry), self.lineset.path
        if not video:
            video = self.attach_video(entry)
            if not video:
                return False
        # التعديلات اللي لسه في المهلة تتحفظ الأول: ffsubsync بيقرا الملف من
        # القرص، فلو سبناها كان هيزامن نسخة قديمة
        try:
            self.lineset.flush()
        except Exception:
            self.engine.log_exception("saving the edits before the sync failed")
        protected = sorted(self.lineset.protected_indexes)
        self.workspace.lines.status_message(tr("editor_syncing"))
        self._syncing = True
        self.set_sync_state()

        def work(ctx):
            return self.engine.sync_with_video(srt, video, on_status=ctx.status,
                                               cancel=ctx.cancel)

        runner = self._spawn_runner()
        self._sync_runner = runner
        self._show_stop(True)
        runner.result.connect(lambda target: self._synced(target, protected))
        runner.failed.connect(lambda message: self.workspace.lines.status_message(
            tr("editor_sync_failed") % self.engine.friendly_error(message)))
        runner.finished.connect(self._sync_finished)
        runner.start(work, on_error=lambda error: self.engine.friendly_error(error))
        return True

    def _sync_finished(self):
        self._syncing = False
        self._sync_runner = None
        self._show_stop(False)
        self.set_sync_state()
        self._maybe_finish_pending_close()

    def _show_stop(self, running):
        """زرار الإيقاف بيبان طول ما فيه شغل، أكان دفعة ولا حرق ولا مزامنة."""
        try:
            self.workspace.export_bar.set_running(bool(running) or self.busy)
        except Exception:
            pass

    def _synced(self, target, protected=()):
        if not target:
            return
        self.lineset.load(target)
        # الحرق والتصدير بياخدوا مسار الـ entry، فلازم يتحوّل هو كمان للملف
        # المتزامن، وإلا هما قعدوا على الملف القديم
        entry = self.batch.current()
        if entry is not None:
            entry.srt = str(target)
        # الأقفال بتاعة الملف القديم: الملف المتزامن مالوش sidecar، فبنشيل
        # الأقفال معانا ونكتبها للمسار الجديد
        missing = [index for index in protected if not self.lineset.is_protected(index)]
        if missing:
            try:
                self.lineset.toggle_protection(missing)
            except Exception:
                self.engine.log_exception("carrying the locks to the synced file failed")
        self.workspace.refresh_counts()
        self.workspace.lines.status_message(tr("editor_synced") % os.path.basename(str(target)))

    def _preview_burn_style(self):
        """نفس الستايل اللي الحرق هيستخدمه، من بانل الحرق اللي على الشاشة."""
        style = self.workspace.burn_panel.style()
        family = style["family"] or self.engine.font_for_srt(self.lineset.path or "")
        return {"style": self.engine.burn_style(style["font_size"], style["color_label"],
                                                style["position"], style["outline"], family),
                "top": str(style["position"]).lower() == "top"}

    def _entry_video(self, entry):
        """فيديو الملف: من الطابور، أو اللي المستخدم ربطه بترجمة لوحدها."""
        if entry is None:
            return ""
        return str(entry.path or getattr(entry, "video", "") or "")

    def attach_video(self, entry):
        """ترجمة لوحدها محتاجة فيديو للحرق أو المزامنة: المستخدم بيختاره هنا."""
        if entry is None:
            return ""
        current = str(getattr(entry, "video", "") or "")
        patterns = " ".join("*%s" % ext for ext in self.engine.INPUT_EXTS)
        target, _filter = QtWidgets.QFileDialog.getOpenFileName(
            self, tr("editor_sync_pick"), current,
            "%s (%s)" % (tr("editor_sync_video"), patterns))
        if not target:
            return ""
        entry.video = target
        self.batch.changed.emit()
        return target

    def burn_mp4(self, entry, preview=False):
        if entry is None:
            return False
        if not self._entry_video(entry):
            # ترجمة من غير فيديو: بنسأل عن الفيديو بدل ما نرفض بصمت
            if not self.attach_video(entry):
                return False
        if not self.lineset.path:
            # مفيش ترجمة مفتوحة: نقولها بدل ما الزرار يبان إنه ما عملش حاجة
            self.workspace.lines.status_message(tr("burn_no_srt"))
            return False
        style = self.workspace.burn_panel.style()
        burn_style = self.engine.burn_style(style["font_size"], style["color_label"],
                                            style["position"], style["outline"],
                                            style["family"] or self.engine.font_for_srt(self.lineset.path))
        top = str(style["position"]).lower() == "top"
        video, srt = self._entry_video(entry), self.lineset.path

        def work(ctx):
            job = self.engine.new_job()
            job["cancel"] = ctx.cancel
            if preview:
                return self.engine.preview_burn(video, srt, job, ctx.status, burn_style, top)
            return self.engine.burn(video, srt, job, ctx.status, burn_style, top)

        # الشغل الواحد بس: مفيش حرق تاني ولا دفعة جديدة وهو شغال،
        # وإلا cancel() كانت بترجع فورًا لأن busy ما اتظبطش
        if self.busy or (self._burn_runner is not None and self._burn_runner.is_running()):
            return
        if not preview:
            entry.pipeline.add(stage_defs.BURN)
            entry.pipeline.start(stage_defs.BURN)
            self.workspace.refresh_pipeline(entry)
        runner = self._spawn_runner()
        self._burn_runner = runner
        self.busy = True
        runner.result.connect(lambda target: self._burned(entry, target, preview))
        runner.failed.connect(lambda message: self._burn_failed(entry, message, preview))
        runner.cancelled.connect(lambda: self._burn_cancelled(entry, preview))
        runner.finished.connect(self._burn_finished)
        runner.start(work, on_error=lambda error: self.engine.friendly_error(error))

    def _burn_failed(self, entry, message, preview):
        """فشل الحرق: المرحلة تتقفل فاشلة والسبب يوصل للمستخدم، مش للسجل بس."""
        text = str(message or "").strip()
        if text:
            try:
                self.engine.log(text)
            except Exception:
                self.engine.log_exception("logging the burn failure failed")
        if preview:
            return
        stage = entry.pipeline.get(stage_defs.BURN)
        if stage is not None:
            entry.pipeline.finish(stage_defs.BURN, stage_defs.FAILED,
                                  text or i18n.t("The subtitles are in the output folder; the burn did not finish. The log has the reason."))
        entry.state = FAILED
        self.workspace.refresh_pipeline(entry)
        self.batch.changed.emit()

    def _burn_cancelled(self, entry, preview):
        if preview:
            return
        stage = entry.pipeline.get(stage_defs.BURN)
        if stage is not None:
            entry.pipeline.finish(stage_defs.BURN, stage_defs.FAILED,
                                  i18n.t("Burning the subtitles was cancelled"))
        entry.state = WAITING
        self.workspace.refresh_pipeline(entry)
        self.batch.changed.emit()

    def _burn_finished(self):
        self._burn_runner = None
        self.busy = False
        self._maybe_finish_pending_close()
        self._set_controls_busy()
        self._clear_locked_hint()
        self.batch.changed.emit()

    def _clear_locked_hint(self):
        """رسالة «فيه شغل تاني» بتتشال أول ما الشغل يخلص."""
        lines = self.workspace.lines
        if lines.strip_text.text() == tr("locked_hint"):
            lines.status_message("")

    def burn_preview(self):
        entry = self.batch.current()
        if entry is not None:
            self.burn_mp4(entry, preview=True)

    def _burned(self, entry, target, preview):
        if not preview:
            stage = entry.pipeline.get(stage_defs.BURN)
            if stage is not None:
                entry.pipeline.finish(stage_defs.BURN, stage_defs.DONE, tr("stage_result_ready"))
            try:
                entry.outputs = self.engine.outputs_for(entry.path, entry.srt, entry.txt, (), target)
            except Exception:
                self.engine.log_exception("collecting the outputs failed")
            self.workspace.refresh_pipeline(entry)
        if preview:
            try:
                self.engine.reveal(target)
            except Exception:
                self.engine.log_exception("opening the preview failed")
            return
        entry.burned = str(target or "")
        entry.state = DONE
        # ذاكرة آخر تشغيل: بتتكتب على القرص فبتفضل بعد ما البرنامج يتقفل
        try:
            burned = [item.burned for item in self.batch.files if item.burned]
            self.engine.save_last_run(burned)
        except Exception:
            self.engine.log_exception("saving the last run failed")
        self.refresh_last_run()
        self._open_output_if_asked()
        # فحص التسليم على الملف المحروق نفسه: نفس delivery_qa اللي كانت صفحة
        # المحرر بتنادي عليها، بدل ما الملف يتسلّم من غير ما حد يبص عليه
        self._delivery_check(entry, target)
        index = self.batch.files.index(entry)
        self.batch.fileChanged.emit(index)

    def _delivery_check(self, entry, burned):
        """بيرجّع التقرير أو None. الفشل ما بيوقفش التسليم، بس بيتقال."""
        try:
            import delivery_qa
        except Exception:
            return None
        # العائلة (عربي/لاتيني) هي اللي بتحدد حدود الفحص: من غيرها الفحص بيقيس
        # بحدود العربي على ملف لاتيني، والتقرير بيقول عدّى أو فشل على أرقام
        # مش أرقام الملف. المحرك هو اللي بيعرفها من الإعدادات والترجمة.
        family = ""
        ask_family = getattr(self.engine, "current_family", None)
        if callable(ask_family):
            try:
                family = str(ask_family(self.settings, entry.srt or "") or "")
            except Exception:
                family = ""
        # الملف بيتراجع بحدود عائلته، زي ما main بيعمل: البروفايل والتخطيط
        # الاتنين من نفس المصدر اللي التنسيق بياخد منه، مش قاموس فيه اسم
        # العائلة بس - الاسم لوحده ما بيغيّرش ولا رقم.
        profile = layout = None
        if family:
            try:
                import langs
                profile = langs.delivery_profile(family)
                layout = langs.caption_layout(family)
            except Exception:
                profile = layout = None
        try:
            report = delivery_qa.check_delivery(str(burned or ""),
                                                subtitle=entry.srt or "",
                                                source=entry.path,
                                                burned_srt=entry.srt or "",
                                                profile=profile,
                                                layout=layout)
        except Exception:
            self.engine.log_exception("the delivery check failed")
            return None
        entry.delivery = report
        summary = report.get("summary") or {}
        try:
            self.engine.log("Delivery check: %s" % report.get("verdict"))
        except Exception:
            pass
        if delivery_qa.ready(report):
            entry.phase = "done"
            # فاصل قصير من ترتيب التطبيق نفسه: مفيش حاجة تتصلّح، بس بيُقال
            # بدل ما يختفي — ده اللي كان المحرر القديم بيعمله
            note = self._tidied_gap_note(report)
            if note:
                self.workspace.lines.status_message(note)
            return report
        unverified = int(summary.get("unverified") or 0)
        failed = int(summary.get("failed") or 0)
        entry.phase = "delivery_unverified" if unverified and not failed else "delivery_failed"
        entry.state = REVIEW
        # نفس اللي كان في المحرر القديم: الحكم ومعاه أرقام السطور اللي عدّت الحد،
        # مش جملة عامة من غير أرقام
        line = self.verdict_line(report, failed=bool(failed))
        entry.error = line or (tr("state_delivery_failed") if failed
                               else tr("state_delivery_unverified"))
        # التفصيل الكامل (الأسوأ والحد) في التلميح، والسطر القصير في الكارت
        entry.delivery_detail = str(getattr(self, "_last_verdict_detail", "") or "")
        entry.delivery_cues = str(getattr(self, "_last_verdict_cues", "") or "")
        return report

    DC_LABELS = {"speed": "dc_speed", "chars_per_line": "dc_chars_per_line",
                 "lines": "dc_lines", "min_duration": "dc_min_duration",
                 "max_duration": "dc_max_duration", "gap": "dc_gap",
                 "overlap": "dc_overlap", "empty": "dc_empty",
                 "untranslated": "dc_untranslated", "shaping": "dc_shaping",
                 "bidi": "dc_bidi", "glyphs": "dc_glyphs", "burned": "dc_burned"}

    def _tidied_gap_note(self, report):
        """الفواصل القصيرة اللي الترتيب نفسه سابها: بنقولها من غير ما نطلب تصليح."""
        for check in (report or {}).get("checks") or []:
            if str(check.get("id")) != "gap" or check.get("note") != "tidied":
                continue
            cues = ", ".join(str(number) for number in (check.get("cues") or [])[:8])
            return tr("dc_gap_by_design") % (int(check.get("count") or 0), cues)
        return ""

    def verdict_line(self, report, failed=True):
        """جملة الفحص: الحكم، والفحص اللي وقع، وأرقام السطور بتاعته."""
        checks = list((report or {}).get("checks") or [])
        statuses = ("fail",) if failed else ("unverified", "fail")
        worst = None
        for status in statuses:
            for check in checks:
                if str(check.get("status")) == status and check.get("severity") == "hard":
                    worst = check
                    break
            if worst is not None:
                break
        if worst is None:
            return ""
        label = tr(self.DC_LABELS.get(str(worst.get("id")), "dc_verdict_fail"))
        # أرقام السطور قايمة لاتينية وسط نص عربي: لازم تتحاصر عشان ترتيبها
        # ما يتقلبش (LRI ... PDI)
        raw = ", ".join(str(number) for number in (worst.get("cues") or [])[:8])
        cues = ("\u2066%s\u2069" % raw) if raw else ""
        count = int(worst.get("count") or 0)
        if worst.get("limit") is not None and worst.get("value") is not None and cues:
            detail = tr("dc_fail_over") % (count, worst.get("value"), worst.get("limit"), cues)
        elif cues:
            detail = tr("dc_fail_cues") % (count, cues)
        else:
            detail = str(worst.get("note") or "")
        self._last_verdict_detail = ("%s %s — %s" % (label, count, detail)).strip()
        # السطر في الكارت سطر واحد: أرقام السطور بتيجي الأول عشان ما تتقطعش،
        # ولو مفيش أرقام بنقول السبب نفسه
        self._last_verdict_cues = cues
        if cues:
            # الحكم والفحص في سطر، والأرقام في سطر تحته (entry.delivery_cues)
            head = tr("dc_short_fail") % label if failed else tr("dc_short_unverified") % label
            return head.strip()
        self._last_verdict_cues = ""
        return ("%s: %s" % (label, str(worst.get("note") or ""))).strip()

    # ---------- نوافذ مساعدة ----------
    def choose_output(self):
        folder = QtWidgets.QFileDialog.getExistingDirectory(self, tr("out_dir"),
                                                            self.batch.preset.out_dir or "")
        if folder:
            self.batch.preset.out_dir = folder
            self.batch.save_preset()
            self.workspace.refresh()

    def build_log_dialog(self, index=0):
        """بيبني نافذة السجل ويرجّعها من غير ما يفتحها، عشان الاختبار يفتح نفس اللي المستخدم بيشوفه."""
        path = ""
        try:
            path = self.engine.run_log_path()
        except Exception:
            path = ""
        return LogDialog(self.engine, path, self)

    def open_log(self, index=0):
        self.build_log_dialog(index).exec()

    def build_settings_dialog(self):
        """بتبني نافذة الإعدادات وترجّعها من غير ما تفتحها.

        البناء في دالة لوحده عشان الاختبارات تفتح نفس النافذة اللي المستخدم
        بيشوفها، مش نسخة تانية بتحاكيها.
        """
        from .pages import SettingsPage
        page = SettingsPage(self.engine, self.settings)
        page.darkChanged.connect(self.set_dark)
        page.fontScaleChanged.connect(self.set_font_scale)
        page.languageChanged.connect(self.set_language)
        page.keysChanged.connect(lambda: self.workspace.refresh())
        dialog = SettingsDialog(page, self)
        dialog.setWindowTitle(tr("nav_settings"))
        widgets.cap_to_screen(dialog, 620, 520)
        QtWidgets.QVBoxLayout(dialog).addWidget(page)
        return dialog

    def open_settings(self):
        self.build_settings_dialog().exec()

    def showEvent(self, event):
        super().showEvent(event)
        # أول مرة: لو فيه حاجة بتمنع أول نتيجة (أدوات أو مكتبات) بنفتح التجهيز
        # مرة واحدة، والنافذة مش مودال فالمستخدم يقفلها ويكمّل.
        #
        # الفحص نفسه بيشغّل ffmpeg وffprobe وffsubsync وبيستورد torch (demucs)،
        # وده جوه showEvent بيمنع أول رسم: المستخدم بيشوف مستطيل أبيض لحد ما
        # يخلص. الفحص بيتبعت للّفة اللي بعد الرسم، والنافذة بتظهر بمحتواها.
        #
        # والمقاس الأدنى بيتقاس في نفس اللفة: القياس قبل show بيرجّع الأرضية
        # (التخطيط لسه ما اتحسبش)، فيبقى الحارس أصغر من المحتوى من أول لحظة.
        # النداء مربوط بالنافذة كـcontext عشان لو اتقفلت قبل اللفة ما يبقاش
        # فيه نداء على نافذة متمسوحة.
        QtCore.QTimer.singleShot(0, self, self._apply_minimum_size)
        self._watch_screens()
        if not self._setup_shown:
            self._setup_shown = True
            QtCore.QTimer.singleShot(0, self, self._check_tools_on_first_show)

    def _check_tools_on_first_show(self):
        """فحص أول ظهور: بيجرى على خيط تاني، بعد ما النافذة ترسم.

        الفحص بيستورد torch (demucs) وبيشغّل ffmpeg وffprobe وffsubsync. على
        خيط الواجهة كان بيوقف النافذة المرسومة لحد ما يخلص: التأجيل بمؤقّت صفر
        خلّى النافذة ترسم الأول، بس الشاشة كانت بتقف بعد الرسم بنفس المدة،
        وساعات طويلة على جهاز أول مرة يستورد torch. الفحص مش محتاج الواجهة
        عشان يشتغل، فبيتنفّذ بره، والقرار اللي بيعتمد عليه (تفتح نافذة
        التجهيز ولا لأ) بيتاخد لما يرجع.
        """

        def work(_ctx):
            return list(self.engine.check_status() or [])

        runner = self._spawn_runner()
        runner.result.connect(self._tools_checked)
        runner.start(work, on_error=lambda error: [])

    def _tools_checked(self, rows):
        """نتيجة الفحص: التجهيز بيفتح لو أداة ناقصة، والنافذة لسه على الشاشة."""
        try:
            missing = any(row.get("state") == "missing" for row in (rows or []))
        except Exception:
            missing = False
        if missing and self.isVisible():
            self.open_setup()

    def open_setup(self):
        """نافذة التجهيز: مش بتمنع الشغل، وبتفتح تاني من زرار «التجهيز»."""
        from .setup_panel import SetupPanel
        if self._setup_panel is None:
            panel = SetupPanel(self.engine, self.settings, self)
            panel.fixRequested.connect(lambda: self.fix_missing_tools(panel))
            panel.musicRequested.connect(self.open_music)
            self._setup_panel = panel
        else:
            panel = self._setup_panel
        panel.retranslate()
        panel.refresh()
        panel.show()
        panel.raise_()
        return panel

    def fix_missing_tools(self, panel=None):
        """صلّح الناقص من جوه نافذة التجهيز، وبعدها الحالة تتحدّث لوحدها."""
        if self.busy:
            return False
        if panel is not None:
            panel.set_fixing(tr("check_installing") % "")

        def work(ctx):
            return self.engine.fix_missing(progress=ctx.status, cancel=ctx.cancel)

        self.busy = True
        self._set_controls_busy()
        runner = self._spawn_runner()
        runner.result.connect(lambda _value: self._tools_fixed(panel))
        runner.failed.connect(lambda message: self.workspace.lines.status_message(
            tr("check_install_failed") % str(message)))
        runner.finished.connect(self._download_finished)
        runner.start(work, on_error=lambda error: str(error))
        return True

    def _tools_fixed(self, panel=None):
        self.workspace.lines.status_message(tr("setup_fixed"))
        if panel is not None:
            panel.refresh()
        try:
            self.workspace.tools.refresh()
        except Exception:
            pass

    def open_music(self):
        from .pages_music import MusicPage
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle(tr("nav_music"))
        widgets.cap_to_screen(dialog, 560, 320)
        layout = QtWidgets.QVBoxLayout(dialog)
        layout.addWidget(MusicPage(self.engine, self.settings))
        dialog.exec()

    def open_output(self, path):
        """زرار «فتح» جنب أي مخرج: بيفتح الملف نفسه."""
        try:
            self.engine.reveal(path)
        except Exception:
            self.engine.log_exception("opening an output failed")

    def _tick_stages(self):
        """بيحرّك الوقت الظاهر للمرحلة الشغالة بس — من غير أي نسبة مخترعة."""
        changed = False
        for entry in self.batch.files:
            if entry.pipeline.running_id():
                self.workspace.queue.refresh_stages(entry)
                if self.batch.current() is entry:
                    self.workspace.pipeline_strip.refresh(entry)
                changed = True
        return changed

    def _seek(self, seconds):
        self.workspace.player.seek(seconds)

    def _on_save_failed(self, message):
        """فشل الحفظ لازم يبان للمستخدم، مش سطر في السجل بس."""
        self.engine.log("Autosave failed: " + str(message))
        try:
            self.workspace.lines.status_message(tr("save_failed") % str(message))
        except Exception:
            pass

    # ---------- قفل ----------
    # ---------- الأيقونة في شريط النظام ----------
    # ويندوز ١١ بيخفي أيقونات الشريط افتراضيًا، فالأيقونة مش المكان الوحيد
    # للمتابعة: البانل تحت الطابور، والأيقونة للرجوع وللخروج.
    def _init_tray(self):
        icon = QtGui.QIcon(os.path.join(os.path.dirname(os.path.dirname(__file__)), "app.ico"))
        if icon.isNull():
            icon = self.style().standardIcon(QtWidgets.QStyle.SP_MediaPlay)
        self.setWindowIcon(icon)
        self.tray = QtWidgets.QSystemTrayIcon(icon, self)
        self.tray_menu = QtWidgets.QMenu(self)
        self.open_action = self.tray_menu.addAction("", self._restore_window)
        # مدخل المتابعة في الشريط والقايمة بيتبني بس لما الميزة مفتوحة؛
        # مقفولة يعني المدخل مش موجود، مش رمادي.
        self.activity_action = None
        self.app_activity_action = None
        if frozen.enabled("folder_watch"):
            self.activity_action = self.tray_menu.addAction("", self._open_watch_activity)
        self.tray_menu.addSeparator()
        self.quit_action = self.tray_menu.addAction(
            "", lambda _checked=False: self._request_quit(True))
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(self._tray_activated)
        self.tray.messageClicked.connect(self._open_watch_activity)
        self.app_menu = self.menuBar().addMenu("")
        if frozen.enabled("folder_watch"):
            self.app_activity_action = self.app_menu.addAction("", self._open_watch_activity)
        # مدخل فحص التحديث بيتحط قبل الفاصل ده لما يكون فيه محدّث فعلًا.
        # مفيش محدّث = مفيش مدخل، مش مدخل رمادي بيدّعي حاجة مش موجودة.
        self.app_menu_separator = self.app_menu.addSeparator()
        self.update_check_action = None
        self.app_quit_action = self.app_menu.addAction(
            "", lambda _checked=False: self._request_quit(True))
        self.app_quit_action.setShortcut(QtGui.QKeySequence("Ctrl+Q"))
        self.retranslate_tray()

    def retranslate_tray(self):
        self.open_action.setText(tr("tray_open"))
        if self.activity_action is not None:
            self._refresh_watch_activity_text()
        self.quit_action.setText(tr("tray_quit"))
        self.app_menu.setTitle(tr("watch_app_menu"))
        if self.app_activity_action is not None:
            self._refresh_watch_activity_text()
        self.app_quit_action.setText(tr("tray_quit"))
        if self.update_check_action is not None:
            self.update_check_action.setText(tr("update_check_now"))
        self.tray.setToolTip((brand.say("{product}: ") + tr("watch_title"))
                             if frozen.enabled("folder_watch") else brand.say("{product}"))

    def _sync_tray(self):
        if getattr(self, "watch", None) is not None:
            self.watch.refresh_disclosure(self.batch.run_engine())
        self._refresh_watch_activity_text()
        active = bool(getattr(self.watch, "folder", "")) and \
            QtWidgets.QSystemTrayIcon.isSystemTrayAvailable()
        self.watch.has_tray = active
        try:
            self.watch._refresh_status()
        except Exception:
            self.engine.log_exception("watch status refresh failed")
        self.tray.setVisible(active)

    def _refresh_watch_activity_text(self):
        """سطر المراقبة بيقول النص بيروح فين، مش إن فيه ملف جه بس.

        الملف اللي بيتلقّط لوحده محدش كان قدامه ساعتها، فالسطر اللي بيتشاف
        بعدين هو اللي بيقول المكان - وبيتحدّث مع تغيّر المحرك، مش مع تغيّر
        اللغة بس.
        """
        engine_name = self.batch.run_engine()
        text = queue_module.watch_activity_text(
            engine_name, queue_module.engine_place(engine_name))
        for action in (getattr(self, "activity_action", None),
                       getattr(self, "app_activity_action", None)):
            if action is not None:
                action.setText(text)

    def _tray_activated(self, reason):
        if reason in (QtWidgets.QSystemTrayIcon.Trigger, QtWidgets.QSystemTrayIcon.DoubleClick):
            self._restore_window()

    def _force_show(self, why=""):
        """بنجيب النافذة قدام المستخدم مهما كانت حالتها: مخفية في الشريط أو مصغّرة.

        ملف من كليك يمين معناه إن المستخدم طلب البرنامج دلوقتي، فالنافذة لازم
        تبقى قدامه: من غير كده الملف بيدخل الطابور وهو شايف سطح المكتب. الرفع
        نفسه بيقدر ينجح لأن العملية اللي جاية من ضغطة المستخدم بتبعت للنسخة
        اللي خدت الملف حق المقدمة (video_clean.open_in_running_copy).
        """
        app = QtWidgets.QApplication.instance()
        was_hidden = not self.isVisible()
        was_minimized = self.isMinimized()
        if self._tray_hidden:
            # النافذة كانت مخفية في شريط النظام: القفل بيترجع زي ما كان
            self._tray_hidden = False
            if app is not None:
                app.setQuitOnLastWindowClosed(self._previous_quit_policy)
        if was_minimized:
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()
        shown = bool(self.isVisible()) and not self.isMinimized()
        if why:
            self.engine.log("Window: %s for %s (was hidden=%s, minimized=%s)"
                            % ("brought forward" if shown else "could not come forward",
                               why, was_hidden, was_minimized))
        return shown

    def _restore_window(self):
        return self._force_show()

    def _open_watch_activity(self):
        self._restore_window()
        self.watch.show_activity()

    def _watch_notice(self, text):
        if self._tray_hidden and time.monotonic() - self._last_watch_notice >= 30:
            self._last_watch_notice = time.monotonic()
            self.tray.showMessage(tr("watch_activity"), str(text),
                                  QtWidgets.QSystemTrayIcon.Warning)

    def _request_quit(self, asked_by_a_person=False):
        """طلب خروج. `asked_by_a_person` بيتحط من القايمة/شريط النظام بس.

        الافتراضي False مقصود: البرنامج بيقفل نفسه (بعد تحديث، في تست، في
        استعادة جلسة) ومفيش حد واقف قدام شاشة يجاوب سؤال «تقفل والشغل شغال؟».
        """
        if self._quitting:
            return
        self._quitting = True
        self._quit_asked_by_a_person = bool(asked_by_a_person)
        if self._tray_hidden:
            self._restore_window()
        try:
            self.close()
        finally:
            # العلم بيخص المحاولة دي بس: القفل المؤجّل بياخد نسخته
            # (`_close_asked_by_a_person`)، فلو فضل مرفوع كان أي قفل برمجي
            # بعد كده هيتحسب كإن واحد طلبه.
            self._quitting = False
            self._quit_asked_by_a_person = False

    def set_update_check(self, enabled):
        """مفتاح الإعدادات بيتطبّق على سطر التحديث اللي في شريط الحالة."""
        notice = getattr(self, "update_notice", None)
        if notice is not None:
            notice.set_enabled(bool(enabled))

    def attach_update_notice(self, notice):
        """المحدّث بيتوصّل بالنافذة، ومعاه مدخله الظاهر في قايمة البرنامج.

        المحدّث بيتعمل بعد بناء النافذة (لأنه بيتولد في النسخة المثبتة بس)،
        فالمدخل بيتحط ساعتها. النافذة اللي ملهاش محدّث ملهاش مدخل تحديث.
        """
        self.update_notice = notice
        if self.update_check_action is None:
            action = QtGui.QAction(tr("update_check_now"), self)
            action.setObjectName("UpdateCheckAction")
            action.triggered.connect(lambda _checked=False: self.check_for_updates())
            separator = getattr(self, "app_menu_separator", None)
            if separator is not None:
                self.app_menu.insertAction(separator, action)
            else:
                self.app_menu.addAction(action)
            self.update_check_action = action
        self.update_check_action.setText(tr("update_check_now"))
        return self.update_check_action

    def check_for_updates(self):
        """«اتأكد من التحديث دلوقتي»: بيسأل دلوقتي، من غير ما يستنى بكرة."""
        notice = getattr(self, "update_notice", None)
        if notice is None:
            return False
        try:
            return bool(notice.check(force=True))
        except Exception:
            self.engine.log_exception("manual update check failed")
            return False

    def _ask_quit(self):
        # الحوار بيتبني بأزراره صراحةً عشان السطر يقول الأزرار اللي كانت عليه
        # فعلًا، مش الأزرار اللي المفروض تكون
        box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Question, UI_NAME,
                                    tr("confirm_quit"),
                                    QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                                    self)
        # الأزرار بتتقرا من الحوار نفسه، مش مكتوبة هنا
        names = [box.button(button).text() for button in
                 (QtWidgets.QMessageBox.Yes, QtWidgets.QMessageBox.No)
                 if box.button(button) is not None]
        closelog.modal(True, ",".join(names))
        answer = box.exec()
        yes = answer == QtWidgets.QMessageBox.Yes
        closelog.answer(yes)
        return yes

    def _watch_session(self):
        if self._standing_down:
            return
        try:
            lost = self.engine.session_lost()
        except Exception:
            lost = False
        if not lost:
            return
        self.session_timer.stop()
        self._standing_down = True
        if self.busy:
            self.cancel()
        # الرسالة بتقول للمستخدم إيه اللي حصل في ملفاته: لو فيه تعديل مش محفوظ
        # بيضيع، لو مفيش بنطمنه إن اللي على الجهاز زي ما هو. الجملة التانية
        # كانت في النسخة القديمة وضاعت في النقل.
        # has_unsaved هي الاسم اللي LineSet عنده فعلًا؛ "dirty" مش موجود،
        # فـgetattr كانت بترجع False دايمًا والرسالة تقول «مفيش حاجة ضاعت» وهي
        # فيه كتابة هتضيع.
        lost_edits = bool(self.lineset.has_unsaved())
        message = tr("session_lost") + "\n\n" + tr(
            "session_lost_unsaved" if lost_edits else "session_lost_kept")
        QtWidgets.QMessageBox.information(self, UI_NAME, message)
        self.close()

    def closeEvent(self, event):
        app = QtWidgets.QApplication.instance()
        if app.isSavingSession():
            closelog.requested("system", "MainWindow")
        elif not self._quitting and not self._standing_down:
            closelog.requested("tray_hide" if (getattr(self, "tray", None) is not None
                                          and self.tray.isVisible()) else "window_control",
                               "MainWindow")
        else:
            closelog.requested("window_control", "MainWindow")
        # المتابعة شغالة؟ النافذة بتختفي في شريط النظام بدل ما الشغل يقف:
        # المستخدم قفل النافذة، مش قفل البرنامج.
        if not self._quitting and not self._standing_down and not app.isSavingSession():
            self._sync_tray()
            if getattr(self, "tray", None) is not None and self.tray.isVisible():
                event.ignore()
                if not self._tray_hidden:
                    self._previous_quit_policy = app.quitOnLastWindowClosed()
                self._tray_hidden = True
                app.setQuitOnLastWindowClosed(False)
                self.hide()
                if not getattr(self, "_tray_close_shown", False):
                    self._tray_close_shown = True
                    self.tray.showMessage(brand.say("{product}"), tr("watch_tray_hint"))
                return
        self._close_app(event)

    def _close_app(self, event):
        # الطابور والسطور بيتحفظوا قبل أي خروج، حتى لو المستخدم قال «اقفل»
        # الحفظ بيحصل عند أول ضغطة، مش عند كل خطوة في تسلسل القفل: cancel()
        # بترجّع الملف من «شغال» لـ«مستني»، فحفظ تاني بعدها بيمسح السطور اللي
        # كانت على الشاشة من ملف الجلسة.
        self._closing_started = True
        timer = getattr(self, "_session_timer", None)
        if timer is not None:
            timer.stop()
        if not self._close_saved:
            try:
                self.lineset.save()
            except Exception:
                self.engine.log_exception("Session: saving the edited lines failed")
            self.save_session()
            self._close_saved = True
        if (self.busy or self._syncing or self._running_work()) and not self._force_closing:
            if self._close_pending:
                # إحنا في حالة «بيقفل» خلاص: الشريط بيقول على إيه مستني،
                # وضغطة تانية على X ما تفتحش سؤال تاني ولا تستنى من جديد
                event.ignore()
                return
            # السؤال للي طلبه بني آدم: إغلاق من نظام النوافذ (X)، أو Quit من
            # القائمة أو Ctrl+Q اللي `_request_quit` بيعلّم عليه بـ`_quitting`.
            # الإغلاق البرمجي المجرّد (اختبار، استعادة جلسة، أي إغلاق آلي) مالوش
            # حد يجاوب `QMessageBox`، فالسؤال فيه بيتحوّل لتعليق أبدي بدل فشل -
            # شظية #173 قعدت 53 دقيقة جوه `_ask_quit`. الباقي زي ما هو: القفل
            # المؤجّل بيكمّل بنفس المسار تحت.
            asked_by_a_person = event.spontaneous() or self._quit_asked_by_a_person
            if asked_by_a_person and not self._standing_down and not self.ask_quit():
                self._close_saved = False    # القفل اتلغى: الضغطة الجاية بتحفظ من جديد
                event.ignore()
                return
            # المصدر بيمشي مع القفل المؤجّل: السؤال بيتأجّل للمهلة، فلو المصدر
            # برمجي لازم يفضل برمجي عند المهلة كمان.
            self._close_asked_by_a_person = asked_by_a_person
            # مش بنستنى على خيط الواجهة: بنلغي، وبنقول على إيه مستنيين، والقفل
            # بيكمّل لوحده لما الشغل يقف. لو الشغل ما وقفش، _close_wait_expired
            # بيقطع الأمر اللي في إيد العامل وبيسأل المستخدم مرة واحدة.
            self._begin_stopping_close()
            event.ignore()
            return
        # نتايج الخيوط اللي خلصت والواجهة مشغولة لازم تتسجل قبل ما نعلّم
        # أي حاجة إنها اتقطعت
        watch = getattr(self, "watch", None)
        if getattr(self, "_watched_path", None):
            entry, _index = self._entry_for(self._watched_path)
            if entry is not None:
                self._record_watched(entry, "cancelled", "watch_quit_active", "",
                                     entry.srt or "")
        if watch is not None:
            if getattr(watch, "active", None):
                QtCore.QCoreApplication.sendPostedEvents(self.workspace,
                                                          QtCore.QEvent.MetaCall)
            watch.closing = True
            watch.shutdown()
        tray = getattr(self, "tray", None)
        if tray is not None:
            tray.hide()
        if self._tray_hidden:
            self._tray_hidden = False
            app = QtWidgets.QApplication.instance()
            app.setQuitOnLastWindowClosed(self._previous_quit_policy)
        self.lineset.flush()
        self.engine.save_settings(self.settings)
        app = QtWidgets.QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        # القفل بيتفك هنا بنفسنا: atexit بينفّذ في الخروج العادي بس، والخروج
        # اللي بيتقطع (أو os._exit) بيسيب ملف باسم عملية ميتة
        self._release_lock()
        event.accept()

    def _cut_the_running_command(self):
        """بيقطع الأمر اللي في إيد العامل، زي ما كان في _stop_workers.

        الإلغاء لوحده بيوصل لعملية ffmpeg في نص ثانية، بس المحرك ممكن يكون في
        خطوة طويلة مش بتسأل عن الإلغاء؛ قطع العملية اللي في إيده بيخلي الإلغاء
        يتشاف على طول، من غير ما خيط الواجهة يستنى.
        """
        job = getattr(self.worker, "job", None)
        if job is None:
            return False
        try:
            self.engine.stop_child(job)
            return True
        except Exception:
            self.engine.log_exception("Close: cutting the running command failed")
            return False

    # ---------- القفل: بيستنى من غير ما يجمّد، وبيسأل «اقفل دلوقتي» ----------
    CLOSE_GRACE_MS = 8000
    # مهلة السؤال نفسه: اللي مالوش رد بيتفسّر «اقفل»، وإلا عامل متجمّد بيسيب
    # نافذة معلّقة للأبد لما المستخدم يسيب الجهاز
    CLOSE_ASK_MS = 15000

    def _begin_stopping_close(self):
        """القفل بيدخل حالة «بيقفل»: بيلغي الشغل، ويقول على إيه مستني.

        مفيش انتظار على خيط الواجهة هنا: الشغل ممكن يخلص بعد ثانية أو بعد
        دقيقة، والقرار إنه يقفل لوحده لما يقف، مش إن الواجهة تتجمّد.
        """
        # الاسم بيتاخد قبل الإلغاء: cancel() بترجّع الملفات من «شغال» لـ«مستني»،
        # وبعدها مفيش حاجة تقول على إيه إحنا مستنيين
        entry = self._running_entry()
        name = os.path.basename(entry.path) if entry is not None else ""
        # الوقت بيتحسب من هنا لحد ما الخيوط تقف فعلًا: القفل ده مش بيستنى على
        # خيط الواجهة، فالمدة هي اللي بين الطلب والوقوف، مش مدة نداء واحد
        self._close_wait_started = time.time()
        self.cancel()
        self._close_pending = True
        if name:
            self.workspace.lines.status_message(tr("close_stopping") % name)
        else:
            self.workspace.lines.status_message(tr("close_stopping_unnamed"))
        self._closing.start(self.cancel)

    def _close_work_running(self):
        """الشغل اللي القفل بيستنه: نفس الحكم اللي _running_work بيقوله."""
        try:
            return bool(self.busy or self._syncing or self._running_work())
        except Exception:
            return False

    def _running_work(self):
        """كل اللي شغال دلوقتي، في مكان واحد.

        القفل بيستنى اللي هنا، والقفل الاضطراري بيطلب من اللي هنا يقف. كانت في
        قايمتين: واحدة بتقول القفل مستني إيه وواحدة بتقول الإلغاء بيوقف إيه، وأي
        خيط يتزود في واحدة كان بيتنسى في التانية - صفحة الترجمة اتنسيت في
        الاتنين مرة. اللي بيترجع هنا حاجة ليها `cancel()`، والصفحة نفسها بترجع
        مش خيطها: الإلغاء بيمشي من باب الصفحة عشان حالتها وزرارها يتغيّروا معاه.

        المزامنة مش بتخلي `busy=True`، فقفل بيستنى `self.thread` بس كان بياخد
        النافذة وهي بتزامن - وده خيط شغال بيتدمر مع النافذة.
        """
        alive = []
        thread = self.thread
        if thread is not None and thread.isRunning():
            alive.append(thread)
        for runner in (self._burn_runner, self._runner, self._sync_runner):
            try:
                if runner is not None and runner.is_running():
                    alive.append(runner)
            except Exception:
                self.engine.log_exception("Close: reading a runner's state failed")
        # صفحة الترجمة نافذة لوحدها، وخيطها ما كانش متتبَّع هنا: قفل البرنامج
        # كان بيسيب شغلها مقطوع من غير ما حد يقوله
        dialog = getattr(self, "_translate_dialog", None)
        page = getattr(dialog, "page", None)
        try:
            if page is not None and page.is_busy():
                alive.append(page)
        except Exception:
            self.engine.log_exception("Close: reading the translate page's state failed")
        return alive

    def _maybe_finish_pending_close(self):
        """الشغل وقف والقفل كان مستني: بيكمّل لوحده، من غير ضغطة X تانية."""
        if not self._close_pending or self.busy or self._syncing or self._running_work():
            return
        self._close_pending = False
        self._close_asked_by_a_person = False
        # الوقت اللي القفل اتطلب فيه، مش مدة: المدة اللي بينه وبين الوقوف
        # هي waited_ms، والاتنين بيتقروا من السطر نفسه
        started = self._close_wait_started
        now = time.time()
        closelog.worker_stop(int((started or now) * 1000), stop_at=now)
        self._close_wait_started = None
        self._closing.stop()
        self.workspace.lines.status_message("")
        self._request_quit()

    def _close_wait_expired(self):
        """الشغل طول: بنقطع الأمر اللي في إيد العامل وبنسأل «اقفل دلوقتي» مرة واحدة."""
        if not self._close_pending:
            return
        if not self.busy and not self._syncing and not self._running_work():
            self._maybe_finish_pending_close()
            return
        # قطع الأمر هو اللي بيخلّي الإلغاء يتشاف في خطوة طويلة مش بتسأل عنه؛
        # ده اللي كان في _stop_workers، بس من غير ما خيط الواجهة يستنى.
        self._cut_the_running_command()
        if not self._close_asked_by_a_person:
            # القفل ده مش من حد يقدر يجاوب: مفيش سؤال، ونفس مسار «اقفل» اللي
            # المستخدم بيختاره - بعد المهلة، مش بدل ما الشغل ياخد وقته.
            self.engine.log("Close: no question at the timeout - nobody asked for this close")
            self._force_close("nobody_to_ask")
            return
        answer = self.ask_force_close()
        if answer is False:
            # المستخدم قال استنى: بنفضل مستنيين، وبنسأله تاني بعد المهلة
            self.engine.log("Close: the user chose to keep waiting for the work to stop")
            self._closing.start(self.cancel)
            return
        if answer is None:
            self.engine.log("Close: nobody answered the question - closing anyway")
            self.workspace.lines.status_message(tr("close_no_answer"))
            reason = "no_answer"
        else:
            self.engine.log("Close: the user chose to close now")
            reason = "user"
        self._force_close(reason)

    def ask_force_close(self):
        """السؤال الواحد: «تقفل دلوقتي وتسيب الملف؟» - الاختبارات بتستبدله.

        بيرجع True (اقفل)، False (استنى)، أو None لو محدش رد في CLOSE_ASK_MS.
        السؤال اللي مالوش رد هو الحالة اللي بتعمل نسخة شبح: المستخدم مشي وساب
        نافذة معلّقة على عامل متجمّد. فالسكوت بيتفسّر «اقفل» - والمهلة دي هي
        اللي بتحمي النسخة، مش أدب السؤال.
        """
        box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Question, UI_NAME,
                                    tr("close_force_ask"),
                                    QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                                    self)
        box.setDefaultButton(QtWidgets.QMessageBox.No)
        timer = QtCore.QTimer(box)
        timer.setSingleShot(True)
        timer.timeout.connect(box.reject)
        timer.start(self.CLOSE_ASK_MS)
        answer = box.exec()
        if answer == QtWidgets.QMessageBox.Yes:
            return True
        if answer == QtWidgets.QMessageBox.No:
            return False
        return None

    def _force_close(self, reason):
        """قفل اضطراري: بنوقف اللي شغال وبنخرج، بدل ما نسيب المستخدم عالق.

        `reason` بيتكتب في السجل: غياب close.worker_stop لوحده مش بيقول إن
        القفل كان اضطراري ولا إن السطر ضاع، فالحالة دي بتقول نفسها بنفسها.
        """
        if self._force_closing:
            # قفل اضطراري جوه قفل اضطراري: السطر التاني كان هيقول إن فيه
            # قفلين، وفيه قفل واحد
            return
        self.engine.log("Close: forcing the exit while the work is still running")
        started = self._close_wait_started
        now = time.time()
        closelog.forced(reason, int((started or now) * 1000), stop_at=now)
        self._close_wait_started = None
        self._close_pending = False
        self._close_asked_by_a_person = False
        self._closing.stop()
        self._force_closing = True
        stopped = True
        try:
            # `cancel` بتاعة النافذة باب الطابور نفسه: بتلغي الملف الجاري
            # وبتحدّث الحالة. اللي تحتها نفس القايمة اللي القفل بيستناه، فالشغل
            # اللي بيتطلب مرتين ما بيتضررش: إلغاء العامل بيرفع علامة، ورفعها
            # مرتين زي رفعها مرة
            self.cancel()
            for worker in self._running_work():
                cancel = getattr(worker, "cancel", None)
                if not callable(cancel):
                    continue
                try:
                    cancel()
                except Exception:
                    self.engine.log_exception("Close: cancelling a running worker failed")
            thread = self.thread
            if thread is not None and thread.isRunning():
                thread.quit()
                if not thread.wait(2000):
                    thread.terminate()
                    stopped = thread.wait(2000)
        finally:
            if not stopped:
                self.engine.log("Close: the worker would not stop - telling the process to exit")
            self._request_quit()
            # آخر ضمانة من ١٨٢: القفل الاضطراري معناه إن العملية بتخلص، مش إنها
            # تفضل عايشة من غير نافذة - النسخة الشبح اللي بتمنع الفتح اللي بعده
            self.engine.exit_now(0)

    def _release_lock(self):
        """فك القفل من مسار الخروج نفسه، مش بالاعتماد على atexit."""
        try:
            return bool(self.engine.release_lock())
        except Exception:
            self.engine.log_exception("Close: releasing the session lock failed")
            return False
