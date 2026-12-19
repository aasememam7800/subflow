# حالة القياس على الفرع feat/capability-checks

آخر تحديث: 2026-12-20، 00:10 (EET). الفرع `recut` مبني على
`bfc5e85595d12c6501ee1e654384626cc7f4a83b` (شكل المعرّف الجديد: 199 معرّف).

## اللي خلص

**191 من 199** معرّف بقى وراه فحص آلي، وكل فحص بيثبت معرّف واحد بس، فعدد
الفحوصات المختلفة = 191 كمان. كل معرّف ليه اسم تأكيد خاص بيه
(`file::Class::test_<member>`)، والفشل بيسمّي المعرّف مش العائلة.

199 معرّف على السطح، 191 بفحص آلي، 8 بشخص بس، البوابة بتخرج 0.
230 اختبار في `test_capability_*.py`، فيهم حرّاس مش متسجّلين على معرّف.

| الصف | الأعضاء | الملف |
|---|---|---|
| family.subs | 11 | tests/test_capability_engine_subs.py |
| family.export | 7 | tests/test_capability_engine_export.py |
| family.translate | 10 | tests/test_capability_engine_translate.py |
| family.tm | 7 | tests/test_capability_engine_tm.py |
| family.paths | 8 | tests/test_capability_engine_paths.py |
| family.models | 7 | tests/test_capability_engine_models.py |
| family.settings | 10 | tests/test_capability_engine_settings.py |
| family.music | 7 | tests/test_capability_engine_music.py |
| family.burn | 8 | tests/test_capability_engine_burn.py |
| family.check | 2 | tests/test_capability_engine_check.py |
| family.find | 6 | tests/test_capability_window_lines.py |
| family.shift | 2 | tests/test_capability_window_lines.py |
| family.rowfilters | 3 | tests/test_capability_window_lines.py |
| family.filetypes | 8 | tests/test_capability_window_filetypes.py |
| family.exportui | 5 | tests/test_capability_window_export.py |
| family.logui | 1 | tests/test_capability_window_logui.py |
| family.glossaryui | 10 | tests/test_capability_window_tools.py |
| family.musicui | 1 | tests/test_capability_window_music.py |
| family.editor | 9 | tests/test_capability_window_editor.py |
| family.burnstyle | 8 | tests/test_capability_window_burnstyle.py |
| family.queue | 16 | tests/test_capability_window_queue.py |
| family.run | 9 | tests/test_capability_window_run.py |
| family.preview | 7 | tests/test_capability_window_preview.py |
| family.settingsui | 15 | tests/test_capability_window_settingsui.py |
| family.presets | 5 | tests/test_capability_window_presets.py |
| family.preflight | 15 | tests/test_capability_window_preflight.py |

## الطفرة: إمتى الأخضر مشكلة

كل عائلة اتجرّبت بطفرة بتكسر السلوك اللي بتدّعي عليه، والاختبار اللي بيخصّ
العضو ده بيبقى أحمر. **الطفرة اللي بتفضل خضراء معناها إن الطفرة غلط، مش إن
الفحص قوي.** ده حصل مرتين في ليلة واحدة، والاتنين اتكشفوا من نفس السؤال:
«الفحص بيمشي منين؟»

- **الستايل (family.burnstyle).** أول طفرة كانت في `style_from_settings`،
  والبانل ما بينادي عليهاش. البانل بيكتب الستايل من عناصره هو، فالسطر اللي
  بيتكسره الطفرة مش على الطريق. الطفرة الصح كانت في `BurnSettings.style()`.
- **الدنويز (family.settingsui).** أول طفرة كانت في
  `self.settings["denoise"]` عند `pages.py:568`، وده ميثود تانية غير اللي
  المفتاح بينادي عليها. المفتاح بيمشي من `_save_flag` عند `pages.py:1314`،
  والطفرة هناك هي اللي بتوخّر `test_ui_control_denoise_cb` أحمر.

- **مفتاح مقفول (family.preflight، `demucs_cb`).** المفتاح ده مقفول لحد ما
  حزمة المزيكا تبقى `ready` (`pages_music.py:117`). أول فحص بيدوس عليه من غير
  ما يقول للمحرك `ready` بيمشي على عنصر ميّت: الضغطة ما بتعملش حاجة، والفحص
  اللي بيسأل «اتغير؟» بيفشل، واللي بيسأل سؤال ضعيف كان هيعدّي وهو بيقيس
  حاجة مش شغالة. الحل إن الفحص يجهّز الحالة اللي العنصر بيشتغل فيها الأول،
  وبعدين يدوس. ونفس الحكاية لأي عنصر مخفي أو مقفول أو معطّل حسب حالة.

الطريقة اللي بتنفع: قبل ما تكتب الطفرة، امشي على الطريق من العنصر لحد اللي
الفحص بيقراه، وبعدين اكسر السطر اللي على الطريق ده بالتحديد. لو الطفرة عدّت،
ما تعتبرهاش تأكيد — دوّر على السطر الصح. وقبل ما تدوس، اسأل: العنصر ده شغال
دلوقتي ولا محتاج حالة؟

## علامة غلط، والغلط مفيد

`font_box` و`precise_cb` اتعلّموا عندي كـ«اسم واحد لعنصرين»، والكود فعلًا فيه
اتنين: `pages.py:48 TranscribePage` و`pages_tools.py:742 BurnPage`. بس مفيش
حاجة في التطبيق بتبني الكلاسين دول: اللي بيبنيها هي اختبارات قديمة
(`tests/test_qt.py:779`, `tests/test_qt_workspace_queue.py:117`,
`tests/test_qt_workspace_language_settings.py:83`). يعني العنصر التاني في
الاتنين ميّت، والعنصر الحيّ واحد، فالاسم كان صح والملاحظة كانت غلط.

الحاجة اللي تتعلّم: قبل ما تقول «الاسم ده بيتكلم عن عنصرين»، اكتب **فين
دُرت**: الملف والسطر لكل واحد، ولو لقيت واحد منهم ما بيتبنيش من التطبيق،
ده ملاحظة أهم من الاسم نفسه — ساعتها المشكلة مش في المانيفست، المشكلة إن
اختبار بيقيس كلاس محدش بيوريه.

## البوابة بتمسك الأدوات كمان

الشكل الرابع لنفس الفخ مش في الفحص ولا في الصف، في **السكربت اللي بيقصّ
الاقتباسات**. المعرّفات اللي فيها أقواس (`ui-registry:buttons[all]`،
`ui-registry:checks[pdf]`) كسرت قراءة `covers` عند أول قوس مقفول، فـ11
اقتباس اتسابوا من غير ما حد يقول. اللي مسكه: البوابة قالت 180 بدل 191.
العدد اللي بيطلع أقل من اللي انت عارفه هو إشارة، مش فرق يعدّي.

## البوابة بتقيس الشغل بتاعها كمان

البوابة (`tools/selfcheck.py`) ما بتمسكش البرنامج بس: مسكت شغلي أنا تلات
مرات في ليلة واحدة، وكل مرة كان نصف شغل مش عيب في التطبيق:

- سطر `ids:` قديم في ووك `preview` بعد ما نقلت `style` لصف تاني، فالبوابة
  قالت «الصف مش بيغطي المعرّف اللي الووك بيمشيه».
- اسم كلاس مخترع في تسجيل معرّف، فالبوابة قالت إن الاختبار مش موجود.
- نقل صف نصّه اتعمل: القايمة اتغيّرت والتسجيل لأ.

ده معنى إن البوابة تقيس المانيفست نفسه مش الكود بس: الصف اللي بيشاور على
حاجة مش موجودة أو على نصف نقل بيفشل، مش بيعدّي بهدوء.

## اللي لسه

**5 معرّفات** بشخص بس، وكل واحد بسبب مكتوب، مش «مش عارفين»:

1. `ui-control:button` — زرار إشعار التحديث. الفحص اتكتب واتشال من الفرع،
   زي `preset`: ملف `UpdateNoticeButtonTest` بيتشغّل لوحده أخضر، وبيبقى أحمر
   لما يتشغّل مع `test_capability_window_settingsui` في أي ترتيب، والسبب لسه
   مش معروف (الوضع `offer` والزرار بيتنده، والـ`question` المبدَّل بيرجّع
   `Yes`، و`_download` ما بيتندهاش). الاختبار اللي بيفشل حسب ترتيب التشغيل
   ما ينفعش يفضل على الفرع. الصف `update.notice` لسه مش على الأساس كمان،
   فأول ما يوصل ويتحل السبب، الفحص بيرجع والتسجيل بيتحط عليه.
2. `ui-control:pos` — قايمة موضع الحرق (`burnpanel.py:220`). الفحص سهل
   (`pos` ← `settings["position"]`)، بس الصف الصح `family.burnstyle` مش
   `family.queue`. بيتنقل في مراجعة التجميع.
3. `ui-control:preset` — الفحص مكتوب وبرّه الفرع لحد ما إصلاح
   `save_preset`/`_apply_preset` يوصل. لازم يترّج مرّة حمراء على الملف
   غير المصلّح، وبعدين خضراء على الإصلاح.
4. `ui-control:font_box` — اسم واحد لعنصرين مختلفين: مقياس الخط
   (`pages.py:1123`، القيم 90/100/110/125/140 وبتتحفظ في `font_scale`)
   وعائلة الخط (`pages_tools.py:799`). فحص واحد ما يقدرش يثبت الاتنين،
   والانقسام في مراجعة التجميع.
5. `ui-control:close_btn` — صف الجهاز (`window.close`): محتاج شاشة ويندوز
   حقيقية. الحزمة وخطوات الجلسة مكتوبين في
   `docs/capabilities/device-session-close.md`، ومحتاجين هوك تسجيل في
   `_close_app` (`window.py:2385`) قبل ما الجلسة تتاخد. من غير الهوك،
   الحزمة معناها شخص كتب اللي شافه، وده عكس اللي الصف عايزه.

## حاجات اتكشفت في السكة ومش عيوب

- **`words_cb` و`update_cb`** (الإعدادات) بيبدأوا **معلّم عليهم** والبروفايل
  جديد ومفتاحهم مش في الملف، وأول ضغطة بتكتب `False`. يعني «مش موجود في
  الملف» = «القيمة الافتراضية»، مش «مقفول». اللي بيقيس لازم يسأل العنصر
  الأول وبعدين الإعداد، وإلا هيقيس الاتجاه الغلط. والشخص قدام الشاشة ما
  يقدرش يعرف الافتراضي من الشاشة.
- **`demucs_cb`** (صفحة المزيكا) مقفول لحد ما حزمة المزيكا تبقى `ready`
  (`pages_music.py:117`). أي فحص بيدوس عليه من غير ما يقول للمحرك `ready`
  بيقيس عنصر ميّت.
- **`start()` في صفحة الترجمة** بيقرا الملف من الـpicker مش من مسار بيتسلّم
  للصفحة. اللي بيفتح الصفحة لازم يمرّر الملف من `picker.set_path`، وده نفس
  اللي محتاجه أول تشغيل لأي شخص.
- **`style`** كان مسجّل في `family.preview`، واتنقل لـ`family.preflight`
  بحكم إن الفحص بيسأل «الستايل المختار هو اللي الحرق بيقراه»، مش «المعاينة
  بترسمه».
- **`family.preflight`** فيه أربعة عناصر مكانهم مش الكارت: `online_cb`،
  `precise_cb`، `model_by_language_cb` في `SettingsPage`، و`demucs_cb` في
  `MusicPage`. الفحوصات بتدوس عليهم مكانهم، والصف نفسه بيتظبط في مراجعة
  التجميع.

## طريقة الشغل اللي المفروض تتكمّل بيها

- `tests/capability_sweep.py`: بيقرا الصف من المانيفست، و`check_member`
  بيسمّي المعرّف في الفشل، و`members()` بيرجّع أعضاء العائلة.
- عائلة المحرك: كلاس واحد فيه اختبار لكل عضو، واختبار حارس
  (`test_the_cases_cover_the_whole_family`) بيتأكد إن جدول الحالات لسه
  بيغطي كل الأعضاء. الحرّاس مش متسجّلين على أي معرّف.
- عائلات النافذة: اختبار لكل معرّف، والفشل بيقول المعرّف.
- الصف في المانيفست على الفرع ده لسه بشكل `proven = { id = "runner" }`
  القديم، ولازم يتقص تاني على الشكل الجديد لما الـbuilder يخلّصه.
- اختبارات النوافذ بتستخدم `tests/test_qt.py` (WorkspaceFixture + FakeEngine)
  وبتشتغل بـ`QT_QPA_PLATFORM=offscreen`. أسماء الكلاسات **مش** `WorkspaceTest`
  وملفاتها **مش** `test_qt_workspace_*.py`، عشان ما تدخلش في جرد
  `tests/test_qt_workspace_manifest.py`.
- **فحص مش متفسّر ما يفضلش على الفرع.** فحص `ui-control:button` اتشال من
  الفرع لأن الفشل بيتغيّر حسب ترتيب التشغيل ومحدش يعرف ليه، والملف محفوظ
  عند اللي جاي. فحص محدش يقدر يفسّر فشله هو فحص هيفشل لسبب محدش هيلاقيه.

- `tests/test_capability_mapping.py` فيه فحصين بيفشلوا على الفرع ده وفشلوا
  قبل شغل الليلة كمان: الاتنين بيقارنوا البوابة بـ`origin/main`، والبوابة
  بقت تخرج 0 لأن كل معرّف بقى ليه صف. مش من شغل القياس.

## تشغيله

    QT_QPA_PLATFORM=offscreen python3.11 -m unittest discover -s tests -p 'test_capability_*.py'
    python3.11 tools/selfcheck.py
