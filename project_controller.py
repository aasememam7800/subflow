# -*- coding: utf-8 -*-
"""عقد ProjectController: حدود الملكية بين الواجهة وملف المشروع.

القاعدة: الواجهة (Tk/Qt) لا تستورد ProjectStore ولا تفتح SQLite أبدًا.
تتعامل فقط مع ProjectController ومع صفوف/عروض عادية (SegmentRow /
ProjectView)، وController وحده يملك ProjectStore ويحوّل عبر Adapter.

هذا PR تأسيسي مقصودًا: لا خيوط، لا مؤقتات واجهة، لا autosave بعد.
save/flush متزامنة وقابلة للاختبار مباشرة. الكاتب التسلسلي وdebounce
واسترداد الإغلاق غير النظيف خطوات تالية منفصلة.
"""
import copy
import os
from dataclasses import dataclass, field

import project_store as _ps


@dataclass
class SegmentRow:
    """سطر كما تراه الواجهة: بيانات عادية بلا أي معرفة بالتخزين."""
    idx: int
    start_ms: int
    end_ms: int
    source_text: str = ""
    target_text: str = ""
    style: str = ""
    confidence: float = None


@dataclass
class PipelineRow:
    name: str
    state: str = "pending"
    elapsed_ms: int = 0
    output: str = ""


@dataclass
class ProjectView:
    """لقطة مشروع كاملة للواجهة. تعديلها لا يحفظ شيئًا؛ الحفظ عبر
    Controller.update_segment / replace_project ثم flush."""
    name: str = ""
    source_lang: str = ""
    target_lang: str = ""
    dialect: str = ""
    content_type: str = ""
    media_rel_path: str = ""
    media_abs_path: str = ""
    media_size_bytes: int = 0
    media_duration_ms: int = 0
    media_fingerprint: str = ""
    segments: list = field(default_factory=list)      # list[SegmentRow]
    styles: dict = field(default_factory=dict)        # name -> definition
    settings: dict = field(default_factory=dict)
    pipeline: list = field(default_factory=list)      # list[PipelineRow]
    ui_state: dict = field(default_factory=dict)


# -- Adapter: تحويل نقي ذهابًا وإيابًا، بلا حفظ ولا واجهة ----------------

def segment_to_row(segment):
    return SegmentRow(segment.idx, segment.start_ms, segment.end_ms,
                      segment.source_text, segment.target_text,
                      segment.style, segment.confidence)


def row_to_segment(row):
    _validate_row(row)
    return _ps.Segment(row.idx, row.start_ms, row.end_ms,
                       row.source_text, row.target_text,
                       row.style, row.confidence)


def project_to_view(project):
    m = project.media
    return ProjectView(
        name=project.name, source_lang=project.source_lang,
        target_lang=project.target_lang, dialect=project.dialect,
        content_type=project.content_type,
        media_rel_path=m.rel_path, media_abs_path=m.abs_path,
        media_size_bytes=m.size_bytes, media_duration_ms=m.duration_ms,
        media_fingerprint=m.fingerprint,
        segments=[segment_to_row(s) for s in project.segments],
        styles={s.name: copy.deepcopy(s.definition)
                for s in project.styles},
        settings=copy.deepcopy(project.settings),
        pipeline=[PipelineRow(p.name, p.state, p.elapsed_ms, p.output)
                  for p in project.pipeline],
        ui_state=copy.deepcopy(project.ui_state))


def view_to_project(view):
    _validate_rows(view.segments)
    return _ps.Project(
        name=view.name, source_lang=view.source_lang,
        target_lang=view.target_lang, dialect=view.dialect,
        content_type=view.content_type,
        media=_ps.Media(view.media_rel_path, view.media_abs_path,
                        view.media_size_bytes, view.media_duration_ms,
                        view.media_fingerprint),
        segments=[row_to_segment(r) for r in view.segments],
        styles=[_ps.Style(name, copy.deepcopy(defn))
                for name, defn in sorted(view.styles.items())],
        settings=copy.deepcopy(view.settings),
        pipeline=[_ps.PipelineStep(p.name, p.state, p.elapsed_ms, p.output)
                  for p in view.pipeline],
        ui_state=copy.deepcopy(view.ui_state))


def _validate_row(row):
    if row.start_ms < 0 or row.end_ms < row.start_ms:
        raise ValueError("زمن سطر غير صالح: %r" % (row,))


def _validate_rows(rows):
    seen = set()
    for row in rows:
        _validate_row(row)
        if row.idx in seen:
            raise ValueError("idx مكرر في السطور: %d" % row.idx)
        seen.add(row.idx)


class ProjectController:
    """المالك الوحيد لـProjectStore. الواجهة تناديه فقط.

    تتبع dirty بسيط ومتزامن: تعديل سطر يعلّمه dirty، وتعديل بنيوي
    (replace_project) يعلّم المشروع كله. flush يكتب المتغير فقط إن
    أمكن، وإلا حفظًا كاملًا، ولا يمسح dirty إلا بعد نجاح الكتابة.
    generation يزيد مع كل تعديل؛ saved_generation آخر ما حُفظ فعلًا،
    فمؤشر «محفوظ» في الواجهة لا يكذب.
    """

    def __init__(self, path, store_factory=None):
        factory = store_factory or _ps.ProjectStore
        self._init_state(factory(path))

    def _init_state(self, store):
        self._store = store
        self._project = store.load()
        self._dirty_segments = set()
        self._structural_dirty = False
        self._generation = 0
        self._saved_generation = 0
        self._closed = False

    @classmethod
    def create(cls, path, view=None, *, overwrite=False):
        """مشروع جديد بهوية جديدة؛ view اختياري ويُحفظ فورًا."""
        project = view_to_project(view) if view is not None else None
        store = _ps.ProjectStore.create(
            path, project, overwrite=overwrite)
        ctl = cls.__new__(cls)
        ctl._init_state(store)
        return ctl

    def _adopt_save_as_store(self, new_store, new_path):
        destination = os.path.normcase(os.path.realpath(
            os.path.abspath(os.fspath(new_path))))
        opened = os.path.normcase(os.path.realpath(new_store.path))
        if (opened != destination or not new_store.project_id
                or new_store.project_id == self.project_id
                or new_store.revision != 1
                or getattr(new_store, "schema_version", None)
                != _ps.SCHEMA_VERSION):
            new_store.close()
            raise _ps.ProjectStoreError(
                "تحقق وجهة save_as فشل قبل تبديل controller")
        old_store = self._store
        self._store = new_store
        self._project.project_id = new_store.project_id
        self._project.revision = new_store.revision
        self._dirty_segments.clear()
        self._structural_dirty = False
        self._saved_generation = self._generation
        try:
            old_store.close()
        except Exception:
            pass  # البيانات منشورة؛ إغلاق الأصل لا يلغي النجاح
        return self.path

    def save_as(self, new_path, *, overwrite=False, include_jobs=False):
        """حفظ باسم: لا تبديل مسار ولا مسح dirty قبل نجاح النشر.

        فشل ما بعد النشر يصل ProjectStoreCommittedError: نحاول تبني
        الوجهة الملتزمة والتحقق منها، فإن نجح التبني فالحالة متسقة
        على النسخة، وإن فشل يبقى المصدر وdirty ويُعاد الخطأ الملتزم
        كما هو لا فشلًا عاديًا.
        """
        self._ensure_open()
        try:
            new_store = self._store.save_as(
                new_path, self._project, overwrite=overwrite,
                include_jobs=include_jobs)
        except _ps.ProjectStoreCommittedError as committed:
            try:
                recovered = _ps.ProjectStore(committed.path)
                if (committed.project_id
                        and recovered.project_id != committed.project_id):
                    recovered.close()
                    raise _ps.ProjectStoreError("هوية ملتزمة مختلفة")
                return self._adopt_save_as_store(recovered, new_path)
            except Exception:
                raise committed
        return self._adopt_save_as_store(new_store, new_path)

    # -- قراءة -----------------------------------------------------------
    @property
    def path(self):
        return self._store.path

    @property
    def is_dirty(self):
        return self._structural_dirty or bool(self._dirty_segments)

    @property
    def dirty_segment_ids(self):
        return frozenset(self._dirty_segments)

    @property
    def generation(self):
        return self._generation

    @property
    def saved_generation(self):
        return self._saved_generation

    @property
    def project_id(self):
        return self._project.project_id or getattr(self._store, "project_id", "")

    @property
    def revision(self):
        return getattr(self._store, "revision", self._project.revision)

    def snapshot(self, generation=None):
        """لقطة كاملة من حالة الذاكرة إلى .autosave دون حفظ الأصل و
        دون مسح dirty؛ الاسترداد قرار صريح لاحق لا استبدال صامت."""
        self._ensure_open()
        return self._store.snapshot_project(
            self._project,
            self._generation if generation is None else generation)

    def editor_snapshot(self):
        """Snapshot محرر versioned، dict عميق النسخ بلا أسرار.

        منفصل عن snapshot() القديمة (autosave إلى .autosave) حتى لا
        يتغير عقد قائم. الشكل snapshot_version=1 كما اتفق مع جهة
        editor_document.
        """
        self._ensure_open()
        view = project_to_view(self._project)
        return {
            "snapshot_version": 1,
            "project_id": self.project_id,
            "revision": self.revision,
            "generation": self._generation,
            "name": view.name,
            "source_lang": view.source_lang,
            "target_lang": view.target_lang,
            "dialect": view.dialect,
            "content_type": view.content_type,
            "media": {
                "rel_path": view.media_rel_path,
                "abs_path": view.media_abs_path,
                "size_bytes": view.media_size_bytes,
                "duration_ms": view.media_duration_ms,
                "fingerprint": view.media_fingerprint,
            },
            "segments": [{
                "idx": r.idx, "start_ms": r.start_ms,
                "end_ms": r.end_ms, "source_text": r.source_text,
                "target_text": r.target_text, "style": r.style,
                "confidence": r.confidence,
            } for r in view.segments],
            "styles": copy.deepcopy(view.styles),
            "settings": copy.deepcopy(view.settings),
            "pipeline": [{
                "name": r.name, "state": r.state,
                "elapsed_ms": r.elapsed_ms, "output": r.output,
            } for r in view.pipeline],
            "ui_state": copy.deepcopy(view.ui_state),
        }

    def view(self):
        """لقطة جديدة كل مرة؛ تعديلها لا يلوث حالة Controller."""
        self._ensure_open()
        return project_to_view(self._project)

    # -- تعديل -----------------------------------------------------------
    def update_segment(self, row):
        """استبدال سطر موجود أو إضافة سطر جديد، وتعليمه dirty."""
        self._ensure_open()
        segment = row_to_segment(row)  # يتحقق قبل لمس الحالة
        for pos, old in enumerate(self._project.segments):
            if old.idx == segment.idx:
                self._project.segments[pos] = segment
                break
        else:
            self._project.segments.append(segment)
            self._project.segments.sort(key=lambda s: s.idx)
        self._dirty_segments.add(segment.idx)
        self._generation += 1

    def replace_project(self, view):
        """تعديل بنيوي كامل (فتح/استيراد/إعدادات): الحفظ التالي كامل."""
        self._ensure_open()
        project_id, revision = self.project_id, self.revision
        self._project = view_to_project(view)
        # الهوية والمراجعة ملك ملف المشروع، لا يغيّرهما View وارد.
        self._project.project_id = project_id
        self._project.revision = revision
        self._dirty_segments = {s.idx for s in self._project.segments}
        self._structural_dirty = True
        self._generation += 1

    # -- حفظ -------------------------------------------------------------
    def flush(self):
        """كتابة متزامنة للمتغير فقط. بلا dirty: لا كتابة إطلاقًا.
        عند فشل الكتابة يبقى dirty كما هو ليعاد المحاولة."""
        self._ensure_open()
        if not self.is_dirty:
            return False
        if self._structural_dirty:
            self._store.save(self._project)
        else:
            changed = [s for s in self._project.segments
                       if s.idx in self._dirty_segments]
            self._store.save_dirty_segments(changed)
        self._project.project_id = getattr(self._store, "project_id", self._project.project_id)
        self._project.revision = getattr(self._store, "revision", self._project.revision)
        self._dirty_segments.clear()
        self._structural_dirty = False
        self._saved_generation = self._generation
        return True

    # save اسم صريح لنفس العقد المتزامن؛ لا مسار حفظ ثانٍ.
    save = flush

    def close(self, flush=True):
        """إغلاق نظيف: flush افتراضيًا حتى لا يضيع تعديل بصمت."""
        if self._closed:
            return
        try:
            if flush:
                self.flush()
        finally:
            self._store.close()
            self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close(flush=exc[0] is None)

    def _ensure_open(self):
        if self._closed:
            raise ValueError("ProjectController مغلق")
