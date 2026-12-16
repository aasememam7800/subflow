# -*- coding: utf-8 -*-
"""يضيف نصوص الشاشة الواحدة إلى strings.py و lang.json (ست لغات)."""
import json

ROOT = "/home/sandbox/work/subflow"

# key: (English text = lang.json key, ar, fr, tr, es, ru)
NEW = {
 "add_files": ("Add files", "إضافة ملفات", "Ajouter des fichiers", "Dosya ekle", "Añadir archivos", "Добавить файлы"),
 "log_word": ("Log", "السجل", "Journal", "Kayıt", "Registro", "Журнал"),
 "retry": ("Retry", "إعادة", "Réessayer", "Yeniden dene", "Reintentar", "Повторить"),
 "chip_lines": ("%d lines", "%d سطور", "%d lignes", "%d satır", "%d líneas", "%d строк"),
 "eta_left": ("left %s", "فاضل %s", "reste %s", "kalan %s", "quedan %s", "осталось %s"),
 "lang_auto": ("Auto", "تلقائي", "Auto", "Otomatik", "Automático", "Авто"),
 "engine_footer": ("Engine: %s · %s", "المحرك: %s · %s", "Moteur : %s · %s", "Motor: %s · %s", "Motor: %s · %s", "Движок: %s · %s"),
 "on_device": ("on this PC", "محلي", "sur ce PC", "bu bilgisayarda", "en este equipo", "на этом ПК"),
 "state_waiting": ("Waiting", "في الانتظار", "En attente", "Bekliyor", "En espera", "Ожидает"),
 "state_running": ("Transcribing", "بيتنسخ", "Transcription", "Yazıya dökülüyor", "Transcribiendo", "Распознаётся"),
 "state_review": ("Needs review", "محتاج مراجعة", "À revoir", "Gözden geçir", "Por revisar", "Нужна проверка"),
 "state_done": ("Done", "خلص", "Terminé", "Bitti", "Listo", "Готово"),
 "state_failed": ("Failed", "فشل", "Échec", "Başarısız", "Falló", "Ошибка"),
 "of_word": ("of", "من", "sur", "/", "de", "из"),
 "mode_transcribe_short": ("Transcribe only — no translation", "نسخ فقط — بدون ترجمة", "Transcription seule — sans traduction", "Yalnızca yazıya dökme — çeviri yok", "Solo transcribir — sin traducción", "Только распознавание — без перевода"),
 "mode_transcribe_translate_short": ("Transcribe + translate", "نسخ + ترجمة", "Transcription + traduction", "Yazıya dök + çevir", "Transcribir + traducir", "Распознавание + перевод"),
 "mode_translate_short": ("Translate only", "ترجمة فقط", "Traduction seule", "Yalnızca çeviri", "Solo traducir", "Только перевод"),
 "inline_hint": ("Enter saves · Ctrl+Z undoes · saves itself", "Enter يحفظ · Ctrl+Z تراجع · بيتحفظ لوحده", "Entrée enregistre · Ctrl+Z annule · sauvegarde auto", "Enter kaydeder · Ctrl+Z geri alır · kendi kaydeder", "Enter guarda · Ctrl+Z deshace · se guarda solo", "Enter сохраняет · Ctrl+Z отменяет · сохраняется само"),
 "filter_all": ("All", "الكل", "Tout", "Tümü", "Todo", "Все"),
 "filter_low": ("Low confidence %d", "منخفض الثقة %d", "Confiance faible %d", "Düşük güven %d", "Confianza baja %d", "Низкая уверенность %d"),
 "filter_flagged": ("Flagged %d", "متعلّق %d", "Marqués %d", "İşaretli %d", "Marcados %d", "Помечено %d"),
 "lines_title": ("Lines", "السطور", "Lignes", "Satırlar", "Líneas", "Строки"),
 "lines_count": ("%d lines · %d low confidence", "%d سطر · %d منخفض الثقة", "%d lignes · %d confiance faible", "%d satır · %d düşük güven", "%d líneas · %d confianza baja", "%d строк · %d с низкой уверенностью"),
 "undo_short": ("Undo", "تراجع", "Annuler", "Geri al", "Deshacer", "Отменить"),
 "redo_short": ("Redo", "إعادة", "Rétablir", "Yinele", "Rehacer", "Повторить"),
 "undo_button": ("Undo", "تراجع", "Annuler", "Geri al", "Deshacer", "Отменить"),
 "no_edits": ("No changes yet", "مفيش تعديل لسه", "Aucune modification", "Henüz değişiklik yok", "Sin cambios aún", "Изменений пока нет"),
 "edited_lines": ("Edited %d lines", "عدّلت %d سطور", "%d lignes modifiées", "%d satır değişti", "%d líneas editadas", "Изменено строк: %d"),
 "last_edit_line": ("last change on line %d", "آخر تعديل على السطر %d", "dernière modification ligne %d", "son değişiklik %d. satırda", "último cambio en la línea %d", "последнее изменение в строке %d"),
 "burn_preview_badge": ("Preview with the burn style", "معاينة بأسلوب الحرق", "Aperçu avec le style gravé", "Gömme stiliyle önizleme", "Vista con el estilo grabado", "Просмотр со стилем вжигания"),
 "follow_line": ("Video follows the line", "الڤيديو يتبع السطر", "La vidéo suit la ligne", "Video satırı izler", "El video sigue la línea", "Видео следует за строкой"),
 "flag_line": ("Flag", "علّم", "Marquer", "İşaretle", "Marcar", "Пометить"),
 "style_preview_title": ("Style preview on the video", "معاينة الأسلوب على الفيديو", "Aperçu du style sur la vidéo", "Stil videoda önizleme", "Vista del estilo en el video", "Просмотр стиля на видео"),
 "no_line_selected": ("No line selected", "مفيش سطر مختار", "Aucune ligne sélectionnée", "Satır seçili değil", "Ninguna línea seleccionada", "Строка не выбрана"),
 "line_word": ("Line %d", "السطر %d", "Ligne %d", "%d. satır", "Línea %d", "Строка %d"),
 "conf_good": ("good", "كويس", "bonne", "iyi", "buena", "хорошая"),
 "conf_medium": ("medium", "متوسط", "moyenne", "orta", "media", "средняя"),
 "conf_bad": ("low", "منخفض", "faible", "düşük", "baja", "низкая"),
 "confidence_word": ("confidence", "ثقة", "confiance", "güven", "confianza", "уверенность"),
 "confidence_unknown": ("No confidence for this line", "مفيش ثقة مسجّلة للسطر ده", "Pas de confiance pour cette ligne", "Bu satır için güven yok", "Sin confianza para esta línea", "Для этой строки нет оценки"),
 "reading_speed": ("Reading speed %s", "سرعة القراءة %s", "Vitesse de lecture %s", "Okuma hızı %s", "Velocidad de lectura %s", "Скорость чтения %s"),
 "chars_second": ("chars/s", "حرف/ث", "car/s", "kr/s", "car/s", "зн/с"),
 "outline_line": ("Outline %s", "الحافة %s", "Contour %s", "Kenar %s", "Borde %s", "Обводка %s"),
 "style_word": ("Style", "الأسلوب", "Style", "Stil", "Estilo", "Стиль"),
 "batch_mode": ("Batch mode", "وضع الدفعة", "Mode du lot", "Toplu iş modu", "Modo del lote", "Режим пакета"),
 "mode_transcribe": ("Transcribe only — no translation", "نسخ فقط — بدون ترجمة", "Transcription seule — sans traduction", "Yalnızca yazıya dökme — çeviri yok", "Solo transcribir — sin traducción", "Только распознавание — без перевода"),
 "mode_transcribe_translate": ("Transcribe + translate", "نسخ + ترجمة", "Transcription + traduction", "Yazıya dök + çevir", "Transcribir + traducir", "Распознавание + перевод"),
 "mode_translate": ("Translate only", "ترجمة فقط", "Traduction seule", "Yalnızca çeviri", "Solo traducir", "Только перевод"),
 "mode_note_free": ("Free engines only. A paid service stays off until you add your own key.", "المحركات المجانية بس. المدفوع مايشتغلش غير لما تحط مفتاحك انت.", "Moteurs gratuits uniquement. Un service payant reste coupé tant que vous n'ajoutez pas votre clé.", "Yalnızca ücretsiz motorlar. Ücretli servis, kendi anahtarınızı ekleyene kadar kapalı.", "Solo motores gratuitos. Un servicio de pago sigue apagado hasta que añadas tu clave.", "Только бесплатные движки. Платный сервис выключен, пока вы не добавите свой ключ."),
 "mode_blocked_same": ("Source is Arabic, so the Arabic to Arabic branch is closed", "المصدر عربي، فرع عربي ← عربي مقفول", "La source est en arabe : la branche arabe vers arabe est fermée", "Kaynak Arapça: Arapçadan Arapçaya dal kapalı", "El origen es árabe: la rama árabe a árabe está cerrada", "Источник арабский: ветка арабский → арабский закрыта"),
 "preset_card": ("Preset", "القالب", "Préréglage", "Hazır ayar", "Preajuste", "Профиль"),
 "autosaved": ("Saves itself", "بيتحفظ لوحده", "S'enregistre seul", "Kendi kaydeder", "Se guarda solo", "Сохраняется само"),
 "preset_name_label": ("Name", "الاسم", "Nom", "Ad", "Nombre", "Имя"),
 "language_pair": ("Language pair", "زوج اللغات", "Paire de langues", "Dil çifti", "Par de idiomas", "Языковая пара"),
 "engine_word": ("Engine", "المحرك", "Moteur", "Motor", "Motor", "Движок"),
 "out_dir": ("Output folder", "مجلد الإخراج", "Dossier de sortie", "Çıktı klasörü", "Carpeta de salida", "Папка вывода"),
 "naming": ("File naming", "تسمية الملفات", "Nommage des fichiers", "Dosya adlandırma", "Nombre de archivos", "Имена файлов"),
 "engine_local": ("On this PC", "محلي", "Sur ce PC", "Bu bilgisayarda", "En este equipo", "На этом ПК"),
 "engine_cloud": ("Online", "سحابي", "En ligne", "Çevrimiçi", "En línea", "Онлайн"),
 "engine_note": ("On this PC = Argos on your machine, the text never leaves it. Online = Google, the sentences leave the PC.", "محلي = Argos على الجهاز، النص مايطالعش منه. سحابي = جوجل، الجمل بتتبع بره.", "Sur ce PC = Argos sur votre machine, le texte n'en sort pas. En ligne = Google, les phrases sortent du PC.", "Bu bilgisayarda = makinenizde Argos, metin dışarı çıkmaz. Çevrimiçi = Google, cümleler bilgisayardan çıkar.", "En este equipo = Argos en tu máquina, el texto no sale. En línea = Google, las frases salen del equipo.", "На этом ПК = Argos на вашей машине, текст никуда не уходит. Онлайн = Google, предложения уходят с ПК."),
 "style_current": ("Current style", "الأسلوب الحالي", "Style actuel", "Geçerli stil", "Estilo actual", "Текущий стиль"),
 "preflight_title": ("Before you start", "قبل البدء", "Avant de commencer", "Başlamadan önce", "Antes de empezar", "Перед началом"),
 "start_transcribe": ("Start transcribing", "ابدأ النسخ", "Lancer la transcription", "Yazıya dökmeyi başlat", "Empezar a transcribir", "Начать распознавание"),
 "file_word": ("File", "الملف", "Fichier", "Dosya", "Archivo", "Файл"),
 "duration_word": ("Duration", "المدة", "Durée", "Süre", "Duración", "Длительность"),
 "expected_word": ("Expected", "الوقت المتوقع", "Temps prévu", "Tahmini süre", "Tiempo previsto", "Ожидаемое время"),
 "preflight_total": ("%d files · %s total", "%d ملفات · إجمالي %s", "%d fichiers · %s au total", "%d dosya · toplam %s", "%d archivos · %s en total", "%d файлов · всего %s"),
 "batch_eta": ("Batch expected time %s on %s · %s", "الوقت المتوقع للدفعة %s على %s · %s", "Temps prévu du lot %s sur %s · %s", "Toplu iş tahmini süresi %s · %s · %s", "Tiempo previsto del lote %s en %s · %s", "Ожидаемое время пакета %s на %s · %s"),
 "burn_style": ("Burn style", "أسلوب الحرق", "Style de gravure", "Gömme stili", "Estilo de grabado", "Стиль вжигания"),
 "burn_now": ("Burn now", "احرق دلوقتي", "Graver maintenant", "Şimdi göm", "Grabar ahora", "Вжечь сейчас"),
 "fix_missing": ("Fix what is missing", "أصلح الناقص", "Réparer ce qui manque", "Eksikleri düzelt", "Arreglar lo que falta", "Исправить недостающее"),
 "tools_missing": ("Missing: %s", "ناقص: %s", "Manquant : %s", "Eksik: %s", "Falta: %s", "Не хватает: %s"),
 "copy_all": ("Copy all", "انسخ الكل", "Tout copier", "Tümünü kopyala", "Copiar todo", "Копировать всё"),
 "open_logs_folder": ("Open the logs folder", "افتح فولدر السجلات", "Ouvrir le dossier des journaux", "Kayıt klasörünü aç", "Abrir la carpeta de registros", "Открыть папку журналов"),
 "close_word": ("Close", "إغلاق", "Fermer", "Kapat", "Cerrar", "Закрыть"),
 "fmt_mp4": ("Burned MP4", "MP4 محروق", "MP4 gravé", "Gömülü MP4", "MP4 grabado", "MP4 с вжиганием"),
 "fmt_srt": ("SRT", "SRT", "SRT", "SRT", "SRT", "SRT"),
 "fmt_vtt": ("VTT", "VTT", "VTT", "VTT", "VTT", "VTT"),
 "fmt_txt": ("TXT", "TXT", "TXT", "TXT", "TXT", "TXT"),
 "fmt_docx": ("DOCX", "DOCX", "DOCX", "DOCX", "DOCX", "DOCX"),
 "export_word": ("Export", "التصدير", "Exporter", "Dışa aktar", "Exportar", "Экспорт"),
 "burn_and_export": ("Burn and export", "حرق وتصدير", "Graver et exporter", "Göm ve dışa aktar", "Grabar y exportar", "Вжечь и экспортировать"),
 "to_path": ("to %s", "إلى %s", "vers %s", "şuraya %s", "a %s", "в %s"),
 "low_left": ("%d lines still low confidence", "%d سطور لسه منخفضة الثقة", "%d lignes encore en confiance faible", "%d satır hâlâ düşük güven", "%d líneas aún con confianza baja", "%d строк всё ещё с низкой уверенностью"),
 "low_none": ("All lines look good", "كل السطور تمام", "Toutes les lignes vont bien", "Tüm satırlar iyi", "Todas las líneas están bien", "Все строки в порядке"),
 "mode_transcribe_chip": ("Transcribe only — no translation", "نسخ فقط — بدون ترجمة", "Transcription seule — sans traduction", "Yalnızca yazıya dökme — çeviri yok", "Solo transcribir — sin traducción", "Только распознавание — без перевода"),
 "top": ("Top", "فوق", "Haut", "Üst", "Arriba", "Сверху"),
 "bottom": ("Bottom", "تحت", "Bas", "Alt", "Abajo", "Снизу"),
 "white": ("White", "أبيض", "Blanc", "Beyaz", "Blanco", "Белый"),
 "yellow": ("Yellow", "أصفر", "Jaune", "Sarı", "Amarillo", "Жёлтый"),
 "black": ("Black", "أسود", "Noir", "Siyah", "Negro", "Чёрный"),
 "queue_title": ("Queue", "الطابور", "File d'attente", "Kuyruk", "Cola", "Очередь"),
}

LANGS = ["ar", "en", "fr", "tr", "es", "ru"]

data = json.load(open(ROOT + "/lang.json", encoding="utf-8"))
added = 0
for key, row in NEW.items():
    english = row[0]
    values = {"ar": row[1], "en": english, "fr": row[2], "tr": row[3], "es": row[4], "ru": row[5]}
    for code in LANGS:
        table = data[code]
        if english in table:
            continue
        table[english] = values[code]
        added += 1
json.dump(data, open(ROOT + "/lang.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)

src = open(ROOT + "/subflow_qt/strings.py", encoding="utf-8").read()
lines = ["    # ---- الشاشة الواحدة: الطابور، السطور، قبل البدء، التصدير ----"]
for key in NEW:
    lines.append("    %r: %r," % (key, NEW[key][0]))
block = "\n".join(lines) + "\n"
marker = "    'pre_missing': 'Missing: %s. The Check page installs them.',\n"
if marker not in src:
    raise SystemExit("marker not found")
src = src.replace(marker, marker + block)
helpers = '''def language_name(code):
    """اسم اللغة بلغة الواجهة الحالية (من جدول الترجمة، مش تخمين)."""
    code = str(code or "")
    if not code:
        return ""
    try:
        return i18n.language_label(code) or code
    except Exception:
        return code


def language_pairs():
    """(اسم اللغة، الكود) من جدول المحرك، بلغة الواجهة الحالية."""
    try:
        import engine
        return [(i18n.t_raw(name), code) for name, code in engine.LANGUAGES]
    except Exception:
        return [("Arabic", "ar"), ("English", "en")]


def tr(key):'''
src = src.replace("def tr(key):", helpers)
open(ROOT + "/subflow_qt/strings.py", "w", encoding="utf-8").write(src)
print("lang.json entries added:", added, "strings:", len(NEW))
