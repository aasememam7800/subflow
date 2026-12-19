# حالة القياس على الفرع feat/capability-checks

آخر تحديث: 2026-12-19، 23:54 (EET). الفرع مبني على `b3d04f0` (رأس PR 198)،
وعليه كوميتان: `f0aee04` (عائلات المحرك + قاعدتين في البوابة) و`b707530`
(فحص واحد لكل معرّف).

## اللي خلص

**82 من 196** معرّف بقى وراه فحص آلي، وكل فحص بيثبت معرّف واحد بس، فعدد
الفحوصات المختلفة = 82 كمان. كل معرّف ليه اسم تأكيد خاص بيه
(`file::Class::test_<member>`)، والفشل بيسمّي المعرّف مش العائلة.

عائلات المحرك العشر، كلها خضراء (87 اختبار في 1.8 ثانية):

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

كل عائلة اتجرّبت بمتحوّل (mutation) بيكسر السلوك اللي بتدّعي عليه، والاختبار
اللي بيخصّ العضو ده بيبقى أحمر. السجل في تقرير المهمة.

شاشة السطور: 11 اختبار أخضر في `tests/test_capability_window_lines.py`
(family.find 6، family.shift 2، family.rowfilters 3)، بتدوس على العناصر
الحقيقية في النافذة المبنية أوف-سكرين.

## اللي لسه

**114 معرّف** لسه من غير فحص آلي. البوابة (`tools/selfcheck.py` على الفرع ده)
بتخرج 1 عليهم: «no check at all». القاعدتين اللي بتعملوا كده اتبعتوا لـmain
كـdiff، ومش المفروض النسخة اللي هنا تتدمج؛ الـbuilder بيحطهم في ملفه.

اللي لسه محتاج شغل، بالترتيب:

1. family.filetypes (8) وfamily.exportui (5): شريط التصدير الحقيقي.
2. family.glossaryui (10)، family.musicui (1)، family.logui (1).
3. family.editor (9)، family.preview (9)، family.burnstyle (2).
4. family.queue (18)، family.run (9)، family.preflight (14)،
   family.settingsui (15)، family.presets (6).
5. صفوف الجهاز (app.opens، window.close، run.transcribe، export.burn):
   جلسة مسجّلة كحزمة، مش نصوص، وآخر حاجة.

## طريقة الشغل اللي المفروض تتكمّل بيها

- `tests/capability_sweep.py`: بيقرا الصف من المانيفست، و`check_member`
  بيسمّي المعرّف في الفشل، و`members()` بيرجّع أعضاء العائلة.
- كل عائلة: كلاس واحد، وفيه اختبار لكل عضو، واختبار حارس
  (`test_the_cases_cover_the_whole_family`) بيتأكد إن جدول الحالات لسه بيغطي
  كل الأعضاء. الحارس مش متسجّل على أي معرّف.
- الصف في المانيفست على الفرع ده لسه بشكل `proven = { id = "runner" }`
  القديم، ولازم يتقص تاني على الشكل الجديد لما الـbuilder يخلّصه.
- اختبارات النوافذ بتستخدم `tests/test_qt.py` (WorkspaceFixture + FakeEngine)
  وبتشتغل بـ`QT_QPA_PLATFORM=offscreen`. أسماء الكلاسات **مش** `WorkspaceTest`
  وملفاتها **مش** `test_qt_workspace_*.py`، عشان ما تدخلش في جرد
  `tests/test_qt_workspace_manifest.py`.

## تشغيله

    python3.11 -m unittest discover -s tests -p 'test_capability_*.py'
    python3.11 tools/selfcheck.py
