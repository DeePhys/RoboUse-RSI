#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: bash environment/install.sh [--env robodojo|robotwin|robocasa|libero-pro] [--policy openwam] [--sources-only]
  --sources-only         Prepare pinned sources without installing Python packages.
  --openwam-python PATH  Reuse an existing OpenWAM service interpreter (with --policy openwam).
EOF
}

start_dir="$PWD"
cd "$(dirname "$0")/.."
benchmark=''
policy=''
existing_python=''
sources_only=false
while (($#)); do
  case "$1" in
    --env|--policy|--openwam-python)
      [[ -n ${2:-} && $2 != --* ]] || { usage >&2; exit 2; }
      case "$1" in
        --env) benchmark=$2 ;;
        --policy) policy=$2 ;;
        --openwam-python) existing_python=$2 ;;
      esac
      shift 2 ;;
    --sources-only) sources_only=true; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
  esac
done
case "$benchmark" in ''|robodojo|robotwin|robocasa|libero-pro) ;; *) usage >&2; exit 2 ;; esac
case "$policy" in ''|openwam) ;; *) usage >&2; exit 2 ;; esac
[[ -n "$benchmark$policy" ]] || { usage >&2; exit 2; }
check_openwam() {
  "$1" - <<'PYTHON'
import sys
from openwam.deploy.server import build_server_from_config
from robouse_rsi.integrations.models.openwam import Model
print(f"OpenWAM service interpreter: {sys.executable}")
PYTHON
}

if [[ -n "$existing_python" ]]; then
  [[ "$policy" == openwam && "$sources_only" == false ]] || { usage >&2; exit 2; }
  [[ "$existing_python" = /* ]] || existing_python="$start_dir/$existing_python"
  check_openwam "$existing_python"
fi
if "$sources_only"; then
  targets=()
  [[ -z "$benchmark" ]] || targets+=("$benchmark")
  [[ -z "$policy" ]] || targets+=("$policy")
  exec python3 environment/prepare_sources.py "${targets[@]}"
fi

export UV_LOCK_TIMEOUT="${UV_LOCK_TIMEOUT:-7200}"
uv_bin=${UV_BIN:-uv}
case "$benchmark" in
  robodojo) bash environment/install-robodojo.sh ;;
  robotwin|robocasa) bash environment/install-benchmark.sh "$benchmark" ;;
  libero-pro)
    python3 environment/prepare_sources.py libero-pro
    sim=.venvs/libero-pro/bin/python
    [[ -x "$sim" ]] || "$uv_bin" venv --python 3.11 .venvs/libero-pro
    "$sim" -c 'import sys; assert sys.version_info[:2] == (3, 11), sys.version'
    "$uv_bin" pip install --python "$sim" --no-deps -r environment/benchmarks/libero-pro-resolved.txt ;;
esac
if [[ "$policy" == openwam && -z "$existing_python" ]]; then
  python3 environment/prepare_sources.py openwam
  policy_python=.venvs/openwam/bin/python
  [[ -x "$policy_python" ]] || "$uv_bin" venv --python 3.11 --seed .venvs/openwam
  "$policy_python" -c 'import sys; assert sys.version_info[:2] == (3, 11), sys.version'
  "$uv_bin" pip install --python "$policy_python" --torch-backend cu128 \
    torch==2.7.1 torchvision==0.22.1 torchaudio==2.7.1
  "$uv_bin" pip install --python "$policy_python" -e '.[runtime]' -e third_party/OpenWAM \
    torch==2.7.1 torchvision==0.22.1 torchaudio==2.7.1
  check_openwam "$policy_python"
fi
