# -*- coding: utf-8 -*-
"""سطور إغلاق البرنامج، اللي بتخلي «قفل» يتقاس بدل ما يتوصف.

خمس حقائق، كل واحدة سطر: إن القفل اتطلب، وإن الحوار ظهر وعلى أنهي أزرار،
وإن الجواب كان إيه، وإن العامل اتطلب منه يقف، وبعد الحلقة ما اشتغلت: النافذة
كانت ظاهرة ولا لأ، والعملية عايشة ولا لأ، وبعد كام مللي من الجواب.

كل دالة هنا بتعمل حاجة واحدة لما يكون فيه ملف جلسة مفتوح، ومابتغيّرش أي
سلوك: مفيش فرع، مفيش قيمة راجعة، ومفيش حاجة بتظهر للمستخدم.
"""
import time

import events

# وقت الجواب، عشان آخر سطر يقيس منه. في الموديول مش في النافذة: الحلقة
# بتخلص بعد ما النافذة تكون خلصت، واللي بيقرا محتاج الرقم مش الكائن.
_ANSWERED_AT = [0.0]


def _emit(name, data):
    if not events.is_on():
        return False
    try:
        events.emit(name, data)
        return True
    except Exception:
        # سطر ضاع مايوقفش قفل البرنامج
        return False


def requested(origin, control="MainWindow"):
    """القفل اتطلب منين: window_control (زر X)، أو tray، أو system (خروج النظام).

    و`control` اسم اللي طلبه: فيه تلات أزرار قفل حقيقية (LogDialog،
    PreflightDialog، SetupPanel) غير قفل النافذة الرئيسية، وجلسة واحدة بتقفل
    التلاتة تقدر تثبت التلات معرّفات لو كل قفل قال اسمه.
    """
    _ANSWERED_AT[0] = 0.0
    return _emit("close.requested", {"origin": str(origin or "window_control"),
                                     "control": str(control or "MainWindow")})


def modal(shown, buttons):
    """الحوار ظهر ولا لأ، وعلى أنهي أزرار فعلًا."""
    return _emit("close.modal", {"shown": bool(shown), "buttons": str(buttons or "")})


def answer(yes):
    _ANSWERED_AT[0] = time.time()
    return _emit("close.answer", {"yes": bool(yes)})


def worker_stop(asked, at_ms):
    return _emit("close.worker_stop", {"asked": bool(asked), "at_ms": int(at_ms)})


def state_after_loop(window=None, process_alive=True):
    """بعد ما الحلقة تشتغل: النافذة ظاهرة؟ العملية عايشة؟ بعد كام مللي من الجواب؟"""
    answered = _ANSWERED_AT[0]
    elapsed = int((time.time() - answered) * 1000) if answered else -1
    visible = None
    if window is not None:
        try:
            visible = bool(window.isVisible())
        except Exception:
            visible = None
    return _emit("close.state_after_loop", {"window_visible": visible,
                                            "process_alive": bool(process_alive),
                                            "ms_since_answer": elapsed})
