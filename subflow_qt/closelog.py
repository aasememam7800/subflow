# -*- coding: utf-8 -*-
"""سطور إغلاق البرنامج، اللي بتخلي «قفل» يتقاس بدل ما يتوصف.

ست حقائق، كل واحدة سطر: إن القفل اتطلب ومن أنهي زر، وإن الحوار ظهر وعلى أنهي
أزرار، وإن الجواب كان إيه، وإن العامل وقف - امتى اتطلب، وامتى وقف، وكام استنى -
وإن القفل كان اضطراري وليه، وبعد الحلقة ما اشتغلت: كود الخروج وبعد كام مللي من
الجواب.

الحقيقة الخامسة (close.forced) مش بتتقرا من غياب اللي قبلها: قفل اضطراري
ماكتبش close.worker_stop، وسطر ضاع ماكتبش برضه، فالحالتين بيتشبهوا في السجل.
عشان كده القفل الاضطراري ليه سطره هو، وبيتكتب قبل الخروج.

الحقول اللي بقت وقت (requested_at_ms، stopped_at_ms) اتسمّت بالاسم اللي يقول
إنها وقت، والمدة الوحيدة بينهم هي waited_ms. السجل اللي قبل التسمية دي فيه
at_ms وكانت مدة في الأول ووقت بعدين، فبيتقري على حسب تاريخه.

كل دالة هنا بتعمل حاجة واحدة لما يكون فيه ملف جلسة مفتوح، ومابتغيّرش أي
سلوك: مفيش فرع، مفيش قيمة راجعة، ومفيش حاجة بتظهر للمستخدم.
"""
import json
import os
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


def dialog_closed(control):
    """حوار اتقفل. ده مش طلب قفل للبرنامج، فله سطر لوحده."""
    return _emit("close.dialog", {"control": str(control or "")})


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


def worker_stop(requested_at_ms, stop_at=None):
    """العامل وقف: امتى اتطلب، وامتى وقف، وكام استنى، وبكام من الجواب.

    - requested_at_ms: الوقت اللي اتطلب فيه القفل. وقت، مش مدة.
    - stopped_at_ms: الوقت اللي العامل وقف فيه فعلًا. وقت، مش مدة.
    - waited_ms: اللي بين الاتنين، وهو المكان الوحيد اللي فيه مدة. لو ساعة
      الجهاز رجعت لورا بيطلع بالسالب، والسالب هو اللي بيتكتب: تصفيره كان
      هيخلي قفل طويل يبان سريع، والغلط المخفي أسوأ من الغلط الظاهر.
    - clock_backwards: الساعة رجعت في الفترة دي، عشان اللي بيقرا السالب يعرف
      إنه ساعة رجعت، مش حساب غلط.
    - since_answer_ms: من الجواب لحد ما وقفوا، بنفس مرجع ms_since_answer في
      close.state_after_loop، فالرقمين بيتقارنوا على طول. -1 يعني مفيش جواب
      (قفل من غير سؤال)، زي نفس الحالة في السطر التاني.
    """
    stop_at = time.time() if stop_at is None else float(stop_at)
    requested_at_ms = int(requested_at_ms)
    stopped_at_ms = int(stop_at * 1000)
    waited_ms = stopped_at_ms - requested_at_ms
    answered = _ANSWERED_AT[0]
    since_answer = int((stop_at - answered) * 1000) if answered else -1
    return _emit("close.worker_stop", {"requested_at_ms": requested_at_ms,
                                       "stopped_at_ms": stopped_at_ms,
                                       "waited_ms": waited_ms,
                                       "clock_backwards": waited_ms < 0,
                                       "since_answer_ms": since_answer})


def forced(reason, requested_at_ms, stop_at=None):
    """قفل اضطراري: العملية بتخرج والشغل لسه شغال، والسطر بيقول ليه.

    غياب close.worker_stop مش دليل على قفل اضطراري: اللي بيقرا السجل مش عارف
    يفرّق بين «اتقفل غصب» و«السطر مااتكتبش». فالحالة دي ليها سطرها، وبيتكتب
    قبل الخروج عشان يبقى على القرص.

    - reason: مين اللي اضطر يقفل - "user" (ضغط «اقفل دلوقتي»)، "no_answer"
      (السؤال مالوش رد)، "nobody_to_ask" (قفل مالوش حد يجاوبه، زي قفل برمجي
      أو من التاب). كلهم معناهم واحد: مفيش جواب «استنى» واخدناه.
    - requested_at_ms / stopped_at_ms / waited_ms / clock_backwards /
      since_answer_ms: نفس معانيها في close.worker_stop.
    """
    stop_at = time.time() if stop_at is None else float(stop_at)
    requested_at_ms = int(requested_at_ms)
    stopped_at_ms = int(stop_at * 1000)
    waited_ms = stopped_at_ms - requested_at_ms
    answered = _ANSWERED_AT[0]
    since_answer = int((stop_at - answered) * 1000) if answered else -1
    return _emit("close.forced", {"reason": str(reason or ""),
                                  "requested_at_ms": requested_at_ms,
                                  "stopped_at_ms": stopped_at_ms,
                                  "waited_ms": waited_ms,
                                  "clock_backwards": waited_ms < 0,
                                  "since_answer_ms": since_answer})


def state_after_loop(exit_code=0):
    """الحلقة خلصت. الرقم الوحيد اللي نقدر نقوله هنا: بعد كام مللي من الجواب.

    النافذة ظاهرة ولا لأ مابتتقاسش هنا: الحلقة بتبقى قفلت النافذة خلاص، فأي
    قراءة بعدها بتقول False في كل قفل عادي. والعملية عايشة؟ عملية مش بتشهد
    على موتها - الجلسة اللي بعدها هي اللي تقول، وده اللي report_previous
    بيعمله. ms_since_answer = -1 معناها إن الجواب ماوصلش أصلًا.
    """
    answered = _ANSWERED_AT[0]
    elapsed = int((time.time() - answered) * 1000) if answered else -1
    return _emit("close.state_after_loop", {"exit_code": int(exit_code),
                                            "ms_since_answer": elapsed})


def report_previous(logs_root, current_session=""):
    """الجلسة اللي قبل دي: قفلت وهي بتقول، ولا اتقطعت؟

    ده السطر اللي بيقدر يقول إن البرنامج مات: الجلسة اللي بعدها بتقرا اللي
    قبلها، لأن العملية نفسها مابتشهدش على موتها.
    """
    try:
        sessions = sorted(name for name in os.listdir(logs_root)
                          if os.path.isdir(os.path.join(logs_root, name)))
    except OSError:
        return False
    sessions = [name for name in sessions if name != current_session]
    if not sessions:
        return False
    previous = sessions[-1]
    folder = os.path.join(logs_root, previous)
    # كل أجزاء الأحداث: السطر ممكن يكون في events.1.jsonl بعد التدوير
    parts = sorted(name for name in os.listdir(folder)
                   if name == "events.jsonl" or (name.startswith("events.") and name.endswith(".jsonl")))
    if not parts:
        return False
    last = ""
    closed = False
    ended = False
    for part in parts:
        try:
            with open(os.path.join(folder, part), encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        record = json.loads(line)
                    except ValueError:
                        continue
                    last = record.get("ev") or last
                    if record.get("ev") == "close.state_after_loop":
                        closed = True
                    elif record.get("ev") == "session.end":
                        ended = True
        except OSError:
            return False
    # نسخة شغالة دلوقتي مالهاش session.end كمان، فغيابه لوحده مش دليل موت:
    # لازم مفيش قفل ومفيش نهاية جلسة، والاتنين مع بعض
    if closed or ended:
        return False
    return _emit("close.previous_unclean", {"session": previous, "last_ev": last})
