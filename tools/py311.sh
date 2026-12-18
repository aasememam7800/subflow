#!/usr/bin/env bash
# The interpreter the tests run on, created once and then reused.
#
# tools/run_tests.py refuses any Python that is not 3.11, because that is what
# Windows CI uses and a local run on another version fails as a load error
# rather than as a wrong interpreter. This script makes the right interpreter
# exist and prints its path on stdout, so a gate run is:
#
#     PY=$(tools/py311.sh) && "$PY" tools/run_tests.py --check-baseline
#
# It is idempotent: with the environment already built it only prints the path.
# Progress goes to stderr, so the only thing on stdout is the interpreter.
#
# The environment lives under $HOME, not /tmp: /tmp does not survive a reboot
# and a missing environment would otherwise turn every gate run into exit 2.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV="${SUBFLOW_PY311_VENV:-$HOME/.cache/subflow-py311/venv}"
PYTHON="$VENV/bin/python"

if [ -x "$PYTHON" ] && "$PYTHON" -c 'import sys; raise SystemExit(0 if sys.version_info[:2]==(3,11) else 1)' 2>/dev/null; then
    echo "$PYTHON"
    exit 0
fi

if ! command -v uv >/dev/null 2>&1; then
    echo "uv is needed to create the Python 3.11 environment: https://docs.astral.sh/uv/" >&2
    exit 1
fi

echo "creating the Python 3.11 environment in $VENV" >&2
uv python install 3.11 >&2
mkdir -p "$(dirname "$VENV")"
uv venv --python 3.11 "$VENV" >&2
uv pip install --python "$PYTHON" -r "$ROOT/requirements-qt.txt" >&2

echo "$PYTHON"
