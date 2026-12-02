#!/usr/bin/env bash
# Compatibility entrypoint; config owns defaults and runtime owns trial execution.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
exec "${ROBOUSE_RSI_POLICY_PYTHON:-$ROOT/.venv/bin/python}" -m robouse_rsi.cli.main icl-batch "$@"
