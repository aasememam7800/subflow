# -*- coding: utf-8 -*-
"""حركة الواجهة: مقياس واحد، ومنحنى واحد، واحترام «قلّل الحركة».

كل حركة في التطبيق بتخرج من هنا، عشان تبقى لغة واحدة مش كل صفحة بمزاجها:

- المدد: FAST 120ms للتغيير الصغير اللي جنب إيد المستخدم (قيمة شريط، رقم)،
  BASE 180ms لحاجة بتظهر أو بتتغيّر حالتها، SLOW 260ms لحاجة بتتحرك مسافة.
- المنحنى: OutCubic بس. سريع في الأول وبيهدى في الآخر، فالشعور إن الحاجة
  وصلت مش إنها لسه بتحاول.
- الحركة بتحمل معنى: بتلفت النظر لمكان التغيير، وبس. مفيش حركة للزينة، ومفيش
  حركة بتمنع المستخدم من إنه يشتغل (مفيش انتظار لحد ما الحركة تخلص).

«قلّل الحركة»: متغير البيئة SUBFLOW_REDUCED_MOTION (1/0) أو إعداد ويندوز
(SystemParametersInfoW). لما تكون مقللة، كل دالة هنا بتحط الحالة النهائية
فورًا وبترجع None، فالكود اللي بينادي مش محتاج يعرف.

مفيش مكتبة جديدة ومفيش تكلفة وقت الفتح: QtCore/QtWidgets بس، ومفيش أي شغل
غير لما حد يطلب حركة.
"""
import os

from PySide6 import QtCore, QtWidgets

FAST = 120
BASE = 180
SLOW = 260
CURVE = QtCore.QEasingCurve.Type.OutCubic

# SPI_GETCLIENTAREAANIMATION: إعداد ويندوز اللي بيقول «خلي الحركة تبان»
_SPI_ANIMATION = 0x1042

_reduced = None


def _system_reduced():
    """ويندوز: هل المستخدم قافل حركة الواجهة؟ لو مش عارفين، نفترض إنها مفتوحة."""
    try:
        import ctypes
        enabled = ctypes.c_int(1)
        ok = ctypes.windll.user32.SystemParametersInfoW(_SPI_ANIMATION, 0,
                                                        ctypes.byref(enabled), 0)
        if ok:
            return not bool(enabled.value)
    except Exception:
        pass
    return False


def reduced_motion():
    """هل نقلل الحركة؟ متغير البيئة الأول (وبيتحفظ)، وبعده إعداد النظام."""
    global _reduced
    if _reduced is None:
        flag = os.environ.get("SUBFLOW_REDUCED_MOTION", "").strip().lower()
        if flag in ("1", "true", "yes", "on"):
            _reduced = True
        elif flag in ("0", "false", "no", "off"):
            _reduced = False
        else:
            _reduced = _system_reduced()
    return _reduced


def forget():
    """ينسى القرار المحفوظ: الاختبارات بتغيّر المتغير وتحتاج قراءة جديدة."""
    global _reduced
    _reduced = None


def _effect(widget):
    effect = widget.graphicsEffect()
    if not isinstance(effect, QtWidgets.QGraphicsOpacityEffect):
        effect = QtWidgets.QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
    return effect


def _run(widget, animation, done=None):
    """يشغّل الحركة ويحافظ على مرجعها على الودجت نفسه (مش قايمة عامة)."""
    widget._motion = animation
    if done:
        animation.finished.connect(done)
    animation.start()
    return animation


def fade_in(widget, duration=BASE):
    """الودجت يظهر من شفاف لكامل. بيرجّع الحركة، أو None لو الحركة مقللة."""
    if reduced_motion() or duration <= 0:
        return None
    effect = _effect(widget)
    effect.setOpacity(0.0)

    def finish():
        # التأثير بيتشال في الآخر: طبقة الشفافية بتخلّي Qt يرسم الودجت في صورة،
        # وسيبها شغالة بعد الحركة تكلفة على كل رسم من غير أي فايدة.
        widget.setGraphicsEffect(None)

    animation = QtCore.QPropertyAnimation(effect, b"opacity", widget)
    animation.setDuration(int(duration))
    animation.setStartValue(0.0)
    animation.setEndValue(1.0)
    animation.setEasingCurve(CURVE)
    return _run(widget, animation, finish)


def settle(widget, dx=10, duration=SLOW):
    """الودجت يستقر في مكانه: كان مزيح dx بكسل ورجع.

    بنحرّك الهوامش مش الموضع: الـlayout هو اللي بيملك الموضع، وأي حركة على pos
    بتتصلّح في أول relayout فتبان مقطوعة.
    """
    if reduced_motion() or duration <= 0:
        return None
    margins = widget.contentsMargins()
    top, bottom, right = margins.top(), margins.bottom(), margins.right()
    animation = QtCore.QVariantAnimation(widget)
    animation.setDuration(int(duration))
    animation.setStartValue(float(dx))
    animation.setEndValue(0.0)
    animation.setEasingCurve(CURVE)
    animation.valueChanged.connect(
        lambda value: widget.setContentsMargins(int(value), top, right, bottom))
    return _run(widget, animation)


def progress(bar, value, duration=FAST):
    """قيمة شريط التقدم توصل بالحركة بدل ما تنطّ.

    لو الحركة السابقة لسه شغالة بنوقفها: القفزة من رقم لرقم أوضح من تراكم
    حركتين على نفس الشريط.
    """
    target = int(value)
    if reduced_motion() or duration <= 0:
        bar.setValue(target)
        return None
    running = getattr(bar, "_motion", None)
    if running is not None:
        running.stop()
    animation = QtCore.QPropertyAnimation(bar, b"value", bar)
    animation.setDuration(int(duration))
    animation.setStartValue(bar.value())
    animation.setEndValue(target)
    animation.setEasingCurve(CURVE)
    return _run(bar, animation)
