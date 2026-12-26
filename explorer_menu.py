# -*- coding: utf-8 -*-
"""The Explorer right-click entry: "Extract with Sardoon" on any file.

Why this shape:

- HKCU, not HKLM. A per-user install has no business writing machine-wide, and
  HKLM means an administrator prompt for a menu item.
- The "*" class, not a list of extensions. The app already decides by extension
  and content what it can do with a file (subflow_qt/routing.py for the Qt
  window, enqueue for the Tk one), so a list here would be a second copy of that
  decision that goes stale the day a format is added. A type the app cannot use
  gets an answer from the app instead of silence.
- "MultiSelectModel" = "Player": the verb appears for a multi-file selection and
  the shell runs the command once for the whole selection, so every selected
  file arrives in one process instead of one process per file.
- The command runs what the shortcut runs, with the paths after --open-paths. A
  copy that is already running takes them through the session lock port and the
  new process exits without a window (video_clean.open_in_running_copy).
- One key per program, not one key for both. SubFlow (Tk) and SubFlow 4 (Qt)
  install side by side, so each owns its own verb: a shared key meant the second
  install overwrote the first, and either uninstaller deleted the other
  program's menu entry on its way out. A verb left under the old shared name by
  an earlier install is adopted only when it runs this same program.

Windows 11 shows classic verbs like this one under "Show more options". The
compact menu needs a packaged app (IExplorerCommand), which this is not.

Stdlib only: setup.bat and uninstall.bat run this module from the installed
folder, where Qt and tkinter may not be installed at all.
"""
import brand
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

KEY_ROOT = "Software\\Classes"
# Which program a key belongs to: (verb under *\shell, the menu line).
PRODUCTS = {
    "subflow": (brand.PRODUCT_NAME, brand.say("Extract with {product}")),
    "subflow4": (brand.PRODUCT_NAME + "4", brand.say("Extract with {product} 4")),
}
# The Tk program's key is the older one and stays the default, because setup.bat
# runs this module from source where the command line says nothing about which
# program is being installed. The Qt installers name theirs explicitly.
DEFAULT_PRODUCT = "subflow"
VERB = PRODUCTS[DEFAULT_PRODUCT][0]
# Every file, whatever its type: the app answers for a type it cannot use.
KEY_PATH = KEY_ROOT + "\\*\\shell\\" + VERB
LABEL = PRODUCTS[DEFAULT_PRODUCT][1]
OPEN_FLAG = "--open-paths"
PRODUCT_FLAG = "--product"
# A frozen exe names its own product, so a bare --register-shell from the Qt
# build can never write the Tk key. SubFlow4.exe is the Qt program.
# Both names, old and new: a frozen Mihbar4.exe is the Qt program just as
# SubFlow4.exe was, and the guarantee below has to hold after the rename too.
EXE_PRODUCTS = {"subflow": "subflow", "subflow4": "subflow4",
                "mihbar": "subflow", "mihbar4": "subflow4"}
# A selection is a handful of files. The cap keeps one request inside a single
# read on the lock port.
MAX_PATHS = 32
# A token the shell did not expand: %1, %*, %L, %V, %W. Anything else is a real
# path, and Windows file names may contain a percent sign.
PLACEHOLDER = re.compile(r"%[*0-9LVWlw]")


def quote(path):
    """A Windows command-line argument in double quotes."""
    text = str(path)
    if '"' in text:
        raise ValueError("a path cannot carry a quote character on Windows")
    return '"%s"' % text


def command_line(launcher, script=None):
    """What Explorer runs. "%1" is the first selected file.

    The shell appends the rest of the selection for the Player model, and the
    versions that expand %* add it again; paths_from_argv drops the duplicates.
    """
    parts = [quote(launcher)]
    if script:
        parts.append(quote(script))
    parts.append(OPEN_FLAG)
    parts.append('"%1"')
    parts.append("%*")
    return " ".join(parts)


def product_verb(product=DEFAULT_PRODUCT):
    return PRODUCTS[product][0]


def product_label(product=DEFAULT_PRODUCT):
    return PRODUCTS[product][1]


def key_path(product=DEFAULT_PRODUCT):
    """The verb key this product owns. The two products never share one."""
    return KEY_ROOT + "\\*\\shell\\" + product_verb(product)


def product_for_exe(executable):
    """Which product a program file is, from its name alone.

    The path is split on both separators on purpose: a Windows path has to give
    the same answer where the tests run, which is not only Windows.
    """
    name = str(executable or "").replace("\\", "/")
    stem = os.path.splitext(name.rsplit("/", 1)[-1])[0].lower()
    return EXE_PRODUCTS.get(stem, DEFAULT_PRODUCT)


def split_product(argv):
    """(--product name) taken out of argv, and the rest of it.

    Without the flag the running program decides: a frozen SubFlow4.exe is the
    Qt product, everything else is the Tk default. An unknown name is an error
    rather than a silent fallback, because writing the wrong product's key is
    exactly the defect this split exists to stop.
    """
    args = list(argv)
    product = None
    if PRODUCT_FLAG in args:
        at = args.index(PRODUCT_FLAG)
        if at + 1 >= len(args):
            raise ValueError(PRODUCT_FLAG + " needs one of: " + ", ".join(sorted(PRODUCTS)))
        product = args[at + 1]
        if product not in PRODUCTS:
            raise ValueError("unknown product %r; expected one of: %s"
                             % (product, ", ".join(sorted(PRODUCTS))))
        del args[at:at + 2]
    return (product or product_for_exe(sys.executable)), args


def command_launcher(command):
    """The program a verb runs: its first token, unquoted."""
    text = str(command or "").strip()
    if text.startswith('"'):
        end = text.find('"', 1)
        return text[1:end] if end > 0 else text[1:]
    return text.split(" ", 1)[0]


def _folder_of(path):
    """The folder a path is in, split on both separators.

    A Windows path has to give the same answer where the tests run, which is not
    only Windows: `os.path.dirname` on a POSIX box turns `C:\\App\\x.exe` into the
    current directory, and then every path looks like the same folder.
    """
    text = str(path or "").replace("\\", "/")
    folder = text.rsplit("/", 1)[0] if "/" in text else ""
    return folder.lower()


def _same_program(command, launcher):
    """The same program, in the same folder, whatever this build calls its exe.

    The old install wrote the command with the name the exe had then. Comparing
    full paths means a renamed program never recognises its own key, so the key
    it wrote before the rename survives every upgrade pointing at a file the new
    Setup deletes. The folder and the product are what stay the same: the name
    is the one thing a rename is allowed to change.
    """
    if not command or not launcher:
        return False
    ran = command_launcher(command)
    if not ran:
        return False
    if os.path.normcase(os.path.abspath(ran)) == os.path.normcase(os.path.abspath(str(launcher))):
        return True
    if _folder_of(ran) != _folder_of(launcher):
        return False
    return product_for_exe(ran) == product_for_exe(launcher)


def stale_copies(registry, launcher, product):
    """The other products' keys that run this same program, and so are ours."""
    found = []
    for name in sorted(PRODUCTS):
        if name == product:
            continue
        key = key_path(name)
        try:
            with registry.OpenKey(registry.HKEY_CURRENT_USER, key + "\\command") as command:
                value = str(registry.QueryValueEx(command, "")[0])
        except OSError:
            continue
        if _same_program(value, launcher):
            found.append(key)
    return found


def _command_text(registry, key):
    """The command under `key`, or "" when there is nothing to read there."""
    try:
        with registry.OpenKey(registry.HKEY_CURRENT_USER, key + "\\command") as command:
            return str(registry.QueryValueEx(command, "")[0])
    except OSError:
        return ""


def _write_command(registry, key, text):
    with registry.CreateKey(registry.HKEY_CURRENT_USER, key + "\\command") as command:
        registry.SetValueEx(command, "", 0, registry.REG_SZ, text)


def _note(problems, path, error):
    if problems is not None:
        problems.append("%s: %s: %s" % (path, type(error).__name__, error))


def drop_stale_copies(registry, launcher, product, problems=None):
    """Remove this program's verb from another product's key. Returns the keys removed.

    Only a key whose command runs `launcher` is touched: that is this program's
    own entry under a name we no longer write, not the other program's entry.

    A key that will not come out whole - it has a subkey we did not write, or
    its permissions refuse the delete - is put back the way it was found, the
    command included. A label with no command behind it is a dead entry the
    user can see, so a half-done removal is not something to leave behind. The
    keys that could not be removed are named in `problems` when the caller
    passes a list.
    """
    removed = []
    for key in stale_copies(registry, launcher, product):
        text = _command_text(registry, key)
        try:
            registry.DeleteKey(registry.HKEY_CURRENT_USER, key + "\\command")
        except FileNotFoundError:
            pass
        except OSError as error:
            _note(problems, key, error)
            continue
        try:
            registry.DeleteKey(registry.HKEY_CURRENT_USER, key)
        except FileNotFoundError:
            removed.append(key)
            continue
        except OSError as error:
            if text:
                try:
                    _write_command(registry, key, text)
                except OSError as restore_error:
                    _note(problems, key, restore_error)
            _note(problems, key, error)
            continue
        removed.append(key)
    return removed


def drop_dead_copies(registry, launcher, product, problems=None, exists=os.path.exists):
    """Remove this module's other keys whose command names a program that is gone.

    Only two things are ever touched: a key under this module's own PRODUCTS
    names, and only when its command names an executable in the same folder as
    the one being registered that is not there any more. A key pointing at a file
    that still exists is another program's install and is left alone, and so is
    one that names a program in a different folder - this must never reach past
    the copy it is registering.

    The case it exists for: an old install wrote the Qt program's key under the
    shared name, pointing at SubFlow4.exe; this build installs Mihbar4.exe and
    deletes the old exe, so that key would stay behind as a menu entry that
    opens nothing.
    """
    removed = []
    for name in sorted(PRODUCTS):
        if name == product:
            continue
        key = key_path(name)
        text = _command_text(registry, key)
        if not text:
            continue
        ran = command_launcher(text)
        if not ran or _folder_of(ran) != _folder_of(launcher):
            continue
        if exists(ran):
            continue
        try:
            registry.DeleteKey(registry.HKEY_CURRENT_USER, key + "\\command")
        except FileNotFoundError:
            pass
        except OSError as error:
            _note(problems, key, error)
            continue
        try:
            registry.DeleteKey(registry.HKEY_CURRENT_USER, key)
        except FileNotFoundError:
            removed.append(key)
            continue
        except OSError as error:
            if text:
                try:
                    _write_command(registry, key, text)
                except OSError as restore_error:
                    _note(problems, key, restore_error)
            _note(problems, key, error)
            continue
        removed.append(key)
    return removed


def verb_values(icon="", product=DEFAULT_PRODUCT):
    """The values under the key, as data: one place to read and to test."""
    values = [("", product_label(product)), ("MultiSelectModel", "Player")]
    if icon:
        values.append(("Icon", quote(icon)))
    return values


def paths_from_argv(argv):
    """The file paths after --open-paths, in order, without duplicates."""
    args = list(argv)
    try:
        start = args.index(OPEN_FLAG) + 1
    except ValueError:
        return []
    paths = []
    for token in args[start:]:
        text = str(token).strip().strip('"')
        if not text or text.startswith("-") or PLACEHOLDER.fullmatch(text):
            continue
        if text not in paths:
            paths.append(text)
    return paths[:MAX_PATHS]


def launcher_and_script(frozen=None, executable=None, here=None):
    """(launcher, script) for this copy of the program.

    Frozen: the exe itself. From source: pythonw next to the running python,
    with the installed folder's video_clean.py - the same program the shortcut
    starts, so a right-click and the shortcut cannot open two different windows.
    """
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    executable = executable or sys.executable
    here = here or HERE
    if frozen:
        return executable, None
    folder = os.path.dirname(os.path.abspath(executable))
    windowless = os.path.join(folder, "pythonw.exe")
    launcher = windowless if os.path.exists(windowless) else executable
    return launcher, os.path.join(here, "video_clean.py")


def icon_path(here=None, launcher=None):
    """app.ico next to the program, or the program's own icon when it is gone."""
    icon = os.path.join(here or HERE, "app.ico")
    return icon if os.path.exists(icon) else (launcher or "")


def _winreg():
    if os.name != "nt":
        return None
    import winreg
    return winreg


def register(launcher, script=None, icon="", registry=None, product=DEFAULT_PRODUCT,
             exists=os.path.exists):
    """Write this product's verb for this user. Returns (ok, detail)."""
    registry = registry or _winreg()
    if registry is None:
        return False, "the Explorer entry is a Windows feature; nothing was written"
    key = key_path(product)
    try:
        with registry.CreateKey(registry.HKEY_CURRENT_USER, key) as verb:
            for name, value in verb_values(icon, product):
                registry.SetValueEx(verb, name, 0, registry.REG_SZ, value)
            with registry.CreateKey(verb, "command") as command:
                registry.SetValueEx(command, "", 0, registry.REG_SZ,
                                    command_line(launcher, script))
    except Exception as error:
        return False, "%s: %s" % (type(error).__name__, error)
    # The entry exists now, and only then is the old name cleared. Housekeeping
    # that fails leaves a duplicate entry, which is the smaller thing to leave:
    # a registration that never happened costs the user the menu item itself.
    problems = []
    try:
        drop_stale_copies(registry, launcher, product, problems)
    except Exception as error:
        problems.append("%s: %s" % (type(error).__name__, error))
    try:
        drop_dead_copies(registry, launcher, product, problems, exists=exists)
    except Exception as error:
        problems.append("%s: %s" % (type(error).__name__, error))
    if problems:
        return True, "%s (the old key was left in place: %s)" % (key, "; ".join(problems))
    return True, key


def unregister(registry=None, product=DEFAULT_PRODUCT, launcher=""):
    """Remove this product's verb. A key that is not there is not a failure.

    Only this product's key goes, plus a copy of this same program left under
    another product's key by an older install. The other program's own entry is
    never touched, which is the whole point: uninstalling one program must not
    take the other program's menu item with it.
    """
    registry = registry or _winreg()
    if registry is None:
        return False, "the Explorer entry is a Windows feature; nothing was removed"
    key = key_path(product)
    problems = []
    text = _command_text(registry, key)
    for path in (key + "\\command", key):
        try:
            registry.DeleteKey(registry.HKEY_CURRENT_USER, path)
        except FileNotFoundError:
            pass
        except OSError as error:
            _note(problems, path, error)
            if path == key and text:
                # Something we did not write keeps the key alive. Give the
                # command back rather than leave a label with nothing behind it,
                # and say what could not be removed.
                try:
                    _write_command(registry, key, text)
                except OSError as restore_error:
                    _note(problems, path, restore_error)
    if launcher:
        try:
            drop_stale_copies(registry, launcher, product, problems)
        except Exception as error:
            _note(problems, key, error)
    if problems:
        return False, "; ".join(problems)
    return True, key


def installed_command(registry=None, product=DEFAULT_PRODUCT):
    """What the verb runs right now, or "" when there is no verb."""
    registry = registry or _winreg()
    if registry is None:
        return ""
    try:
        with registry.OpenKey(registry.HKEY_CURRENT_USER,
                              key_path(product) + "\\command") as key:
            return str(registry.QueryValueEx(key, "")[0])
    except OSError:
        return ""


def main(argv):
    """--register-shell / --unregister-shell / --show-shell.

    setup.bat, uninstall.bat and the NSIS/Inno installers call this instead of
    writing registry values themselves, so there is one copy of the values.
    """
    try:
        product, rest = split_product(argv)
    except ValueError as error:
        print(error)
        return 2
    mode = rest[0] if rest else ""
    if mode == "--register-shell":
        launcher, script = launcher_and_script()
        ok, detail = register(launcher, script, icon_path(launcher=launcher), product=product)
        print(("registered: " if ok else "NOT registered: ") + detail)
        return 0 if ok else 1
    if mode == "--unregister-shell":
        launcher, _script = launcher_and_script()
        ok, detail = unregister(product=product, launcher=launcher)
        print(("removed: " if ok else "NOT removed: ") + detail)
        return 0 if ok else 1
    if mode == "--show-shell":
        print(installed_command(product=product) or "(no Explorer entry)")
        return 0
    print("usage: explorer_menu.py --register-shell | --unregister-shell | --show-shell"
          " [--product %s]" % "|".join(sorted(PRODUCTS)))
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
