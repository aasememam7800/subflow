# -*- coding: utf-8 -*-
"""ضغط عشوائي على الصفحات التلاتة (تفريغ/ترجمة/حرق) بمحرك مزيّف: تشغيل وإلغاء وتبديل لغة/ثيم/صفحة أثناء الشغل.
التشغيل:  SEED=3 N=80 python tests/stress_qt.py      (بيطبع "iterations ok: True" لو مفيش مشاكل)
كشف كراش QThread حقيقي واتصلّح في 3.4.36، فشغّله بعد أي تعديل في worker.py أو pages*.py.
"""
import os, sys, time, random, tempfile, threading
os.environ["QT_QPA_PLATFORM"]="offscreen"
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0,ROOT); sys.path.insert(0,os.path.join(ROOT,"tests"))
from test_qt import FakeEngine, wait_until
from test_qt_phase2 import make_srt, make_video
from PySide6 import QtWidgets, QtCore
import i18n
from subflow_qt import theme
from subflow_qt.window import MainWindow
msgs=[]; QtCore.qInstallMessageHandler(lambda m,c,t: (msgs.append(t), print("QT:",t,flush=True)))
errors=[]; sys.excepthook=lambda *a: errors.append(a)
app=QtWidgets.QApplication([]); i18n.load(); i18n.set_language("ar"); theme.apply(app,False)
eng=FakeEngine({"slow.srt":"slow","slow.mp4":"slow","bad.srt":"fail","bad.mp4":"fail","slowt.mp4":"slow"}); st=eng.load_settings()
w=MainWindow(eng,st); w.show(); app.processEvents()
srts=[make_srt(name=n) for n in ("slow.srt","bad.srt","ok.srt")]
vids=[make_video(name=n) for n in ("slow.mp4","bad.mp4","ok.mp4")]
w.transcribe.add_paths([make_video(name="slowt.mp4"),make_video(name="ok2.mp4")])
random.seed(int(os.environ.get("SEED","11"))); base=threading.active_count(); started={"translate":0,"burn":0,"transcribe":0,"blocked":0}
pages={"translate":w.translate,"burn":w.burn,"transcribe":w.transcribe}
for i in range(int(os.environ.get("N","60"))):
    if i%10==0: print("iter",i,flush=True)
    name=random.choice(list(pages)); page=pages[name]
    if name=="translate": page.set_srt(random.choice(srts))
    if name=="burn": page.set_inputs(random.choice(vids),random.choice(srts))
    before=[p.is_busy() for p in pages.values()]
    page.start()
    if page.is_busy(): started[name]+=1
    elif any(before): started["blocked"]+=1
    assert sum(p.is_busy() for p in pages.values())<=1, "TWO JOBS AT ONCE"
    end=time.time()+random.uniform(0,0.12)
    while time.time()<end:
        app.processEvents(); time.sleep(0.004); r=random.random()
        if r<0.04: w.set_language(random.choice(["ar","en"]))
        elif r<0.08: w.set_dark(random.choice([True,False]))
        elif r<0.12: w.show_page(random.choice(w.pages))
        elif r<0.14:
            for q in pages.values():            # محاولة بدء تاني أثناء الشغل لازم تتجاهل
                q.start(); assert sum(p.is_busy() for p in pages.values())<=1, "TWO JOBS AT ONCE (retry)"
    if random.random()<0.7:
        for p in pages.values(): p.cancel()
    ok=wait_until(app,lambda: not (w.transcribe.is_busy() or w.transcribe.thread is not None or w.translate.is_busy() or w.translate.runner.is_running() or w.burn.is_busy() or w.burn.runner.is_running()),timeout=25)
    if not ok: print("STUCK at iter",i,name); break
else: ok=True
app.processEvents(); time.sleep(0.2)
print("iterations ok:",ok,"| starts:",started)
print("leaked threads:",threading.active_count()-base,"| excepthook:",len(errors),"| suspicious Qt msgs:",len([m for m in msgs if any(k in m for k in ('Destroyed','QThread','QObject::','crash'))]))
print("final locks:",[ (n,p.locked) for n,p in pages.items()],"| busy:",[p.is_busy() for p in pages.values()])
for e in errors[:3]: print("ERR",e[1])
