#!/bin/bash
# Create .venv with Python 3.10+ and install dependencies. Override the interpreter with PYTHON=/path/to/python.
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-}"
if [ -z "$PY" ]; then
  for c in python3.13 python3.12 python3.11 python3.10 python3 python; do
    if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then PY="$c"; break; fi
  done
fi
[ -z "$PY" ] && { echo "Python 3.10 or newer is required."; exit 1; }
[ -d .venv ] || "$PY" -m venv .venv
./.venv/bin/pip install -q --upgrade pip
./.venv/bin/pip install -q -r requirements-local.txt
echo "venv ready: $(./.venv/bin/python --version)"
