#!/usr/bin/env bash
# Both rigid and cloth tasks use the upstream-compatible Python 3.11 / Sim 5.1 runtime.
set -euo pipefail
cd "$(dirname "$0")/.."
export OPENRSI_ROBODOJO_VENV="${OPENRSI_ROBODOJO_VENV:-.venvs/robodojo}"
bash environment/install-robodojo-cloth.sh
