# -*- coding: utf-8 -*-
"""Where Subtitle Edit is, in one place.

Two callers ask this module and neither keeps a list of its own: the setup report
(bootstrap.py), and the feature that opens the editor (video_clean.find_subtitle_edit).
Before it existed there were two lists - bootstrap's two Program Files paths, and the
sweep in find_subtitle_edit that also looks under ProgramFiles, ProgramFiles(x86) and
LOCALAPPDATA - so a machine where Subtitle Edit lived anywhere else got "not
installed" from the report and a working editor from the app a minute later.

It is also a seam: a test can ask this question of the app without importing
video_clean, which imports tkinter and exits at import time when a file is missing.
Anything else that needs one answer without dragging that in can hang here.

This module holds the only list of those places. If it ever grows a second one - a
"paths the report needs that the feature does not" - the defect is back with better
paperwork. Add to PATHS or FOLDERS, or change the roots in find(); do not add a
second search beside them.
"""
import os

# Where an installer puts it. Kept first because it is the common case and costs two
# stat calls.
PATHS = [
    r"C:\Program Files\Subtitle Edit\SubtitleEdit.exe",
    r"C:\Program Files (x86)\Subtitle Edit\SubtitleEdit.exe",
]

# The folder names it can sit under in each root below: "Subtitle Edit" is the
# installer's own name, "SubtitleEdit" is what a portable copy unpacks to.
FOLDERS = ("Subtitle Edit", "SubtitleEdit")


def find():
    """The exe, or "" when this machine has none."""
    for path in PATHS:
        if os.path.exists(path):
            return path
    for root in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                 os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                 os.environ.get("LOCALAPPDATA", "")):
        if not root or not os.path.isdir(root):
            continue
        for folder in FOLDERS:
            candidate = os.path.join(root, folder, "SubtitleEdit.exe")
            if os.path.exists(candidate):
                return candidate
    return ""
