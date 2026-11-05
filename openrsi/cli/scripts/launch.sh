#!/usr/bin/env bash
# Launch one YAML/JSON recipe; runtime owns execution and child cleanup.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
CONFIG_PATH=${1:?Usage: launch.sh CONFIG.yaml [--dry-run] [--set OPTION=VALUE]}
shift
exec "${OPENRSI_PYTHON:-$ROOT/.venv/bin/python}" -m openrsi.cli.main launch --config "$CONFIG_PATH" "$@"
