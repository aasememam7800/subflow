# -*- coding: utf-8 -*-
"""تحرير نوافذ الاختبار بعد ما تتقفل.

`close()` بيقفل النافذة بس مش بيحرّرها: الـC++ object بيفضل مسجّل في
QApplication، وكل تست بيسيب وراه نافذة كاملة بأولادها. عدّاد
`app.allWidgets()` بيطلع من 0 لـ4,700 بعد عشرين تست، والتستات اللي بعدهم
بتقعد أبطأ (3.3× في القياس) لأنها بتشتغل والآلاف لسه حيّة.

`deleteLater()` لوحده مش كفاية هنا: الحذف المؤجّل بيتنفّذ لما الـevent loop
يرجع، ومفيش loop شغّال في التشغيل ده - الأداة بتعدّي على processEvents بس،
و`processEvents` مش بيوصّل DeferredDelete. فبنبعته إحنا بعد ما نطلب الحذف.

مش بنستخدم shiboken6.delete مباشرةً لأن الحذف عبر Qt بيمشي على نفس مسار
الأولاد والـthreads اللي Qt بيمشيه في الإغلاق العادي.
"""
try:
    from PySide6 import QtCore
    HAVE_QT = True
except Exception:                 # مش كل جهاز فيه Qt، والملف بيتستورد عادي
    QtCore = None
    HAVE_QT = False


def destroy(widget):
    """يقفل الويدجت ويحرّره هو وكل أولاده. آمن لو اتقفل أو اتحرّر قبل كده."""
    if not HAVE_QT:                   # مفيش Qt يعني مفيش ويدجت يتحرّر
        return
    try:
        widget.close()
    except RuntimeError:            # الـC++ object اتحرّر خلاص
        return
    widget.deleteLater()
    QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
