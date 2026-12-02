#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
exec "${ROBOUSE_RSI_POLICY_PYTHON:-$ROOT/.venv/bin/python}" -m robouse_rsi.cli.main icl-batch "$@"
