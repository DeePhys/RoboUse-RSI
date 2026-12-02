#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
# The launcher selects the supported simulator; explicit user overrides are preserved.
export ROBOUSE_RSI_TRIAL_RESULTS_ROOT="$ROOT/runs/services-robodojo"
exec bash "$ROOT/robouse_rsi/cli/scripts/run_icl.sh" 1 xhigh anchored "${1:-10}"
