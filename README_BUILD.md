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

## تشغيل الاختبارات محليًا (Linux / Bash)
المشغّل بيرفض أي بايثون غير 3.11، لأن ده اللي Windows CI بيشغّل عليه. السكربت
`tools/py311.sh` بيعمل البيئة مرة واحدة وبيطبع مسار المفسّر، وبعدها أي تشغيل
بيستخدم نفس المسار من غير ما يعيد التثبيت. محتاج `uv` متثبت.

```bash
PY=$(tools/py311.sh)
QT_QPA_PLATFORM=offscreen "$PY" tools/run_tests.py
```

لاختبار ملفات محددة، زوّد مساراتها في آخر الأمر. البيئة بتتخزن في
`~/.cache/subflow-py311` مش في `/tmp`، عشان تفضل موجودة بعد إعادة التشغيل.
التشغيل ده محلي ومش بديل لاختبار Windows أو نسخة FFmpeg المحددة في CI.

### Folder watch (Qt)

On **Transcribe**, choose a folder under **Folder watch**, wait for **Watching**, then drop supported audio or video files directly into it. Files already present at the first successful scan after enabling the watch (or relaunching SubFlow) are ignored, and subfolders aren't scanned. The selected folder and polling interval are remembered. Jobs use the current Transcribe options, including any automatic translation and burn settings, but do not open the output folder or consume the manual queue.

The watch polls every 5 seconds by default. **Check folder every** also offers 2, 10, 30, or 60 seconds. For a network share, start at 30 seconds or longer. Polling does not depend on SMB change notifications, but SMB and Windows removal/reconnect still need acceptance testing. A file must be non-empty, unchanged in size and modification time for at least 10 seconds across at least three checks, and readable immediately before conversion. Slow polling adds to that wait. A writer that pauses longer than the settling window can still fool a metadata check. For large or intermittent transfers, copy under a temporary extension (for example `episode.mp4.part`), then rename to the final media filename once complete.

Closing the window while the watch is set keeps SubFlow in the system tray. Use **Open SubFlow** to restore it, or **Quit SubFlow** to stop. When no system tray is available, leave the window open. This is not a login service: it does not watch while SubFlow is quit. **Watch activity** in the Transcribe card, App menu, or tray records each detected media arrival, including failures, partial results, cancellation, and interruptions. After an interruption, check Output before retrying. Use the manual queue to retry a file already present. **Stop watch** stops new and waiting work but does not cancel a conversion already in progress.
