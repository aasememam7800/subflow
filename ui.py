# -*- coding: utf-8 -*-
"""طبقة العرض: tkinter و ttk القياسي بس — مفيش CustomTkinter خالص.

كل عنصر بياخد لونه وخطه وقت الإنشاء، والثيم بيتطبّق على الكل لما يتغيّر.
الواجهة البرمجية زي ما هي: tk.Frame / tk.Label / ttk.Button / ttk.Combobox ...
عشان باقي البرنامج ميتغيّرش.
"""

import tkinter as _tk
import diag
import tkinter.font as _tkfont
from tkinter import ttk as _ttk

HAS_CTK = False        # مقصود: كل الرسم على tk/ttk القياسي

SCALING = 1.0
FONT_FAMILY = "Tahoma"
MAX_LABEL_WIDTH = 940

# ---------------------------------------------------------------- الألوان
LIGHT = {
    "bg": "#ffffff",
    "surface": "#f4efec",
    "border": "#d9d2cd",
    "text": "#251f21",
    "muted": "#585254",
    "accent": "#2f6f60",
    "accent_hover": "#26584c",
    "accent_text": "#ffffff",
    "button": "#faf7f4",
    "button_hover": "#efe9e4",
    "field": "#f4efec",
    "select": "#d7e9e4",
    "elevated": "#f4efec",
    "border_strong": "#cfc7c1",
    "card": "#efeae6",
    "card_border": "#ded5cf",
    "section": "#585254",
    "field_border": "#b9aea6",
    "field_border_hover": "#a3978e",
    "underline": "#2f6f60",
}

DARK = {
    "bg": "#0b0b0c",
    "surface": "#151517",
    "elevated": "#1c1c1f",
    "border": "#3d3d43",
    "border_strong": "#6b6b72",
    "text": "#e6e1de",
    "muted": "#a8a2a3",
    "accent": "#73a89a",
    "accent_hover": "#86bdae",
    "accent_text": "#0b0b0c",
    "button": "#1c1c1f",
    "button_hover": "#2a2a30",
    "field": "#212126",
    "select": "#3d5a52",
    # المستويات التلاتة: خلفية البرنامج، الكارت، والحقل جوه الكارت
    "card": "#17171a",
    "card_border": "#52525c",
    "section": "#9a9490",
    "field_border": "#52525c",
    "field_border_hover": "#6b6b72",
    "underline": "#3fb6a8",
}

_DARK = False
_LOGGER = None
_REGISTRY = []


def set_logger(function):
    global _LOGGER
    _LOGGER = function


def _logline(text):
    if _LOGGER is None:
        return
    try:
        _LOGGER(text)
    except Exception:
        diag.swallowed()


def palette():
    return DARK if _DARK else LIGHT


# أسماء الألوان القديمة (المستخدمة في باقي الكود) بتتحول لألوان الثيم
_ALIASES = {
    "#ffffff": "bg", "#f9f9f9": "bg", "white": "bg",
    "#f4efec": "surface", "#f4f2ef": "surface", "#eeeeee": "surface",
    "#e8e2de": "border", "#d6cfca": "border", "#d5dae1": "border",
    "#1f2937": "text", "#251f21": "text", "#000000": "text", "black": "text",
    "#585254": "muted", "#5b6472": "muted", "#6b7280": "muted",
    "#2563eb": "accent", "#1d4ed8": "accent_hover",
    "#eef1f5": "button", "#e2e7ee": "button_hover",
    "#ed313e": "danger", "#0f7b3f": "ok", "#73a89a": "ok",
}

_EXTRA = {"danger": "#e5484d", "ok": "#3fb27f", "warn": "#d9a441"}


_PALETTE_VALUES = set()
for _name, _colour in list(LIGHT.items()) + list(DARK.items()):
    _PALETTE_VALUES.add(str(_colour).lower())


def themed(color):
    """لون منطقي -> لون الثيم الحالي (فاتح أو غامق)."""
    if not isinstance(color, str):
        return color
    key = color.strip().lower()
    # لو اللون ده أصلًا من ألوان الثيم الحالي، مايترجمش تاني.
    # من غير السطر ده، "#f4efec" (لون النص في الغامق) كان بيتحوّل لـ"لوح".
    if key in _PALETTE_VALUES:
        return color
    name = _ALIASES.get(key)
    if name is None:
        return color
    if name in _EXTRA:
        return _EXTRA[name]
    return palette().get(name, color)


FONT_SCALE = 1.4

# مقاس كل خط أساسي -> المقاس المعروض. الجدول ده متطابق مع اللي المستخدم طلبه،
# مش نسبة واحدة، عشان الفروق بين المقاسات تفضل واضحة.
_SIZE_MAP = {9: 13, 10: 14, 11: 15, 12: 14, 13: 19, 16: 23, 19: 23, 20: 29}


def scaled(size):
    """مقاس الخط بعد التكبير (الحد الأدنى 13)."""
    try:
        base = int(round(float(size)))
    except Exception:
        return size
    if base in _SIZE_MAP:
        return _SIZE_MAP[base]
    return max(13, int(round(base * FONT_SCALE)))


def scale_font(font):
    """بيكبّر أي خط مكتوب كـ(family, size[, style]) من غير ما يلمس أسماء الخطوط."""
    if not isinstance(font, (tuple, list)) or len(font) < 2:
        return font
    parts = list(font)
    try:
        parts[1] = scaled(parts[1])
    except Exception:
        return font
    return tuple(parts)


def pin_scaling(factor=None):
    global SCALING
    SCALING = float(factor or 1.0)


# ---------------------------------------------------------------- الخطوط
def _family(name):
    if not isinstance(name, str) or not name.strip():
        return FONT_FAMILY
    low = name.strip().lower()
    if low in ("segoe ui", "segoeui", "tahoma", "arial"):
        return FONT_FAMILY
    return name


def _font(size=11, weight="normal", family=None):
    return (_family(family), int(size), weight)


def _font_parts(value):
    """("Tahoma", 20, "bold") -> (20, "bold")."""
    if isinstance(value, (tuple, list)):
        size = 11
        weight = "normal"
        for part in value[1:]:
            if isinstance(part, int):
                size = part
            elif str(part).lower() == "bold":
                weight = "bold"
        return size, weight
    try:
        return int(value), "normal"
    except Exception:
        return 11, "normal"


def text_width(text, size=12, bold=False):
    try:
        font = _tkfont.Font(family=FONT_FAMILY, size=size,
                            weight="bold" if bold else "normal")
        return font.measure(str(text))
    except Exception:
        return len(str(text)) * 7


# ---------------------------------------------------------------- أدوات
def _clean_options(kwargs, container=False, field=False, text_widget=False, fg=True,
                   ttk_widget=False):
    """يحوّل الخيارات اللي بيبعتها البرنامج لخيارات tk/ttk صحيحة وبلون صريح."""
    colors = palette()
    out = {}
    background = kwargs.pop("bg", None) or kwargs.pop("background", None)
    foreground = kwargs.pop("fg", None) or kwargs.pop("foreground", None)
    font = scale_font(kwargs.pop("font", None))

    if background is None:
        background = colors["bg"]
    background = themed(background)
    if foreground is None:
        foreground = colors["text"]
    foreground = themed(foreground)

    for name in ("relief", "bd", "borderwidth", "highlightthickness", "highlightbackground",
                 "highlightcolor", "padx", "pady",
                 "activebackground", "selectcolor", "insertbackground", "troughcolor",
                 "style", "command", "values", "variable", "textvariable", "state",
                 "width", "height", "anchor", "justify", "wraplength", "orient",
                 "yscrollcommand", "xscrollcommand", "columns", "show", "displaycolumns",
                 "rowheight", "padding", "cursor", "underline", "overrelief",
                 "activeforeground", "disabledforeground", "tabs", "length",
                 "from_", "to", "increment", "format", "row", "column", "rowspan",
                 "columnspan", "sticky", "ipadx", "ipady"):
        if name in kwargs:
            out[name] = kwargs.pop(name)

    if text_widget:
        out["bg"] = background
        out["fg"] = foreground
        out.setdefault("highlightthickness", 0)
        out.setdefault("insertbackground", foreground)
        if font:
            out["font"] = font
        return out

    out["background"] = background
    if fg:
        out["foreground"] = foreground
    if font:
        out["font"] = font
    if not container:
        if "relief" not in out:
            out["relief"] = "flat"
        if "bd" not in out and "borderwidth" not in out:
            out["borderwidth"] = 0
        if "highlightthickness" not in out:
            out["highlightthickness"] = 0
    out.update(kwargs)
    if ttk_widget:
        for name in ("background", "foreground", "relief", "borderwidth", "bd",
                     "highlightthickness", "highlightbackground", "highlightcolor",
                     "activebackground", "activeforeground", "selectcolor",
                     "insertbackground"):
            out.pop(name, None)
    return out


class _Mixin:
    """تسجيل العنصر + إعادة التلوين والترجمة."""

    _kind = "tk"
    _key = None
    _dir_anchor = None

    def _ui_register(self):
        _REGISTRY.append(self)
        try:
            self._key = _key_of(self.cget("text"))
        except Exception:
            self._key = None

    def keys(self):
        try:
            return super().keys()
        except Exception:
            return []

    def cget(self, name):
        """أي خيار مش موجود بيرجع فاضي بدل ما يرمي استثناء."""
        try:
            return super().cget(name)
        except Exception:
            return ""

    def __getitem__(self, name):
        return self.cget(name)

    def retranslate(self):
        if not self._key:
            return
        try:
            self.configure(text=i18n_t(self._key))
        except Exception:
            diag.swallowed()

    def apply_direction(self, rtl):
        if not self._dir_anchor:
            return
        try:
            self.configure(anchor="e" if rtl else "w",
                           justify="right" if rtl else "left")
        except Exception:
            diag.swallowed()

    def repaint_colors(self):
        colors = palette()
        bg_token = getattr(self, "_bg_token", None)
        fg_token = getattr(self, "_fg_token", None)
        border_token = getattr(self, "_border_token", None)
        try:
            self.configure(background=colors[bg_token] if bg_token
                           else themed(getattr(self, "_bg", colors["bg"])))
        except Exception:
            diag.swallowed()
        try:
            self.configure(foreground=colors[fg_token] if fg_token
                           else themed(getattr(self, "_fg", colors["text"])))
        except Exception:
            diag.swallowed()
        if border_token:
            try:
                self.configure(highlightbackground=colors[border_token],
                               highlightcolor=colors[border_token])
            except Exception:
                diag.swallowed()
        if bg_token:
            # مربّع الاختيار في tk بيتلوّن لوحده، فبياخد نفس لون الحاوية.
            try:
                self.configure(activebackground=colors[bg_token],
                               selectcolor=colors[bg_token])
            except Exception:
                diag.swallowed()

    def repaint(self):
        self.repaint_colors()

    def bind_all(self, sequence=None, func=None, add=None):
        try:
            self.winfo_toplevel().bind_all(sequence, func, add)
        except Exception:
            diag.swallowed()
        return ""

    def pack(self, **kwargs):
        if "padx" not in kwargs and str(kwargs.get("fill", "")) in ("x", "both"):
            kwargs["padx"] = 14
        return super().pack(**kwargs)


def _key_of(text):
    text = str(text or "")
    if not text:
        return None
    return text if i18n_is_key(text) else None


def i18n_t(text):
    import i18n
    return i18n.t(text)


def i18n_is_key(text):
    import i18n
    return i18n.is_key(text)


# ---------------------------------------------------------------- tk widgets
# ---------------------------------------------------------------- صفحات بسكرول
_WHEEL_READY = False


def _install_wheel():
    """عجلة الماوس بتسكرول الصفحة اللي تحت المؤشر لو محتاجة سكرول بس."""
    global _WHEEL_READY
    if _WHEEL_READY:
        return
    _WHEEL_READY = True

    def on_wheel(event):
        try:
            widget = event.widget.winfo_containing(event.x_root, event.y_root)
        except Exception:
            return None
        if widget is None:
            return None
        host = None
        node = widget
        while node is not None:
            if isinstance(node, _ScrollPage):
                host = node
                break
            node = getattr(node, "master", None)
        if host is None or not host.needs_scroll():
            return None
        node = widget
        while node is not None and node is not host:
            if isinstance(node, (_tk.Text, _tk.Listbox, _tk.Canvas, _ttk.Treeview,
                                 _ttk.Combobox)):
                return None
            node = getattr(node, "master", None)
        number = getattr(event, "num", None)
        if number == 4:
            step = -1
        elif number == 5:
            step = 1
        else:
            step = -1 if getattr(event, "delta", 0) > 0 else 1
        host.canvas.yview_scroll(step, "units")
        return "break"

    try:
        root = _tk._default_root
        root.bind_all("<MouseWheel>", on_wheel, add="+")
        root.bind_all("<Button-4>", on_wheel, add="+")
        root.bind_all("<Button-5>", on_wheel, add="+")
    except Exception:
        diag.swallowed()


_SCROLL_PAGES = []


class _ScrollPage(_tk.Frame):
    """حاوية تاب: كانفس + شريط تمرير رأسي، والمحتوى جواها زي ما هو."""

    def __init__(self, master, bg):
        # لون الصفحة لازم ييجي من الثيم الحالي، مش من اللون الأصلي اللي
        # الكود بيبعته (أبيض)، وإلا الكانفس بيفضل أبيض في الوضع الغامق.
        bg = palette()["bg"]
        _tk.Frame.__init__(self, master, bg=bg)
        _SCROLL_PAGES.append(self)
        self.canvas = _tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.bar = _ttk.Scrollbar(self, orient="vertical",
                                  command=self.canvas.yview,
                                  style="App.Vertical.TScrollbar")
        self.canvas.configure(yscrollcommand=self._sync)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = _tk.Frame(self.canvas, bg=bg)
        self._window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._on_inner)
        self.canvas.bind("<Configure>", self._on_canvas)
        _install_wheel()

    def _on_inner(self, event=None):
        try:
            self.canvas.configure(scrollregion=self.canvas.bbox("all"))
            height = self.inner.winfo_reqheight()
            view = self.canvas.winfo_height()
            if height > view + 1 and view > 1:
                if not self.bar.winfo_ismapped():
                    self.bar.pack(side="right", fill="y")
            else:
                if self.bar.winfo_ismapped():
                    self.bar.pack_forget()
                # بنرجّع لأول الصفحة مرة واحدة بس، مش مع كل إعادة تخطيط،
                # وإلا التاب بيقفز لفوق وانت بتعدّل أو بتستنى
                if not getattr(self, "_seen", False):
                    self.canvas.yview_moveto(0)
            self._seen = True
        except Exception:
            diag.swallowed()

    def _on_canvas(self, event):
        try:
            self.canvas.itemconfigure(self._window, width=max(1, event.width))
            height = self.inner.winfo_reqheight()
            self.canvas.itemconfigure(self._window,
                                      height=max(height, event.height))
            self._on_inner()
        except Exception:
            diag.swallowed()

    def _sync(self, first, last):
        try:
            if float(first) <= 0.0 and float(last) >= 1.0:
                if self.bar.winfo_ismapped():
                    self.bar.pack_forget()
            elif not self.bar.winfo_ismapped():
                self.bar.pack(side="right", fill="y")
            self.bar.set(first, last)
        except Exception:
            diag.swallowed()

    def retint(self):
        try:
            color = palette()["bg"]
            self.configure(bg=color)
            self.canvas.configure(bg=color)
            self.inner.configure(bg=color)
        except Exception:
            diag.swallowed()

    def needs_scroll(self):
        try:
            return self.inner.winfo_reqheight() > self.canvas.winfo_height() + 1
        except Exception:
            return False


class Frame(_Mixin, _tk.Frame):
    def __init__(self, master=None, **kwargs):
        kwargs.setdefault("bg", palette()["bg"])
        self._bg = kwargs.get("bg")
        self._fg = palette()["text"]
        # صفحة تاب: بتتحط جوه حاوية بسكرول، والمحتوى بيفضل زي ما هو
        self._page_host = None
        if isinstance(master, Notebook):
            self._page_host = _ScrollPage(master, kwargs.get("bg"))
            master._hosts.append(self._page_host)
            master = self._page_host.inner
        options = _clean_options(dict(kwargs), container=True, fg=False)
        _tk.Frame.__init__(self, master, **options)
        if self._page_host is not None:
            self.pack(fill="both", expand=True)
        self._ui_register()


class Label(_Mixin, _tk.Label):
    def __init__(self, master=None, **kwargs):
        text = kwargs.pop("text", "")
        anchor = kwargs.get("anchor")
        self._dir_anchor = anchor if anchor in ("e", "w") else None
        self._bg = kwargs.get("bg", palette()["bg"])
        self._fg = kwargs.get("fg", palette()["text"])
        options = _clean_options(dict(kwargs))
        options.pop("relief", None)
        _tk.Label.__init__(self, master, text=text, **options)
        self._ui_register()
        self._key = _key_of(text)


class Button(_Mixin, _tk.Button):
    def __init__(self, master=None, **kwargs):
        text = kwargs.pop("text", "")
        self._bg = kwargs.get("bg", palette()["button"])
        self._fg = kwargs.get("fg", palette()["text"])
        options = _clean_options(dict(kwargs))
        _tk.Button.__init__(self, master, text=text, **options)
        self._ui_register()
        self._key = _key_of(text)


class Checkbutton(_Mixin, _tk.Checkbutton):
    def __init__(self, master=None, **kwargs):
        text = kwargs.pop("text", "")
        self._bg = kwargs.get("bg", palette()["bg"])
        self._fg = kwargs.get("fg", palette()["text"])
        options = _clean_options(dict(kwargs))
        options.pop("relief", None)
        options.setdefault("selectcolor", palette()["field"])
        options.setdefault("activebackground", themed(self._bg))
        options.setdefault("activeforeground", themed(self._fg))
        _tk.Checkbutton.__init__(self, master, text=text, **options)
        self._ui_register()
        self._key = _key_of(text)


class Entry(_Mixin, _tk.Entry):
    def __init__(self, master=None, **kwargs):
        self._bg = kwargs.get("bg", palette()["field"])
        self._fg = kwargs.get("fg", palette()["text"])
        options = _clean_options(dict(kwargs), text_widget=True)
        options.setdefault("relief", "solid")
        options.setdefault("borderwidth", 1)
        _tk.Entry.__init__(self, master, **options)
        self._ui_register()


class Text(_Mixin, _tk.Text):
    def __init__(self, master=None, **kwargs):
        self._bg = kwargs.get("bg", palette()["field"])
        self._fg = kwargs.get("fg", palette()["text"])
        options = _clean_options(dict(kwargs), text_widget=True)
        _tk.Text.__init__(self, master, **options)
        self._ui_register()


class Toplevel(_Mixin, _tk.Toplevel):
    def __init__(self, master=None, **kwargs):
        options = _clean_options(dict(kwargs), container=True, fg=False)
        _tk.Toplevel.__init__(self, master, **options)
        self._ui_register()


class Canvas(_Mixin, _tk.Canvas):
    def __init__(self, master=None, **kwargs):
        options = _clean_options(dict(kwargs), container=True, fg=False)
        _tk.Canvas.__init__(self, master, **options)
        self._ui_register()


class _PlainRoot(_tk.Tk):
    def __init__(self):
        _tk.Tk.__init__(self)
        self.configure(bg=palette()["bg"])
        try:
            self.tk.call("tk", "scaling", 1.0)
        except Exception:
            diag.swallowed()


def Root():
    """نافذة رئيسية: بنستخدم TkinterDnD لو موجودة عشان السحب والإفلات يشتغل."""
    try:
        from tkinterdnd2 import TkinterDnD
        root = TkinterDnD.Tk()
        root.configure(bg=palette()["bg"])
        try:
            root.tk.call("tk", "scaling", 1.0)
        except Exception:
            diag.swallowed()
        return root
    except Exception:
        return _PlainRoot()


# ---------------------------------------------------------------- ttk widgets
def _style_name(base):
    return "App." + base


class TtkButton(_Mixin, _ttk.Button):
    def __init__(self, master=None, **kwargs):
        text = kwargs.pop("text", "")
        style = kwargs.pop("style", None)
        accent = str(style or "").lower().startswith("accent")
        options = _clean_options(dict(kwargs), ttk_widget=True)
        _ttk.Button.__init__(self, master, text=text,
                             style="Accent.TButton" if accent else "App.TButton",
                             **options)
        self._ui_register()
        self._key = _key_of(text)


class TtkCombobox(_Mixin, _ttk.Combobox):
    def __init__(self, master=None, **kwargs):
        options = _clean_options(dict(kwargs), ttk_widget=True)
        options.setdefault("style", "App.TCombobox")
        _ttk.Combobox.__init__(self, master, **options)
        self._ui_register()


class TtkEntry(_Mixin, _ttk.Entry):
    def __init__(self, master=None, **kwargs):
        options = _clean_options(dict(kwargs), ttk_widget=True)
        options.setdefault("style", "App.TEntry")
        _ttk.Entry.__init__(self, master, **options)
        self._ui_register()


class TtkSpinbox(_Mixin, _ttk.Spinbox):
    def __init__(self, master=None, **kwargs):
        options = _clean_options(dict(kwargs), ttk_widget=True)
        options.setdefault("style", "App.TSpinbox")
        _ttk.Spinbox.__init__(self, master, **options)
        self._ui_register()


class TtkProgressbar(_Mixin, _ttk.Progressbar):
    def __init__(self, master=None, **kwargs):
        options = _clean_options(dict(kwargs), ttk_widget=True)
        options.setdefault("style", "App.Horizontal.TProgressbar")
        _ttk.Progressbar.__init__(self, master, **options)
        self._ui_register()

    def set(self, value):
        try:
            self["value"] = value
        except Exception:
            diag.swallowed()

    def get(self):
        try:
            return float(self["value"])
        except Exception:
            return 0.0


class TtkScrollbar(_Mixin, _ttk.Scrollbar):
    def __init__(self, master=None, **kwargs):
        options = _clean_options(dict(kwargs), ttk_widget=True)
        orient = options.get("orient", "vertical")
        options.setdefault("style", "App.Vertical.TScrollbar" if orient == "vertical"
                           else "App.Horizontal.TScrollbar")
        _ttk.Scrollbar.__init__(self, master, **options)
        self._ui_register()


class TtkLabel(_Mixin, _ttk.Label):
    def __init__(self, master=None, **kwargs):
        text = kwargs.pop("text", "")
        options = _clean_options(dict(kwargs), ttk_widget=True)
        options.setdefault("style", "App.TLabel")
        _ttk.Label.__init__(self, master, text=text, **options)
        self._ui_register()
        self._key = _key_of(text)


class TtkFrame(_Mixin, _ttk.Frame):
    def __init__(self, master=None, **kwargs):
        options = _clean_options(dict(kwargs), container=True)
        for name in ("background", "foreground", "relief", "borderwidth"):
            options.pop(name, None)
        options.setdefault("style", "App.TFrame")
        _ttk.Frame.__init__(self, master, **options)
        self._ui_register()


class TtkCheckbutton(_Mixin, _ttk.Checkbutton):
    def __init__(self, master=None, **kwargs):
        text = kwargs.pop("text", "")
        options = _clean_options(dict(kwargs), ttk_widget=True)
        options.setdefault("style", "App.TCheckbutton")
        _ttk.Checkbutton.__init__(self, master, text=text, **options)
        self._ui_register()
        self._key = _key_of(text)


class Treeview(_Mixin, _ttk.Treeview):
    def __init__(self, master=None, **kwargs):
        options = _clean_options(dict(kwargs), ttk_widget=True)
        options.setdefault("style", "App.Treeview")
        _ttk.Treeview.__init__(self, master, **options)
        self._ui_register()


class Notebook(_Mixin, _ttk.Notebook):
    """تبويبات ttk القياسية: هي اللي بتدير الإظهار/الإخفاء، مفيش place ولا lift."""

    def __init__(self, master=None, **kwargs):
        self._pages = []
        self._hosts = []
        self._on_change = []
        self._current = 0
        self._indicator = None
        options = _clean_options(dict(kwargs), container=True)
        for name in ("background", "foreground", "relief", "borderwidth"):
            options.pop(name, None)
        options.setdefault("style", "App.TNotebook")
        _ttk.Notebook.__init__(self, master, **options)
        try:
            self.configure(takefocus=0)
        except Exception:
            diag.swallowed()
        self._ui_register()
        self.bind("<<NotebookTabChanged>>", self._notified)
        try:
            self.bind("<Configure>", lambda event: self._draw_indicator(), add="+")
        except Exception:
            diag.swallowed()

    # --- شرطة التاب المختار ---
    def _draw_indicator(self):
        """شرطة 2px تحت التاب المختار. الرسمة ديكور بس، مش ليها علاقة باللاي أوت."""
        try:
            if not self._pages:
                return
            box = _ttk.Notebook.bbox(self, self._current)
            if not box:
                if self._indicator is not None:
                    self._indicator.place_forget()
                return
            x, y, width, height = box
            if self._indicator is None:
                self._indicator = _tk.Frame(self, bd=0, highlightthickness=0)
            self._indicator.configure(bg=palette()["underline"])
            self._indicator.place(x=int(x) + 2, y=int(y) + int(height) - 2,
                                  width=max(1, int(width) - 4), height=2)
            self._indicator.lift()
        except Exception:
            diag.swallowed()

    def repaint_colors(self):
        _Mixin.repaint_colors(self)
        self._draw_indicator()

    # --- واجهة البرنامج ---
    def add(self, widget, text=""):
        key = text if i18n_is_key(text) else None
        self._pages.append({"widget": widget, "key": key, "text": text})
        page = getattr(widget, "_page_host", None) or widget
        _ttk.Notebook.add(self, page, text=i18n_t(text))
        return widget

    def before_select(self, callback):
        return None

    def _notified(self, event=None):
        try:
            self._current = int(_ttk.Notebook.index(self, "current"))
        except Exception:
            diag.swallowed()
        for callback in list(self._on_change):
            try:
                callback(None)
            except Exception:
                diag.swallowed()
        self._draw_indicator()

    def bind(self, sequence=None, func=None, add=None):
        if sequence == "<<NotebookTabChanged>>" and func is not None:
            self._on_change.append(func)
            return ""
        try:
            return super().bind(sequence, func, add)
        except Exception:
            return ""

    def select(self, index=None, silent=False):
        if index is None:
            return self._current
        try:
            index = int(index)
        except Exception:
            index = 0
        if index < 0 or index >= len(self._pages):
            index = 0
        if not self._pages:
            return self._current
        self._current = index
        _ttk.Notebook.select(self, index)
        # ارسم الصفحة الجديدة بالكامل قبل ما الدالة ترجع، عشان مايبقاش فيه
        # لحظة الصفحة فيها فاضية والقديمة اتشالت.
        try:
            self.update_idletasks()
        except Exception:
            diag.swallowed()
        self._draw_indicator()
        return index

    def index(self, value):
        if value in ("current", None):
            return self._current
        try:
            return int(value)
        except Exception:
            return self._current

    def tab(self, index, option=None):
        try:
            index = int(index)
        except Exception:
            index = 0
        if 0 <= index < len(self._pages):
            page = self._pages[index]
            if option == "text":
                return i18n_t(page["key"]) if page["key"] else page["text"]
        return ""

    def retranslate(self):
        for position, page in enumerate(self._pages):
            try:
                _ttk.Notebook.tab(self, position, text=i18n_t(page["key"])
                                  if page["key"] else page["text"])
            except Exception:
                diag.swallowed()


# ---------------------------------------------------------------- الكروت
def _rtl():
    try:
        import i18n
        return bool(i18n.is_rtl())
    except Exception:
        return True


def _clamp_pady(value, limit):
    """يقلّل المسافة الرأسية جوه الكارت من غير ما يشيلها."""
    if value in (None, "", 0, "0"):
        return None
    try:
        parts = [int(float(part)) for part in str(value).strip("()").split(",") if part.strip()]
    except Exception:
        return value
    if not parts:
        return None
    if len(parts) == 1:
        parts = [parts[0], parts[0]]
    parts = [min(max(0, parts[0]), limit), min(max(0, parts[1]), limit)]
    return (parts[0], parts[1])


def _recolour_into_card(widget, colors, depth=0):
    """أي عنصر لونه لون الصفحة جوه الكارت ياخد لون الكارت، هو وأولاده كمان."""
    if depth > 4:
        return
    # عنصر عنده توكن لون معناه إن الثيم هو اللي بيحكمه (زي خانة كتابة)،
    # فمينفعش الكارت يغيّر لونه وإلا الخانة تختفي في خلفية الكارت.
    if getattr(widget, "_bg_token", None) in ("field", "button", "accent"):
        for child in widget.winfo_children():
            _recolour_into_card(child, colors, depth + 1)
        return
    try:
        current = widget.cget("background")
    except Exception:
        current = None
    if current and str(current).lower() in (str(colors["bg"]).lower(),
                                            str(colors["surface"]).lower(),
                                            str(colors["elevated"]).lower(),
                                            "#ffffff", "white"):
        try:
            widget.configure(background=colors["card"])
            widget._bg_token = "card"
        except Exception:
            diag.swallowed()
    # الحاويات جوه الكارت لازم تكون بنفس لون الكارت مهما كان لونها الأصلي.
    if isinstance(widget, _tk.Frame):
        try:
            widget.configure(background=colors["card"])
            widget._bg_token = "card"
        except Exception:
            diag.swallowed()
    # مربّع الاختيار بيتلوّن لوحده في tk، فلازم يتظبّط صراحةً.
    try:
        widget.configure(activebackground=colors["card"],
                         selectcolor=colors["card"])
    except Exception:
        diag.swallowed()
    try:
        children = widget.winfo_children()
    except Exception:
        children = []
    for child in children:
        _recolour_into_card(child, colors, depth + 1)


def _pack_options(info, max_pady=None, keep_padx=True):
    """خيارات pack اللي بنعيد بيها الترتيب، من غير ما نغيّر المسافات."""
    options = {}
    for name in ("side", "fill", "expand", "anchor", "ipadx", "ipady"):
        value = info.get(name)
        if value in (None, "", 0, "0"):
            continue
        options[name] = value
    if keep_padx:
        padx = info.get("padx")
        if padx not in (None, "", 0, "0"):
            options["padx"] = padx
    pady = info.get("pady")
    if max_pady is not None:
        pady = _clamp_pady(pady, max_pady)
    if pady not in (None, "", 0, "0"):
        options["pady"] = pady
    return options


def group_cards(page, groups, order=None, pad=6, gap=5, max_pady=2):
    """يجمّع عناصر موجودة جوّه كروت بعنوان فوق كل كارت.

    groups = [(عنوان, [عناصر]), ...]. العناصر بتتنقل بكارت واحد واحد، وترتيب
    العناصر اللي مش في كروت (زي المسافات اللي بتتمدّد) بيتحفظ زي ما هو.
    """
    colors = palette()
    anchor = "e" if _rtl() else "w"
    if order is None:
        order = page.pack_slaves()
    page_info = {}
    for widget in order:
        try:
            page_info[id(widget)] = widget.pack_info()
        except Exception:
            page_info[id(widget)] = {}

    built = []
    for title, kids in groups:
        kids = [k for k in kids if k is not None]
        if not kids:
            continue
        infos = []
        expand = False
        fill_both = False
        for kid in kids:
            try:
                info = kid.pack_info()
            except Exception:
                info = {}
            infos.append(info)
            if str(info.get("expand", "0")) in ("1", "True", "true"):
                expand = True
            if str(info.get("fill", "")) == "both":
                fill_both = True

        head = Label(page, text=i18n_t(title), fg=colors["section"], bg=colors["bg"],
                     font=(FONT_FAMILY, scaled(9), "bold"), anchor=anchor,
                     justify="right" if anchor == "e" else "left")
        head._bg_token = "bg"
        head._fg_token = "section"
        # العنوان بيتخزن بمفتاحه عشان يترجم تاني لما لغة الواجهة تتغيّر
        head._key = title

        card = Frame(page, bg=colors["card"], highlightthickness=1,
                     highlightbackground=colors["card_border"],
                     highlightcolor=colors["card_border"], padx=pad, pady=pad)
        card._bg_token = "card"
        card._border_token = "card_border"
        built.append({"title": title, "kids": kids, "infos": infos, "head": head,
                      "card": card, "expand": expand, "fill_both": fill_both})

    owner = {}
    for position, group in enumerate(built):
        for kid in group["kids"]:
            owner[id(kid)] = position

    for widget in order:
        try:
            widget.pack_forget()
        except Exception:
            diag.swallowed()

    placed = set()
    for widget in order:
        position = owner.get(id(widget))
        if position is None:
            try:
                widget.pack(**_pack_options(page_info[id(widget)]))
            except Exception:
                diag.swallowed()
            continue
        if position in placed:
            continue
        placed.add(position)
        group = built[position]
        try:
            group["head"].pack(fill="x", padx=14, pady=(gap, 2))
            group["card"].pack(fill="both" if (group["expand"] or group["fill_both"]) else "x",
                               expand=group["expand"], padx=14, pady=0)
            # الكارت اتخلق بعد العناصر فهو فوقها في ترتيب الرسم؛ لازم ينزل
            # تحتها عشان يبقى خلفية بس.
            group["card"].lower()
        except Exception:
            diag.swallowed()
        for kid, info in zip(group["kids"], group["infos"]):
            kid._in_card = True
            _recolour_into_card(kid, colors)
            try:
                kid.pack(in_=group["card"], padx=0,
                         **_pack_options(info, max_pady=max_pady, keep_padx=False))
            except Exception:
                diag.swallowed()
    return [group["card"] for group in built]


# ---------------------------------------------------------------- الثيم
def style_tree(dark=None):
    """يلوّن كل عناصر ttk صراحةً حسب الثيم."""
    global _DARK
    if dark is not None:
        _DARK = bool(dark)
    colors = palette()
    style = _ttk.Style()
    try:
        style.theme_use("clam")
    except Exception:
        diag.swallowed()

    font = (FONT_FAMILY, scaled(10))
    font_bold = (FONT_FAMILY, scaled(10), "bold")

    try:
        style.configure(".", background=colors["bg"], foreground=colors["text"],
                        fieldbackground=colors["field"], font=font,
                        bordercolor=colors["border"], focuscolor=colors["accent"])
        style.configure("App.TFrame", background=colors["bg"])
        style.configure("App.TLabel", background=colors["bg"], foreground=colors["text"],
                        font=font)
        style.configure("App.TCheckbutton", background=colors["bg"],
                        foreground=colors["text"], font=font,
                        indicatorcolor=colors["field"],
                        indicatorbackground=colors["field"],
                        indicatorsize=18, indicatormargin=(1, 1, 8, 1),
                        upperbordercolor=colors["border_strong"],
                        lowerbordercolor=colors["border_strong"])
        style.map("App.TCheckbutton",
                  background=[("active", colors["bg"])],
                  foreground=[("active", colors["text"])],
                  indicatorcolor=[("selected", colors["accent"]),
                                  ("!selected", colors["field"])])
        # في الغامق الأزرار الثانوية بتاخد حد 1px واضح (3.7:1) عشان تتفصل عن
        # الخلفية من غير ما نفتّح لون التعبئة. الفاتح زي ما هو بالحرف.
        style.configure("App.TButton", background=colors["button"],
                        foreground=colors["text"], font=font,
                        bordercolor=colors["border_strong"], focuscolor=colors["accent"],
                        relief="solid" if _DARK else "flat",
                        padding=(16, 6) if _DARK else (16, 9))
        style.map("App.TButton",
                  background=[("active", colors["button_hover"]),
                              ("disabled", colors["bg"])],
                  foreground=[("disabled", colors["muted"])])
        style.configure("Accent.TButton", background=colors["accent"],
                        foreground=colors["accent_text"], font=font_bold,
                        bordercolor=colors["accent"], relief="flat",
                        padding=(16, 6) if _DARK else (16, 9))
        style.map("Accent.TButton",
                  background=[("active", colors["accent_hover"]),
                              ("disabled", colors["border"])],
                  foreground=[("disabled", colors["muted"])])
        style.configure("App.TCombobox", fieldbackground=colors["field"],
                        background=colors["button"], foreground=colors["text"],
                        arrowcolor=colors["text"], bordercolor=colors["field_border"],
                        lightcolor=colors["field_border"], darkcolor=colors["field_border"],
                        font=font, padding=(8, 6), arrowsize=14)
        style.map("App.TCombobox",
                  fieldbackground=[("readonly", colors["field"]),
                                   ("disabled", colors["bg"])],
                  foreground=[("disabled", colors["muted"])],
                  bordercolor=[("focus", colors["underline"]),
                               ("active", colors["field_border_hover"]),
                               ("!disabled", colors["field_border"])],
                  lightcolor=[("focus", colors["underline"]),
                              ("active", colors["field_border_hover"]),
                              ("!disabled", colors["field_border"])],
                  darkcolor=[("focus", colors["underline"]),
                             ("active", colors["field_border_hover"]),
                             ("!disabled", colors["field_border"])],
                  selectbackground=[("readonly", colors["field"])],
                  selectforeground=[("readonly", colors["text"])])
        style.configure("App.TEntry", fieldbackground=colors["field"],
                        foreground=colors["text"], bordercolor=colors["field_border"],
                        lightcolor=colors["field_border"], darkcolor=colors["field_border"],
                        insertcolor=colors["text"], font=font, padding=(8, 6))
        style.map("App.TEntry",
                  bordercolor=[("focus", colors["underline"]),
                               ("active", colors["field_border_hover"]),
                               ("!disabled", colors["field_border"])],
                  lightcolor=[("focus", colors["underline"]),
                              ("active", colors["field_border_hover"]),
                              ("!disabled", colors["field_border"])],
                  darkcolor=[("focus", colors["underline"]),
                             ("active", colors["field_border_hover"]),
                             ("!disabled", colors["field_border"])])
        style.configure("App.TSpinbox", fieldbackground=colors["field"],
                        background=colors["button"], foreground=colors["text"],
                        arrowcolor=colors["text"], bordercolor=colors["field_border"],
                        lightcolor=colors["field_border"], darkcolor=colors["field_border"],
                        font=font, padding=(8, 6), arrowsize=14)
        style.map("App.TSpinbox",
                  bordercolor=[("focus", colors["underline"]),
                               ("active", colors["field_border_hover"]),
                               ("!disabled", colors["field_border"])],
                  lightcolor=[("focus", colors["underline"]),
                              ("active", colors["field_border_hover"]),
                              ("!disabled", colors["field_border"])],
                  darkcolor=[("focus", colors["underline"]),
                             ("active", colors["field_border_hover"]),
                             ("!disabled", colors["field_border"])])
        style.configure("App.Horizontal.TProgressbar",
                        background=colors["accent"], troughcolor=colors["surface"],
                        bordercolor=colors["border"], lightcolor=colors["accent"],
                        darkcolor=colors["accent"], thickness=12)
        style.configure("App.Vertical.TScrollbar", background=colors["button"],
                        troughcolor=colors["bg"], bordercolor=colors["bg"],
                        arrowcolor=colors["text"], relief="flat")
        style.configure("App.Horizontal.TScrollbar", background=colors["button"],
                        troughcolor=colors["bg"], bordercolor=colors["bg"],
                        arrowcolor=colors["text"], relief="flat")
        style.configure("App.TNotebook", background=colors["bg"],
                        bordercolor=colors["border"], tabmargins=(0, 4, 0, 0),
                        padding=0)
        tab_font = (FONT_FAMILY, scaled(10))
        # التاب المختار بقى من غير صندوق: نفس خلفية الشريط، نصّه بلون الأكسنت،
        # وشرطة 2px تحت التاب هي اللي بتقول إنه مختار (بترسمها Notebook).
        style.configure("App.TNotebook.Tab", background=colors["bg"],
                        foreground=colors["muted"], font=tab_font,
                        padding=(16, 13), bordercolor=colors["bg"],
                        lightcolor=colors["bg"], darkcolor=colors["bg"],
                        borderwidth=0, relief="flat")
        style.map("App.TNotebook.Tab",
                  background=[("selected", colors["bg"]),
                              ("active", colors["bg"])],
                  foreground=[("selected", colors["underline"]),
                              ("active", colors["text"])],
                  bordercolor=[("selected", colors["bg"])])
        # التاب المختار بيرسم نصّه بإزاحة رأسيّة زيادة قدّام padding العلوي،
        # فبيبان أوطى من التابات التانية. الإزاحة دي متعوّضة هنا صراحةً:
        # نصّف الـpadding فوق والباقي تحت، فالنص بيقعد على نفس السطر بالظبط
        # وارتفاع التاب المختار يفضل نفسه فبيوصل بالصفحة.
        try:
            style.map("App.TNotebook.Tab",
                      padding=[("selected", (16, 9, 16, 17))])
        except Exception:
            diag.swallowed()
        # شيل إطار التركيز المنقّط من على اسم التاب: clam بيرسمه حوالين النص
        # نفسه فبيبان كأنه شطب على الحروف. التاب كله هو اللي بيبان مختار.
        try:
            style.layout("App.TNotebook.Tab", [
                ("Notebook.tab", {"sticky": "nswe", "children": [
                    ("Notebook.padding", {"side": "top", "sticky": "nswe",
                                          "children": [
                                              ("Notebook.label", {"side": "top",
                                                                  "sticky": ""})]})]})])
        except Exception:
            diag.swallowed()
        style.configure("App.Treeview", background=colors["field"],
                        fieldbackground=colors["field"], foreground=colors["text"],
                        bordercolor=colors["field_border"], font=font, rowheight=32)
        style.configure("App.Treeview.Heading", background=colors["surface"],
                        foreground=colors["text"], font=font_bold, relief="flat")
        style.map("App.Treeview.Heading",
                  background=[("active", colors["button_hover"])])
        style.map("App.Treeview",
                  background=[("selected", colors["select"])],
                  foreground=[("selected", colors["text"])])
    except Exception:
        diag.swallowed()
    return style


class Style(_ttk.Style):
    def __init__(self, master=None):
        _ttk.Style.__init__(self, master)
        style_tree()


def apply_theme(root, dark=False):
    """يبدّل الثيم ويطليه على كل العناصر المسجلة."""
    global _DARK
    _DARK = bool(dark)
    style_tree(_DARK)
    colors = palette()
    try:
        root.configure(bg=colors["bg"])
    except Exception:
        diag.swallowed()
    for widget in list(_REGISTRY):
        try:
            if isinstance(widget, (Treeview, TtkCombobox)):
                widget.repaint_colors()
                continue
            widget.repaint_colors()
        except Exception:
            diag.swallowed()
    try:
        for child in root.winfo_children():
            if isinstance(child, _tk.Toplevel):
                child.configure(bg=colors["bg"])
    except Exception:
        diag.swallowed()
    for page in list(_SCROLL_PAGES):
        try:
            if page.winfo_exists():
                page.retint()
        except Exception:
            diag.swallowed()


def refresh_containers():
    """يعيد تلوين الخلفيات والحدود بس (من غير ما يلمس لون النص).

    بيتنادى بعد ما الصفحات تظهر على الشاشة، لأن بعض عناصر tk (زي مربّع
    الاختيار) بترسم خلفيتها أول مرة بلون غير اللون اللي اتظبّط بعد كده.
    """
    colors = palette()
    for widget in list(_REGISTRY):
        token = getattr(widget, "_bg_token", None)
        if not token:
            continue
        try:
            widget.configure(background=colors[token])
        except Exception:
            diag.swallowed()
        border = getattr(widget, "_border_token", None)
        if border:
            try:
                widget.configure(highlightbackground=colors[border],
                                 highlightcolor=colors[border])
            except Exception:
                diag.swallowed()
        try:
            widget.configure(activebackground=colors[token],
                             selectcolor=colors[token])
        except Exception:
            diag.swallowed()


def retranslate_all(root=None):
    for widget in list(_REGISTRY):
        try:
            widget.retranslate()
        except Exception:
            diag.swallowed()


def normalise_cards(root):
    """يرجّع حشوة صفوف الكروت لصفر بعد تبديل اللغة.

    الكروت بتحط صفوفها بحشوة صفر جوه الكارت، وأي إعادة تخطيط بتسيب حشوة
    الكارت نفسه (14) على الصفوف، فالمحتوى كله بيتزحزح شوية كل تبديل لغة.
    """
    for widget in _all_registry():
        if not getattr(widget, "_in_card", False):
            continue
        try:
            if widget.winfo_manager() != "pack":
                continue
            if str(widget.pack_info().get("padx")) not in ("0", "0, 0", "None"):
                widget.pack_configure(padx=0)
        except Exception:
            continue


def _all_registry():
    return list(_REGISTRY)


def refresh_scroll_pages():
    """يعيد حساب شريط التمرير لكل تاب بعد تغيير اللغة.

    من غير كده الشريط بيفضل ظاهر بعد ما النص يقصر/يطول، والكانفس بيضيق
    والمحتوى كله بيتزحزح شوية كل تبديل لغة.
    """
    for page in list(_SCROLL_PAGES):
        try:
            page._on_inner()
        except Exception:
            diag.swallowed()


def direction_all(rtl):
    for widget in list(_REGISTRY):
        try:
            widget.apply_direction(rtl)
        except Exception:
            diag.swallowed()


# ---------------------------------------------------------------- تلميحات
def add_tooltip(widget, text):
    if not text:
        return
    state = {"window": None}

    def show(event=None):
        if state["window"] is not None:
            return
        try:
            x = widget.winfo_rootx() + 10
            y = widget.winfo_rooty() + widget.winfo_height() + 4
            window = _tk.Toplevel(widget)
            window.wm_overrideredirect(True)
            window.wm_geometry("+%d+%d" % (x, y))
            colors = palette()
            label = _tk.Label(window, text=text, background=colors["surface"],
                              foreground=colors["text"], font=(FONT_FAMILY, 9),
                              padx=8, pady=4, relief="solid", borderwidth=1)
            label.pack()
            state["window"] = window
        except Exception:
            state["window"] = None

    def hide(event=None):
        window = state.get("window")
        state["window"] = None
        if window is not None:
            try:
                window.destroy()
            except Exception:
                diag.swallowed()

    try:
        widget.bind("<Enter>", show, add="+")
        widget.bind("<Leave>", hide, add="+")
    except Exception:
        diag.swallowed()


# ---------------------------------------------------------------- الأسماء
class _Namespace:
    def __init__(self, **items):
        self.__dict__.update(items)


tk = _Namespace(Frame=Frame, Label=Label, Button=Button, Checkbutton=Checkbutton,
                Entry=Entry, Text=Text, Toplevel=Toplevel, Canvas=Canvas,
                BooleanVar=_tk.BooleanVar, StringVar=_tk.StringVar,
                IntVar=_tk.IntVar, DoubleVar=_tk.DoubleVar,
                splitlist=lambda value: (value.split() if isinstance(value, str) else list(value)),
                TclError=_tk.TclError)

ttk = _Namespace(Button=TtkButton, Combobox=TtkCombobox, Entry=TtkEntry,
                 Spinbox=TtkSpinbox, Progressbar=TtkProgressbar,
                 Scrollbar=TtkScrollbar, Label=TtkLabel, Frame=TtkFrame,
                 Checkbutton=TtkCheckbutton, Radiobutton=TtkCheckbutton,
                 Treeview=Treeview, Notebook=Notebook, Style=Style,
                 Separator=TtkFrame)

# أسماء مختصرة يستخدمها باقي الكود
Progressbar = TtkProgressbar
Combobox = TtkCombobox
Spinbox = TtkSpinbox
Scrollbar = TtkScrollbar
Tree = Treeview

# إعداد الستايل وقت الاستيراد كان بيعمل نافذة Tk زيادة (مستطيل رمادي 200x200).
# بنعمله بس لو فيه نافذة أصلًا، وإلا بنستنى لحد ما ui.Root() تتنده.
if _tk._default_root is not None:
    style_tree(False)
