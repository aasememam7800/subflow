# العائلات اللي ملهاش فحص آلي بعد: خطوات شخص

كل عائلة هنا مكتوب لها في المانيفست إنها شخصية، ومفيش عضو فيها بيدّعي إن وراه
فحص آلي. الخطوات دي هي اللي بتتحوّل لصفوف آلية واحدة واحدة.

## subs
افتح ملف srt عربي، عدّل سطر، احفظ، واقفل البرنامج وافتحه تاني: السطور زي ما
سِبتها، والتوقيت سليم، ومفيش سطر اختفى. **فشل:** سطر ناقص، أو توقيت اتزحزح، أو
حروف بقت مربعات.

## translate
اختر محرك ترجمة، ترجم ملف، وشوف النص. **فشل:** النص زي ما هو، أو رسالة إن مفيش
مسار من غير ما يقول السبب.

## tm
استورد ملف مصطلحات، شغّل ترجمة، وشوف المصطلح اتحقق. **فشل:** المصطلح متطبّقش
من غير سبب ظاهر.

## music
شغّل ملف مع موسيقى، واسمع الناتج. **فشل:** الموسيقى غطّت الكلام، أو مفيش
موسيقى أصلًا.

## models
اختار موديل صغير، شغّل، وشوف الموديل اللي اشتغل فعلًا في السجل. **فشل:** اشتغل
موديل تاني، أو البرنامج قال إنه جاهز وهو بينزّل.

## paths
اعمل تفريغ، وشوف الملفات فين، وافتح فولدر السجلات. **فشل:** ملف بره مجلدات
البرنامج، أو سجل فاضي.

## run
ids: ui-control:mode_chip, ui-control:go_burn_btn, ui-control:burn_btn, ui-control:start_btn, ui-control:stop_btn, ui-control:cancel_btn, ui-control:retry, ui-control:recheck_btn, ui-control:action_btn
دوس ابدأ، ولاحظ الزرار والحالة، ودوس إلغاء في النص. **فشل:** الزرار بيدوس ومفيش
حاجة بتحصل، أو الحالة بتفضل «شغال» بعد ما وقف.

## preflight
ids: ui-control:device, ui-control:quality_box, ui-control:lang_box, ui-control:from_box, ui-control:to_box, ui-control:engine_box, ui-control:engine, ui-control:cloud_chip, ui-control:local_chip, ui-control:online_cb, ui-control:model_by_language_cb, ui-control:precise_cb, ui-control:demucs_cb, ui-control:quality
غيّر اللغة والجودة والجهاز، وشوف السجل بيقول إيه اللي اشتغل. **فشل:** الاختيار
اللي في الشاشة مش اللي اشتغل.

## settingsui
ids: ui-control:settings_btn, ui-control:setup_btn, ui-control:reading_pass_cb, ui-control:skip_silence_cb, ui-control:keep_edited_box, ui-control:auto_font, ui-control:dark_cb, ui-control:update_cb, ui-control:denoise_cb, ui-control:clean_cb, ui-control:audio_cb, ui-control:words_cb, ui-control:period, ui-control:open_after_cb, ui-control:disable
غيّر إعداد، اقفل، افتح، وشوفه لسه متغيّر. **فشل:** رجع لقيمته القديمة.

## presets
ids: ui-control:preset, ui-control:preset_chip, ui-control:preset_save, ui-control:preset_delete, ui-control:use_last_btn, ui-control:last_run_btn
احفظ برست، طبّقه على ملف تاني، وامسحه. **فشل:** البرست مش بيرجع نفس الاختيارات.

## find
دوّر على كلمة، استبدل واحدة، وبعدها استبدل الكل. **فشل:** اتغيّر سطر مش مقصود،
أو الكل ما اتنفذش.

## shift
حدّد سطور، زحزح الوقت بقيمة، وشوف التوقيتات. **فشل:** سطر اتزحزح مرتين.

## burnstyle
ids: ui-control:outline, ui-control:header_btn
غيّر الحدود والهيدر، احرق، وشوف الفريم. **فشل:** اللي في الشاشة مش اللي اتحرق.

## glossaryui
ids: ui-control:download_btn
دوس زر تنزيل الموديل في صفحة الترجمة وهو محتاج موديل، وشوف التنزيل بدأ
وبأي حجم. **فشل:** الزر مبيعملش حاجة، أو بينزّل موديل مش اللي ناقص.

## musicui
دوس زر الموسيقى، واعمل تشغيل. **فشل:** الزر مبيعملش حاجة.

## logui
دوس زر السجل. **فشل:** بيفتح فولدر فاضي، أو مش بيفتح خالص.

## rowfilters
رشّح الكل، والمعلّم، والثقة الواطية. **فشل:** الرشّح بيوري صفوف مش من الفلتر.

## filetypes
جرّب كل نوع ملف في خانة الفحص. **فشل:** نوع بيفشل من غير سبب واضح.

## queue
ids: ui-control:add_btn, ui-control:choose, ui-control:clear_btn, ui-control:area, ui-control:table, ui-control:view, ui-control:button, ui-control:newest, ui-control:older, ui-control:name, ui-control:naming, ui-control:out, ui-control:src, ui-control:dst, ui-control:pos, ui-control:folder_btn, ui-control:open_output, ui-control:open_btn
اسحب ملفات على النافذة، وشوف الصفوف بأسمائها وحالتها، وافتح فولدر الخرج من
صف، واضغط «امسح» على طابور فيه ملفات. **فشل:** ملف اتضاف مرتين، أو صف من غير
اسم، أو المسح شال ملفات من القرص، أو زر فتح الفولدر فتح مكان تاني.

## editor
ids: ui-control:subtitle_edit_btn, ui-control:undo_btn, ui-control:redo_btn, ui-control:strip_undo, ui-control:flag_btn, ui-control:follow_btn, ui-control:copy_btn, ui-control:fix_btn, ui-control:swap_btn
افتح ملف ترجمة، عدّل سطر، تراجع، ثم أعد التراجع، وعلّم سطر، وانسخ السطر،
وشغّل المعاينة والملف بيلف، وافتح السطر في Subtitle Edit. **فشل:** التراجع
ما رجّعش النص، أو العلامة اتحطّت على سطر تاني، أو المحرر الخارجي فتح ملف تاني.

## preview
ids: ui-control:play_btn, ui-control:preview_btn, ui-control:render_btn, ui-control:style, ui-control:style_btn, ui-control:font, ui-control:font_box, ui-control:color, ui-control:size
شغّل الملف، وغيّر الخط واللون والحجم، واعمل معاينة حرق، وشوف الفريم قبل الحرق
الكامل. **فشل:** المعاينة بتعرض ستايل غير اللي هيتحرق، أو الصوت مش بيلعب.
