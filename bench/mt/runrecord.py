# -*- coding: utf-8 -*-
"""What a benchmark run was, written beside its output.

A score whose settings nobody recorded cannot be reproduced or compared: the
same engine at CTranslate2's default thread count measured 29.28 / 55.40 where
this repository recorded 29.35 / 55.54, and that difference reads as "the
engine got worse" when nothing about the engine changed.

`quality.py` writes the record next to the hypotheses it produced, and
`score.py` copies it into `metrics.json`, so the table can state the thread
count with the number instead of leaving it to the machine that happened to run.
"""
import json
import os

SUFFIX = ".run.json"


def path_for(out):
    """The sidecar that belongs to a hypotheses file."""
    return out + SUFFIX


def write_run_settings(out, run):
    """Record the settings a run was produced with, beside its hypotheses."""
    with open(path_for(out), "w", encoding="utf-8") as handle:
        json.dump(dict(run or {}), handle, indent=1, sort_keys=True)
    return path_for(out)


def run_settings(out):
    """The settings recorded for a hypotheses file, or {} if there are none."""
    path = path_for(out)
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}
