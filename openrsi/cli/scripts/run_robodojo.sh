#!/usr/bin/env bash
# Exactly one task episode; the existing launcher owns subprocess cleanup.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
# The launcher selects the supported simulator; explicit user overrides are preserved.
export OPENRSI_TRIAL_RESULTS_ROOT="$ROOT/runs/services-robodojo"
exec bash "$ROOT/openrsi/cli/scripts/run_icl.sh" 1 xhigh anchored "${1:-10}"
