# بناء SubFlow كـ exe مستقل (Windows 10/11 64-bit)

## المطلوب على جهاز البناء
- Python 3.11 (64-bit) من python.org.
- اختياري: NSIS (makensis) عشان يطلع ملف تسطيب `SubFlow_Setup_vX.exe`. من غيره بتاخد فولدر `dist\SubFlow`.
- إنترنت (لتحميل المكتبات وffmpeg أول مرة).

## الخطوات
1. فك الملفات كلها في فولدر فاضي.
2. دبل كليك على `build_exe.bat`. هو بيعمل: venv، تسطيب `requirements.txt`، تحميل ffmpeg/ffprobe في `build\tools`، تشغيل الاختبارات، PyInstaller، وبعدين NSIS لو موجود.
3. الناتج: `dist\SubFlow\SubFlow.exe` و`dist\SubFlow_Setup_v<الإصدار>.exe`.

## مهم قبل ما توزّع
- **لازم تجرّب على ويندوز نضيف من غير Python**: افتح البرنامج، فرّغ فيديو قصير، جرّب الترجمة وتصدير PDF/Word، وزرار الإضافات (demucs).
- **وقّع الملفات** (signtool) وإلا هيطلع تحذير SmartScreen.
- ffmpeg (نسخة gyan.dev essentials) رخصتها GPL: راجع شروط توزيعها مع الـexe.
- الإصدارات في `requirements.txt` هي آخر إصدارات على PyPI وقت الكتابة، ما اتجربتش مع بعض على ويندوز.
- أول تفريغ بينزّل موديل whisper من الإنترنت (مش مدمج في الـexe).

## الواجهة الجديدة (PySide6) - تجريبية
- تشغيل من الكود: `python subflow_qt_main.py` (محتاج `pip install -r requirements.txt`).
- exe تجريبي: `build_qt_exe.bat` (بعد ما تشغّل `build_exe.bat` مرة). الناتج `dist\SubFlow4\SubFlow4.exe`.
- **ما اتجرّبتش على ويندوز.** النسخة المستقرة لسه Tk (`SubFlow.exe`). التفاصيل في `DECISIONS.md`.
- اختبارات الواجهة بتشتغل من غير شاشة: `python -m unittest discover -s tests`.
