"""Precedence and pair isolation for the existing project and global stores.

There is no data migration between the two stores. Global data remains where
it was and serves requests a project does not answer. Project writes require a
human action, and never write global data or promote an engine cache entry.
"""
import json

from project_memory import ProjectMemoryError, normalize


def _key(purpose, source_lang, target_lang, content=""):
    src = str(source_lang or "").strip().casefold()
    dst = str(target_lang or "").strip().casefold()
    if not src or not dst or src == "auto" or dst == "auto" or src == dst:
        raise ProjectMemoryError("Project memory needs a known source and target language")
    return "subflow:" + json.dumps([purpose, src, dst, str(content or "")],
                                   ensure_ascii=False, separators=(",", ":"))


class ProjectTranslationMemory:
    """A language pair in one open ProjectMemory; owns no connections."""

    def __init__(self, memory, source_lang, target_lang, *, formality="", content=""):
        self._memory = memory
        self._translation = _key("translation", source_lang, target_lang, content)
        self._glossary = _key("glossary", source_lang, target_lang)
        self._formality = formality

    def glossary(self, global_pairs):
        local = self._memory.glossary_pairs(self._glossary)
        overrides = {normalize(source) for source in local}
        merged = {source: target for source, target in global_pairs.items()
                  if normalize(source) not in overrides}
        merged.update(local)
        # Preserve the legacy longest-first matching policy for overlapping terms.
        return dict(sorted(merged.items(), key=lambda pair: -len(pair[0])))

    def project_glossary(self):
        return self._memory.glossary_pairs(self._glossary)

    def lookup(self, source, global_lookup):
        approved = self._memory.get(source, formality=self._formality,
                                    content=self._translation)
        return approved if approved is not None else global_lookup(source)

    def approve_translation(self, source, target):
        if not self._memory.put(source, target, edited=True, approved_by="user-edit",
                                formality=self._formality, content=self._translation):
            raise ProjectMemoryError("A project translation needs source and target text")

    def approve_term(self, source, target):
        if not self._memory.put(source, target, edited=True, approved_by="user-glossary",
                                content=self._glossary, name=True):
            raise ProjectMemoryError("A project glossary term needs source and target text")
