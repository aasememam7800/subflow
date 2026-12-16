# -*- coding: utf-8 -*-
"""قاموس وذاكرة ترجمة MVP آمن.

قواعد حاكمة: لا مرشح ASR/ترجمة يصبح ملزمًا دون موافقة بشرية، TM بشري
فقط منفصل عن cache محرك، نطاقات فيلم>مشروع>مستخدم>عام، حقن مطابق
فقط بحد 8، مقاطع غير ممسوسة ترجع مطابقة بايتًا.
"""
import re
import unicodedata

SCOPES = {"film": 0, "project": 1, "user": 2, "global": 3}
KINDS = {"mandatory", "preferred", "dnt"}


def _norm(text):
    value = unicodedata.normalize("NFKC", str(text or "")).casefold()
    return " ".join(value.split())


class GlossaryEntry(dict):
    pass


def make_entry(source, target, scope="project", kind="mandatory",
               approved_by="", origin="human", name=False):
    if origin != "human" or not str(approved_by or "").strip():
        raise ValueError("glossary entry requires human approval")
    if scope not in SCOPES or kind not in KINDS:
        raise ValueError("invalid glossary scope/kind")
    if kind == "dnt":
        target = source
    return GlossaryEntry(source=str(source), target=str(target), scope=scope,
                         kind=kind, approved_by=str(approved_by),
                         origin="human", name=bool(name))


def matching_entries(text, entries, limit=8):
    """مطابق فقط، بأسبقية نطاق، وحد أقصى 8؛ تعارض مصدر يحسمه الأضيق."""
    by_source = {}
    for entry in entries or []:
        if entry.get("origin") != "human" or not entry.get("approved_by"):
            continue
        if _norm(entry["source"]) not in _norm(text):
            continue
        key = _norm(entry["source"])
        current = by_source.get(key)
        if current is None or SCOPES[entry["scope"]] < SCOPES[current["scope"]]:
            by_source[key] = entry
    ordered = sorted(by_source.values(),
                     key=lambda e: (SCOPES[e["scope"]], -len(e["source"])))
    return ordered[:limit]


def placeholder_names(text, entries):
    """placeholder للأسماء فقط؛ غير الأسماء لا يمس قبل الترجمة."""
    mapping, value = {}, str(text or "")
    for i, entry in enumerate(matching_entries(text, entries), 1):
        if not entry.get("name"):
            continue
        token = "\u27e6%d\u27e7" % i
        if entry["source"] in value:
            value = value.replace(entry["source"], token)
            mapping[token] = entry["target"]
    return value, mapping


def apply_glossary(source, target, entries):
    """معالجة لاحقة حتمية آمنة. يرجع (نص, issues).

    غير الممسوس يرجع كما هو بايتًا. ملزم مفقود = حجر S0، تفضيلي
    مفقود = تحذير، DNT لازم يبقى حرفيًا.
    """
    matched = matching_entries(source, entries)
    if not matched:
        return target, []
    value, issues = str(target or ""), []
    for entry in matched:
        wanted = entry["target"]
        if _norm(wanted) in _norm(value):
            continue
        # إصلاح حتمي آمن: مصدر باقٍ كما هو يستبدل بالهدف المعتمد
        if entry["source"] in value and entry["kind"] != "dnt":
            value = value.replace(entry["source"], wanted)
            continue
        severity = "error" if entry["kind"] in ("mandatory", "dnt") else "warning"
        issues.append({"code": "glossary_" + entry["kind"],
                       "severity": severity,
                       "detail": "%s -> %s" % (entry["source"], wanted),
                       "quarantine": severity == "error"})
    return value, issues


class TranslationMemory:
    """TM بشري فقط؛ cache محرك منفصل ولا يرقى لTM أبدًا."""

    def __init__(self):
        self.entries = {}       # (src,dst,norm) -> {target,scope,approved_by}
        self.engine_cache = {}

    def store(self, source, target, src, dst, scope="project",
              approved_by="", origin="human", qa_safe=True):
        if origin != "human" or not str(approved_by or "").strip() or not qa_safe:
            return False
        key = (src, dst, _norm(source))
        current = self.entries.get(key)
        if current and SCOPES[current["scope"]] < SCOPES[scope]:
            return False
        self.entries[key] = {"target": str(target), "scope": scope,
                             "approved_by": str(approved_by)}
        return True

    def lookup(self, source, src, dst):
        entry = self.entries.get((src, dst, _norm(source)))
        return entry["target"] if entry else None

    def cache_engine(self, source, target, src, dst):
        self.engine_cache[(src, dst, _norm(source))] = str(target)

    def lookup_cache(self, source, src, dst):
        return self.engine_cache.get((src, dst, _norm(source)))
