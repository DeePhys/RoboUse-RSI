#!/usr/bin/env bash
# Compatibility entrypoint; runtime owns interpreter and environment setup.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
exec bash "$ROOT/openrsi/runtime/launch/environment.sh" "$@"
