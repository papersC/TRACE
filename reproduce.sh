#!/usr/bin/env bash
# One-shot reproduction (same steps as `make all`; does not need make).
#   WORKERS=4 CORES=0-3 ./reproduce.sh
set -euo pipefail
cd "$(dirname "$0")"
WORKERS="${WORKERS:-4}"
CORES="${CORES:-0-3}"
RUN=""
command -v taskset >/dev/null && RUN="taskset -c ${CORES}"
if [ ! -f .venv/.done ] || [ requirements.txt -nt .venv/.done ]; then
  python3 -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
  touch .venv/.done
fi
$RUN .venv/bin/python scripts/run_experiments.py --workers "$WORKERS"
.venv/bin/python scripts/build_tables.py
.venv/bin/python scripts/build_figures.py
$RUN .venv/bin/python -m pytest -q tests
