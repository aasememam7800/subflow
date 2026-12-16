# -*- coding: utf-8 -*-
"""يضيف شرح وضع «نسخ فقط» إلى strings.py و lang.json (ست لغات)."""
import json

ROOT = "/home/sandbox/work/subflow"

EN = "Copy only: the text comes out as it is, no translation"
TEXT = {
    "ar": "نسخ فقط: النص بيطلع زي ما هو، من غير ترجمة.",
    "fr": "Copie seule : le texte sort tel quel, sans traduction.",
    "tr": "Yalnızca kopya: metin olduğu gibi çıkar, çeviri yok.",
    "es": "Solo copia: el texto sale tal cual, sin traducción.",
    "ru": "Только копия: текст выходит как есть, без перевода.",
}

data = json.load(open(ROOT + "/lang.json", encoding="utf-8"))
added = 0
for lang, text in TEXT.items():
    table = data[lang]
    if EN not in table:
        table[EN] = text
        added += 1
data["en"][EN] = EN
json.dump(data, open(ROOT + "/lang.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)

path = ROOT + "/subflow_qt/strings.py"
src = open(path, encoding="utf-8").read()
if "mode_note_copy_only" not in src:
    marker = ("    'mode_note_free': 'Free engines only. A paid service stays off until you add your own key.',\n")
    if marker not in src:
        raise SystemExit("marker not found")
    line = "    'mode_note_copy_only': %r,\n" % EN
    src = src.replace(marker, marker + line)
    open(path, "w", encoding="utf-8").write(src)
print("lang entries added:", added, "| key:", EN)
