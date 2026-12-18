# -*- coding: utf-8 -*-
"""The Explorer right-click entry: "Extract with SubFlow" on any file.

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

Windows 11 shows classic verbs like this one under "Show more options". The
compact menu needs a packaged app (IExplorerCommand), which this is not.

Stdlib only: setup.bat and uninstall.bat run this module from the installed
folder, where Qt and tkinter may not be installed at all.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

KEY_ROOT = "Software\\Classes"
VERB = "SubFlow"
# Every file, whatever its type: the app answers for a type it cannot use.
KEY_PATH = KEY_ROOT + "\\*\\shell\\" + VERB
LABEL = "Extract with SubFlow"
OPEN_FLAG = "--open-paths"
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


def verb_values(icon=""):
    """The values under KEY_PATH, as data: one place to read and to test."""
    values = [("", LABEL), ("MultiSelectModel", "Player")]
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


def register(launcher, script=None, icon="", registry=None):
    """Write the verb for this user. Returns (ok, detail)."""
    registry = registry or _winreg()
    if registry is None:
        return False, "the Explorer entry is a Windows feature; nothing was written"
    try:
        with registry.CreateKey(registry.HKEY_CURRENT_USER, KEY_PATH) as verb:
            for name, value in verb_values(icon):
                registry.SetValueEx(verb, name, 0, registry.REG_SZ, value)
            with registry.CreateKey(verb, "command") as command:
                registry.SetValueEx(command, "", 0, registry.REG_SZ,
                                    command_line(launcher, script))
    except Exception as error:
        return False, "%s: %s" % (type(error).__name__, error)
    return True, KEY_PATH


def unregister(registry=None):
    """Remove the verb. A key that is not there is not a failure."""
    registry = registry or _winreg()
    if registry is None:
        return False, "the Explorer entry is a Windows feature; nothing was removed"
    for path in (KEY_PATH + "\\command", KEY_PATH):
        try:
            registry.DeleteKey(registry.HKEY_CURRENT_USER, path)
        except FileNotFoundError:
            pass
        except OSError as error:
            return False, "%s: %s" % (path, error)
    return True, KEY_PATH


def installed_command(registry=None):
    """What the verb runs right now, or "" when there is no verb."""
    registry = registry or _winreg()
    if registry is None:
        return ""
    try:
        with registry.OpenKey(registry.HKEY_CURRENT_USER, KEY_PATH + "\\command") as key:
            return str(registry.QueryValueEx(key, "")[0])
    except OSError:
        return ""


def main(argv):
    """--register-shell / --unregister-shell / --show-shell.

    setup.bat, uninstall.bat and the NSIS/Inno installers call this instead of
    writing registry values themselves, so there is one copy of the values.
    """
    mode = argv[0] if argv else ""
    if mode == "--register-shell":
        launcher, script = launcher_and_script()
        ok, detail = register(launcher, script, icon_path(launcher=launcher))
        print(("registered: " if ok else "NOT registered: ") + detail)
        return 0 if ok else 1
    if mode == "--unregister-shell":
        ok, detail = unregister()
        print(("removed: " if ok else "NOT removed: ") + detail)
        return 0 if ok else 1
    if mode == "--show-shell":
        print(installed_command() or "(no Explorer entry)")
        return 0
    print("usage: explorer_menu.py --register-shell | --unregister-shell | --show-shell")
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
