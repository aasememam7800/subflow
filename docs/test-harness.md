# Test harness notes

Constraints the harness lives with, written down so they are not rediscovered as
surprises.

## Qt tests cannot run in the development sandbox

PySide6 is not installed there, and installing it is not part of the setup. The
Qt test files (`tests/test_qt*.py`, and anything importing `subflow_qt.window`)
therefore run in CI only.

What that costs, so it is planned for and not complained about later:

- A local green run of a non-Qt file says nothing about the Qt files. The only
  full answer for a Qt change is CI on the pushed head.
- Every Qt fix costs one CI round-trip, and a shard takes 10 to 12 minutes when
  it is slow rather than broken. Fixes are batched for that reason.
- The shard plan matters more than it looks: a Qt file that lands in a slow shard
  costs the whole shard's wall time before anyone reads a result.
- A Qt failure arrives as a test name and a traceback in the job log, never as a
  local reproduction. Reading the log is the debugging step, and a shard that
  stops printing is not the same as a shard that is slow: check the timestamps
  between dots before calling it a hang.

## Shard 3 is the slow one

`tests/test_qt.py` carries 136 tests that open a window and probe media through
ffmpeg, and it lands in shard 3. Ten to twelve minutes is normal for that shard;
silence for that long in the middle of the file is not. The rule of thumb: dots
with gaps of ten or twelve seconds are progress, and no new dot for several
minutes is a hang worth reading the log for.
