# -*- coding: utf-8 -*-
"""شغل التفريغ في خيط لوحده. كل التواصل مع الواجهة بإشارات (thread-safe)."""
import os
import secrets
import threading
import time

from PySide6 import QtCore

import events
import filestate
# محرك المستخدم مش قادر يشتغل: النوع من translate نفسها، مش من الكائن اللي
# بيوصل هنا — الكائن ده ممكن يكون الموديول أو بديل في الاختبارات.
from translate import EngineNotAvailable

from .folder_watch import check_input
from .strings import tr


# دالة عرض الرسائل، بتتسجّل من الخيط الرئيسي وقت إنشاء النافذة.
# قبل كده كان فيه `import engine` جوّه الخيط: أول استيراد لـengine بيسحب
# video_clean وtkinter، ولو أي حاجة فيه فشلت (ملف ناقص، tkinter مش متاح)
# كان SystemExit بيطلع جوّه الخيط، والخيط بيموت من غير finished،
# وQt بيعمل abort للتطبيق كله برسالة "QThread: Destroyed while thread is still running".
_RENDER = None


def set_renderer(function):
    """بتتندّه من الخيط الرئيسي مرة واحدة. أي حاجة تفشل بترجع النص زي ما هو."""
    global _RENDER
    _RENDER = function


def _text(value):
    """رسالة المحرك بتوصل (مفتاح، معاملات) مؤجلة. بنعرضها باللغة الحالية
    بدل ما تطلع تيوبل خام في الواجهة."""
    if _RENDER is not None:
        try:
            return _RENDER(value)
        except Exception:
            pass
    return str(value or "")


def _srt_names(folder):
    """أسماء ملفات الترجمة اللي موجودة في مجلد الخرج دلوقتي."""
    try:
        return set(name for name in os.listdir(folder)
                   if name.lower().endswith(".srt"))
    except OSError:
        return set()


def _output_dir(engine):
    try:
        return engine.output_dir()
    except Exception:
        return ""


_GRAVEYARD = []
_ALIVE = set()


def track_thread(thread):
    """مرجع قوي لكل QThread لحد ما release_thread تتأكد إنه خلص: مفيش مسار يقدر يمسحه وهو شغال."""
    _ALIVE.add(thread)
    return thread


def release_thread(thread):
    """بيتأكد إن الخيط خلص فعلاً قبل ما نفلت الـQThread.

    إشارة finished بتتبعت قبل ما الخيط يخرج تمامًا. لو مسحنا الكائن في اللحظة دي Qt بيطبع
    "QThread: Destroyed while thread is still running" وبيعمل abort (كراش). فبنستنى wait()
    الأول، ولو الخيط لسه عايش بنسيبه في قايمة بدل ما نكرّش.
    """
    if thread is None:
        return
    try:
        if thread.wait(5000):
            _ALIVE.discard(thread)
            thread.deleteLater()
        else:
            _GRAVEYARD.append(thread)
    except RuntimeError:
        _ALIVE.discard(thread)        # الكائن اتمسح قبل كده


class MemoryIOWorker(QtCore.QObject):
    """استيراد أو تصدير الذاكرة بره خيط الواجهة.

    الملف اللي حد بعته بالإيميل ممكن ياخد ثواني في القراءة والكتابة، والأزرار
    الأربعة كانت بتنفّذ الشغل على خيط الواجهة نفسه: النافذة بتتجمد وWindows
    بيقول «لا يستجيب». هنا الشغل كله في خيط، والنتيجة بترجع بإشارة، والقفل
    اللي جوّه tm.Memory هو اللي بيمنع تداخل الاستيراد مع ترجمة شغالة.
    """

    finished = QtCore.Signal(object)
    failed = QtCore.Signal(str)

    def __init__(self, job):
        super().__init__()
        self._job = job

    @QtCore.Slot()
    def run(self):
        try:
            result = self._job()
        except Exception as error:
            message = str(error or "").strip() or error.__class__.__name__
            self.failed.emit(message[:200])
            return
        self.finished.emit(result)


class TranscribeWorker(QtCore.QObject):
    status = QtCore.Signal(str)
    progress = QtCore.Signal(int, object, str, bool)   # نسبة، وقت متبقي، ملاحظة، شريط بيلف
    file_started = QtCore.Signal(int, int, str)
    # إجابة ffprobe للملف قبل ما يبدأ: فيديو، إسفيديو، ولا مش معروف (None).
    # بتوصل قبل file_started عشان خطة المراحل تتبني على اللي اتقاس.
    file_planned = QtCore.Signal(str, object)
    file_done = QtCore.Signal(str, str, str, int, object)   # فيديو، srt، txt، عدد السطور، تفاصيل
    file_failed = QtCore.Signal(str, str, object)   # فيديو، رسالة، تفاصيل
    # رسالة المحرك الخام + نصها المترجم: منها بتتحرك مراحل الملف في الشاشة الواحدة
    # دفعة سطور من التفريغ الجاري: (الفيديو، [(البداية، النهاية، النص), ...]).
    # ملف ساعتين بيطلّع آلاف السطور؛ إشارة لكل سطر = آلاف العبورات بين الخيوط،
    # فبنجمّعهم: 25 سطر أو 0.1 ثانية، أيهما أسبق، والباقي قبل file_done.
    partial = QtCore.Signal(str, object)
    message = QtCore.Signal(str, object, str)
    watch_deferred = QtCore.Signal(str, str)
    all_done = QtCore.Signal(bool, int, int)           # اتلغى؟، عدد الفاشل، عدد الناجح
    # وقفة مؤقتة: الرقم اللي وقف عنده (1-based)، العدد الكلي، اسم الملف اللي بعده.
    # الوقفة مش إلغاء: اللي خلص خلص، والباقي مستني في القايمة.
    paused = QtCore.Signal(int, int, str)

    def __init__(self, engine, queue, settings, *, watch_signature=None):
        super().__init__()
        self.engine = engine
        self.queue = list(queue)
        self.settings = dict(settings)
        # إعدادات لكل ملف على حدة (لغة الملف من «قبل البدء») — من غير ما نلمس
        # منطق التفريغ نفسه: بنبعت قاموس إعدادات مكمّل لـprocess_one.
        self.per_file = {}
        self.job = engine.new_job()
        self._pause = threading.Event()
        self.watch_signature = watch_signature
        self._pending = {}
        self._pending_at = {}

    PARTIAL_CUES = 25
    PARTIAL_SECONDS = 0.1

    def _cue(self, path, start, end, text):
        """تجميع السطور الحية وإرسالها دفعة واحدة."""
        self._pending.setdefault(path, []).append((start, end, text))
        last = self._pending_at.get(path, 0.0)
        if (len(self._pending[path]) >= self.PARTIAL_CUES
                or time.time() - last >= self.PARTIAL_SECONDS):
            self._flush_cues(path)

    def _flush_cues(self, path):
        cues = self._pending.pop(path, [])
        self._pending_at[path] = time.time()
        if cues:
            self.partial.emit(path, cues)

    def cancel(self):
        self.job["cancel"].set()

    def pause(self):
        """وقفة عند حدود الملف، مش في نصه: الملف الجاري بيكمّل، واللي بعده ما يبدأش."""
        self._pause.set()

    def _still_ready(self, path):
        try:
            if check_input(path, self.watch_signature):
                return True
        except OSError as error:
            self.watch_deferred.emit(path, str(error))
        else:
            self.watch_deferred.emit(path, "")
        return False

    def _video_track(self, video):
        """إجابة ffprobe للملف: True/False، أو None لو المحرك ما قدرش يقول."""
        try:
            return self.engine.video_track(video)
        except Exception:
            return None

    @QtCore.Slot()
    def run(self):
        engine = self.engine
        cancelled, failures, successes = False, 0, 0
        # الدفعة بتملك الموديل: بيتحمّل مرة واحدة للقايمة كلها، وبيتحرر هنا
        batch = engine.begin_batch()
        try:
            total = len(self.queue)
            for index, video in enumerate(self.queue, 1):
                if self.job["cancel"].is_set():
                    cancelled = True
                    break
                if self._pause.is_set():
                    # الوقفة بتتحسب قبل ما الملف يبدأ: مفيش ملف اتبهدل،
                    # ومفيش ملف اتشال من القايمة.
                    self.paused.emit(index - 1, total, os.path.basename(video))
                    break
                name = os.path.basename(video)
                # ffprobe بياخد لحد ٣٠ ثانية على ملف بطيء أو تالف، وكان
                # بيتنادى من خيط الواجهة في start_batch قبل ما الخيط يبدأ -
                # مرة لكل ملف في الدفعة، والنافذة بتقول «مش بيستجيب».
                # هنا في الخيط، وقبل أول رسالة مرحلة، فالخطة بتتبني على
                # اللي اتقاس - و«مش عارف» بتوصل على إنها كده مش على إنها نعم.
                self.file_planned.emit(video, self._video_track(video))
                self.file_started.emit(index, total, name)
                # بنصوّر مجلد الخرج قبل الملف: لو التفريغ وقع بعد ما كتب
                # ترجمة جزئية، الفرق ده هو الدليل إن فيه ملف اتحفظ فعلاً.
                before = _srt_names(_output_dir(engine))
                settings = dict(self.settings)
                override = (self.per_file or {}).get(video)
                if override:
                    settings.update(override)

                def on_status(value, _video=video):
                    rendered = _text(value)
                    self.message.emit(_video, value, rendered)
                    self.status.emit(rendered)

                try:
                    if self.watch_signature is not None:
                        if not self._still_ready(video):
                            break
                        space = engine.preflight([video], self.settings)
                        if not space["enough"]:
                            failures += 1
                            self.file_failed.emit(video, tr("watch_low_space") %
                                                  (space["needed_gb"], space["free_gb"]), {})
                            break
                        if not self._still_ready(video):
                            break  # Preflight may have taken time; don't read a changed copy.
                    srt, txt, extras, rows = engine.process_one(
                        video, settings, self.job, on_status,
                        lambda percent, eta, note, busy=False: self.progress.emit(
                            int(percent or 0), eta, _text(note), bool(busy)),
                        on_cue=lambda start, end, text, path=video: self._cue(path, start, end, text),
                        batch=batch)
                    if (self.watch_signature is not None and (rows or srt)
                            and (not srt or not os.path.isfile(srt))):
                        raise RuntimeError(tr("watch_missing_output"))
                except engine.Cancelled:
                    cancelled = True
                    engine.log("Cancelled: " + video)
                    break
                except Exception as error:
                    failures += 1
                    engine.log_exception("Failed: " + video)
                    try:
                        message = engine.friendly_error(error)
                    except Exception:
                        message = str(error)
                    info = {}
                    fresh = sorted(_srt_names(_output_dir(engine)) - before)
                    if fresh:
                        info["partial_srt"] = os.path.join(
                            _output_dir(engine), fresh[-1])
                    self.file_failed.emit(video, str(message)[:300], info)
                else:
                    self._flush_cues(video)
                    if not rows and not srt:
                        self.file_done.emit(video, "", "", 0,
                                            {"extras": list(extras or []), "state": filestate.NO_SPEECH})
                        continue
                    engine.log("Done: %s and %s" % (srt, txt))
                    info = {"extras": list(extras or []), "auto": None,
                            "state": filestate.DONE, "errors": []}
                    # التفريغ ممكن ينتهي من غير استثناء وهو مبتور. الحكم
                    # بيتقرا من تقرير المحرك، والحالة تقوله للمستخدم.
                    tail = engine.completeness_for(srt)
                    suspect = str(tail.get("verdict") or "") == "suspect"
                    if suspect:
                        info["tail"] = {"last_end": tail.get("last_end"),
                                        "duration": tail.get("duration"),
                                        "tail_gap": tail.get("tail_gap")}
                    if suspect and settings.get("auto_flow"):
                        # التفريغ اللي واقف بدري ما بيكمّلش لترجمة وحرق: الشغل
                        # اللي بعده بيتبني على نص ناقص، والحرق بيحرق نقص.
                        # الحالة بتقول «راجع الآخر» وبتسيب الملف للتصليح
                        engine.log("Automatic next steps skipped: the transcript ends "
                                   "well before the end of the file - check the tail "
                                   "before translating or burning")
                    if settings.get("auto_flow") and not suspect:
                        # نفس ترتيب تاب التفريغ في Tk: ترتيب السطور، وبعدين ترجمة، وبعدين حرق
                        try:
                            info["auto"] = engine.auto_after(
                                video, srt, settings, on_status, self.job)
                        except engine.Cancelled:
                            cancelled = True
                            engine.log("Cancelled: " + video)
                            break
                        except EngineNotAvailable as error:
                            # المحرك اللي المستخدم اختاره مش قادر يشتغل: الملف
                            # بيفشل ويقول السبب، والدفعة بتقف — كل ملف جاي
                            # هيفشل بنفس السبب، والاستبدال الصامت بمحرك تاني
                            # هو نفس الضرر اللي الفتحة دي كانت بتعمله.
                            failures += 1
                            # النص اللي اتفرّغ موجود، والفشل بيقوله: الصف اللي
                            # بيقول «المحرك مش قادر» وبس بيخلّي اللي بيقرا
                            # يفكر إن مفيش حاجة اتكتبت.
                            self.file_failed.emit(video, str(error)[:300],
                                                {"engine_stopped": True,
                                                 "partial_srt": srt})
                            break
                        except Exception as error:
                            # السلسلة وقعت في النص: التفريغ سليم، والخطوات اللي
                            # بعده ما اتعملتش. الحالة تقول كده بدل «تم» وخلاص.
                            engine.log_exception("Automatic next steps failed: " + video)
                            info["state"] = filestate.DONE_WITHOUT_TRANSLATION_AND_BURN
                            info["errors"] = [{"step": "auto",
                                               "message": str(error)[:300]}]
                        if info["auto"]:
                            srt = info["auto"].get("srt") or srt
                            # الحالة بتروح للواجهة مع الملف: تم / من غير ترجمة /
                            # من غير حرق / فشل، ومعاها رسالة الخطأ الحقيقية
                            info["state"] = (info["auto"].get("state")
                                             or filestate.DONE)
                            info["errors"] = list(info["auto"].get("errors") or [])
                    # حالة الخطوات التلقائية بتتحفظ جنب الحالة النهائية، عشان
                    # ملف مبتور اتخطّت ترجمته يبان فيه الاتنين مش واحد بس.
                    info["auto_state"] = info["state"]
                    if info.get("tail"):
                        info["state"] = filestate.DONE_CHECK_TAIL
                    # النجاح بيتعدّ هنا، مش قبل السلسلة: ملف وقفت سلسلته ما
                    # وصّلش لآخرها، وحسابه نجاح في مكان وفشل في مكان تاني
                    # بيسيب الدفعة تقول حاجتين متضادتين عن ملف واحد.
                    successes += 1
                    self.file_done.emit(video, srt, txt, int(rows), info)
        except BaseException:
            # BaseException مش Exception: SystemExit أو أي حاجة تانية كانت بتطلع
            # من الخيط وتسيب Qt بيمسح QThread وهو شغال (abort للتطبيق كله)
            engine.log_exception("Worker crashed")
            failures += 1
        finally:
            batch.close()
            self.all_done.emit(cancelled, failures, successes)


class _TaskContext:
    """اللي بيوصل لدالة الشغل: إشارة إلغاء + طرق لإبلاغ الواجهة (thread-safe)."""

    def __init__(self, cancel, status, progress):
        self.cancel = cancel
        self._status = status
        self._progress = progress

    def status(self, text):
        self._status.emit(_text(text))

    def progress(self, percent, note="", busy=False):
        self._progress.emit(int(percent or 0), _text(note), bool(busy))


class _TaskObject(QtCore.QObject):
    status = QtCore.Signal(str)
    progress = QtCore.Signal(int, str, bool)
    result = QtCore.Signal(object)
    failed = QtCore.Signal(str)
    cancelled = QtCore.Signal()
    finished_all = QtCore.Signal()

    def __init__(self, func, cancel_event, on_error, run_id=None):
        super().__init__()
        self.func, self.cancel_event, self.on_error = func, cancel_event, on_error
        # السياق بيتاخد هنا (الخيط الرئيسي) ويتحط في الخيط التاني وقت التشغيل:
        # من غير كده السبب بيتقطع عند حدود الخيط، وسؤال «الصف مش ظهر» يبقى بلا إجابة
        self.context = events.context()
        self.run_id = run_id or secrets.token_hex(4)
        self.kind = getattr(func, "__name__", "task")

    @QtCore.Slot()
    def run(self):
        events.adopt(self.context)
        events.bind(run=self.run_id)
        started = time.monotonic()
        try:
            events.emit("run.start", {"kind": self.kind})
            step = events.span(self.kind)
            step.__enter__()
        except Exception:
            step = None
        ok = False
        ctx = _TaskContext(self.cancel_event, self.status, self.progress)
        try:
            value = self.func(ctx)
        except BaseException as error:               # الخيط لازم ما يموتش بصمت
            if self.cancel_event.is_set():
                self.cancelled.emit()
            else:
                try:
                    message = self.on_error(error) if self.on_error else str(error)
                except Exception:
                    message = str(error)
                self.failed.emit(str(message)[:300])
        else:
            ok = True
            self.result.emit(value)
        finally:
            # الحدث في finally ما ينفعش يمنع finished_all: خيط بيتقفل من غير
            # الإشارة دي بيسيب الـrunner معلّق للأبد
            try:
                if step is not None:
                    step.__exit__(None, None, None)
                events.emit("run.end", {"ok": ok,
                                        "ms": int((time.monotonic() - started) * 1000)})
                events.emit("action.end", {"kind": self.kind, "ok": ok,
                                           "ms": int((time.monotonic() - started) * 1000)})
            except Exception:
                pass
            self.finished_all.emit()


class TaskRunner(QtCore.QObject):
    """بيشغّل دالة واحدة في خيط. إشارات: status/progress/result/failed/cancelled ثم finished."""

    status = QtCore.Signal(str)
    progress = QtCore.Signal(int, str, bool)
    result = QtCore.Signal(object)
    failed = QtCore.Signal(str)
    cancelled = QtCore.Signal()
    finished = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._thread = None
        self._task = None
        self.cancel_event = threading.Event()

    def is_running(self):
        return self._thread is not None

    def start(self, func, on_error=None, run_id=None):
        """run_id هو attempt_id بتاع الطابور لما يكون معروف؛ من غيره واحد بيتولّد."""
        if self._thread is not None:
            return False
        self.cancel_event = threading.Event()
        self._thread = track_thread(QtCore.QThread())
        # لفتة المستخدم: معرّف واحد بيربط كل حدث بيحصل بسببها، والـrun بيتولد منه
        before = events.bind(action=secrets.token_hex(4))
        try:
            events.emit("action.start", {"kind": getattr(func, "__name__", "task")})
        except Exception:
            pass      # سجل واقع ما يمنعش تشغيل
        try:
            self._task = _TaskObject(func, self.cancel_event, on_error, run_id=run_id)
        finally:
            events.unbind(before)
        self._task.moveToThread(self._thread)
        self._thread.started.connect(self._task.run)
        self._task.status.connect(self.status)
        self._task.progress.connect(self.progress)
        self._task.result.connect(self.result)
        self._task.failed.connect(self.failed)
        self._task.cancelled.connect(self.cancelled)
        # مباشر: نفس سبب TranscribePage (الواجهة ممكن تكون واقفة في wait وقت القفل)
        self._task.finished_all.connect(self._thread.quit, QtCore.Qt.DirectConnection)
        self._thread.finished.connect(self._cleanup)
        self._thread.start()
        return True

    def cancel(self):
        self.cancel_event.set()

    def wait(self, timeout_ms=8000):
        thread = self._thread
        if thread is None:
            return True
        done = thread.wait(timeout_ms)
        QtCore.QCoreApplication.processEvents()
        return bool(done)

    def _cleanup(self):
        task, thread = self._task, self._thread
        if task is not None:
            task.deleteLater()
        release_thread(thread)
        self._task = None
        self._thread = None
        self.finished.emit()
