#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
benchmark=${1:?Usage: bash environment/install-benchmark.sh robotwin|robocasa}
case "$benchmark" in robotwin|robocasa) ;; *) echo "Unknown benchmark: $benchmark" >&2; exit 2 ;; esac
python3 environment/prepare_sources.py "$benchmark"
uv_bin=${UV_BIN:-uv}
if [[ -z ${UV_BIN:-} ]] && ! command -v uv >/dev/null; then
  uv_bin="$HOME/.local/bin/uv"
fi
export UV_HTTP_TIMEOUT=120 UV_LOCK_TIMEOUT=7200
python=".venvs/$benchmark/bin/python"
if [[ ! -x "$python" ]]; then
  "$uv_bin" python install 3.10
  "$uv_bin" venv --python 3.10 --managed-python --seed ".venvs/$benchmark"
fi
"$python" -c 'import sys; assert sys.version_info[:2] == (3, 10), sys.version'
if [[ -f "environment/benchmarks/$benchmark-resolved.txt" ]]; then
  "$uv_bin" pip install --python "$python" --no-deps -r "environment/benchmarks/$benchmark-resolved.txt"
else
  "$uv_bin" pip install --python "$python" -r "environment/benchmarks/$benchmark-requirements.in"
fi
"$uv_bin" pip install --python "$python" --no-deps -e .
if [[ "$benchmark" == robotwin ]]; then
  "$python" environment/benchmarks/apply-robotwin-compat.py
  export CUDA_HOME="${CUDA_HOME:-$PWD/.tools/cuda-12.1}"
  export PATH="$CUDA_HOME/bin:$PWD/.venvs/robotwin/bin:$PATH"
  export TORCH_CUDA_ARCH_LIST="${TORCH_CUDA_ARCH_LIST:-8.9}"
  export MAX_JOBS="${MAX_JOBS:-2}"
  [[ -x "$CUDA_HOME/bin/nvcc" ]] || { echo "CUDA 12.1 compiler missing: $CUDA_HOME/bin/nvcc" >&2; exit 1; }
  "$uv_bin" pip install --python "$python" --no-deps --no-build-isolation -e third_party/RoboTwin/envs/curobo
fi
