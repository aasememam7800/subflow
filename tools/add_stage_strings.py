# -*- coding: utf-8 -*-
"""نصوص المراحل والمخارج (ست لغات) — جزء من الشاشة الواحدة."""
import json

ROOT = "/home/sandbox/work/subflow"

NEW = {
 "stage_audio": ("Extract the audio", "استخراج الصوت", "Extraire l'audio", "Sesi ayıkla", "Extraer el audio", "Извлечь звук"),
 "stage_denoise": ("Remove the noise", "إزالة الضوضاء", "Retirer le bruit", "Gürültüyü temizle", "Quitar el ruido", "Убрать шум"),
 "stage_separate": ("Separate the music", "فصل الموسيقى", "Séparer la musique", "Müziği ayır", "Separar la música", "Отделить музыку"),
 "stage_clean_video": ("Build the clean-audio video", "بناء نسخة الصوت النضيف", "Fabriquer la vidéo au son nettoyé", "Temiz sesli videoyu kur", "Crear el video con audio limpio", "Собрать видео с чистым звуком"),
 "stage_transcribe": ("Transcribe", "التفريغ", "Transcrire", "Yazıya dök", "Transcribir", "Распознать"),
 "stage_translate": ("Translate", "الترجمة", "Traduire", "Çevir", "Traducir", "Перевести"),
 "stage_sync": ("Sync the timing", "ضبط التوقيت", "Synchroniser le minutage", "Zamanlamayı eşitle", "Sincronizar el tiempo", "Синхронизировать время"),
 "stage_burn": ("Burn in", "الحرق", "Graver", "Göm", "Grabar", "Вжечь"),
 "stage_state_coming": ("coming", "جاي", "à venir", "sırada", "en cola", "далее"),
 "stage_state_running": ("working", "شغال", "en cours", "çalışıyor", "en curso", "в работе"),
 "stage_state_done": ("done", "خلص", "terminé", "bitti", "hecho", "готово"),
 "stage_state_failed": ("failed", "فشل", "échec", "başarısız", "falló", "ошибка"),
 "stage_state_skipped": ("skipped", "اتخطّى", "ignoré", "atlandı", "omitido", "пропущено"),
 "stage_result_lines": ("%d lines", "%d سطر", "%d lignes", "%d satır", "%d líneas", "%d строк"),
 "stage_result_ready": ("ready", "جاهز", "prêt", "hazır", "listo", "готово"),
 "stage_result_separated": ("made %s and %s", "طلع %s و %s", "a produit %s et %s", "%s ve %s çıktı", "salió %s y %s", "получены %s и %s"),
 "stage_result_skipped": ("skipped", "اتخطّى", "ignoré", "atlandı", "omitido", "пропущено"),
 "stages_word": ("Stages", "المراحل", "Étapes", "Aşamalar", "Etapas", "Этапы"),
 "outputs_word": ("What this file produced", "اللي الملف ده طلّعه", "Ce que ce fichier a produit", "Bu dosyanın ürettikleri", "Lo que produjo este archivo", "Что дал этот файл"),
 "open_word": ("Open", "فتح", "Ouvrir", "Aç", "Abrir", "Открыть"),
 "out_audio": ("Extracted audio", "الصوت المستخرج", "Audio extrait", "Ayıklanan ses", "Audio extraído", "Извлечённый звук"),
 "out_denoised": ("Noise removed", "صوت من غير ضوضاء", "Son nettoyé", "Gürültüsüz ses", "Audio sin ruido", "Звук без шума"),
 "out_vocals": ("Vocals", "الكلام", "Voix", "Vokal", "Voz", "Голос"),
 "out_music": ("Music", "الموسيقى", "Musique", "Müzik", "Música", "Музыка"),
 "out_clean_video": ("Clean-audio video", "فيديو بصوت نضيف", "Vidéo au son nettoyé", "Temiz sesli video", "Video con audio limpio", "Видео с чистым звуком"),
 "out_audio_copy": ("Audio file", "ملف الصوت", "Fichier audio", "Ses dosyası", "Archivo de audio", "Аудиофайл"),
 "out_srt": ("Subtitle file", "ملف الترجمة", "Fichier de sous-titres", "Altyazı dosyası", "Archivo de subtítulos", "Файл субтитров"),
 "out_txt": ("Text file", "ملف النص", "Fichier texte", "Metin dosyası", "Archivo de texto", "Текстовый файл"),
 "out_burned": ("Burned video", "الفيديو المحروق", "Vidéo gravée", "Gömülü video", "Video grabado", "Видео с вжиганием"),
}

LANGS = ["ar", "en", "fr", "tr", "es", "ru"]

data = json.load(open(ROOT + "/lang.json", encoding="utf-8"))
added = 0
for key, row in NEW.items():
    english = row[0]
    values = {"ar": row[1], "en": english, "fr": row[2], "tr": row[3], "es": row[4], "ru": row[5]}
    for code in LANGS:
        if english in data[code]:
            continue
        data[code][english] = values[code]
        added += 1
json.dump(data, open(ROOT + "/lang.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)

src = open(ROOT + "/subflow_qt/strings.py", encoding="utf-8").read()
lines = ["    # ---- مراحل الشغل والمخارج ----"]
for key in NEW:
    lines.append("    %r: %r," % (key, NEW[key][0]))
block = "\n".join(lines) + "\n"
marker = "    'files_word': 'files',\n"
if marker not in src:
    raise SystemExit("marker not found")
src = src.replace(marker, marker + block)
open(ROOT + "/subflow_qt/strings.py", "w", encoding="utf-8").write(src)
print("entries added:", added, "strings:", len(NEW))
