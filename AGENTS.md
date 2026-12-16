# Working rules

Two agents work in this repository. These rules keep them out of each other's way.

## main

No direct pushes to `main`. No merge to `main` while CI is red. Both sides have agreed to
this; it is a working rule, not a GitHub setting - branch protection is not available on this
private repository without a paid plan.

## Who owns what

**This side** owns the Qt one-workspace UI and the translation and quality path:

- `subflow_qt/` (the one-workspace UI) and `subflow_qt_main.py`
- the editor page and its document layer: `subflow_qt/pages_editor.py`, `editor_document.py`
- `langs.py`, `translate.py`, `translation_qa.py`, `tighten.py`
- `tools/measure.py`, `portable.py`, `project_memory.py`

**The other side** owns the Tk path and the project machinery:

- `video_clean.py`, `ui.py`, `tk_project_adapter.py`
- `job_queue.py`
- the project store internals: `project_store.py`, `project_controller.py`,
  `project_writer.py`, `project_session.py`
- the confidence signals

Shared, not owned, until the duplicate context and glossary work is reconciled: `hymt3.py`,
`glossary_tm.py`, `tm.py`, `engine_resilience.py` and their tests. Both sides have written
into this ground; treat those files as a conversation, not a territory.

Other files both sides touch (`engine.py`, `setup.bat`, `uninstall.bat`, `check_release.py`,
`lang.json`, the installer scripts) are nobody's private property either. The next rule
applies to all of them.

## Do not edit the other side's files silently

You may change a file the other side owns when your work genuinely needs it. Say so in the
pull request description: which file, why, and what changed. A change with no note reads as a
collision waiting to happen.

## One patch at a time, CI-verified

Every patch is CI-verified before the next one is written. A red run stops the chain: fix it
or revert it, do not build on top of it.

## Tests are promises

Never delete or weaken a test to make a run pass. If a test no longer expresses a promise the
product still makes, say which test and why in the pull request, and say what now covers that
promise instead.
