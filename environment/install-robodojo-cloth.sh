#!/usr/bin/env bash
set -euo pipefail
project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$project_dir"
python3 environment/setup-benchmarks.py --prepare
benchmark_venv="${ROBOUSE_RSI_ROBODOJO_VENV:-.venvs/robodojo-cloth}"
if [[ ! -x "$benchmark_venv/bin/python" ]]; then
  uv venv --python 3.11 --seed "$benchmark_venv"
fi
"$benchmark_venv/bin/python" -c 'import sys; assert sys.version_info[:2] == (3, 11), sys.version'
# The resolved file incorporates the documented Starlette override. Do not
# re-resolve IsaacLab's livestream dependencies during installation.
env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u http_proxy -u https_proxy -u all_proxy \
  UV_HTTP_TIMEOUT=600 uv pip install --python "$benchmark_venv/bin/python" \
  --no-deps -r environment/benchmarks/robodojo-cloth-resolved.txt \
  --extra-index-url https://pypi.nvidia.com --index-strategy unsafe-best-match
"$benchmark_venv/bin/python" - <<'PY'
from pathlib import Path
import imageio_ffmpeg
import sys
path = Path(sys.executable).parent / 'ffmpeg'
if not path.exists():
    path.symlink_to(imageio_ffmpeg.get_ffmpeg_exe())
PY
"$benchmark_venv/bin/python" environment/setup-benchmarks.py

"$benchmark_venv/bin/python" -c 'from robouse_rsi.config.integrations.benchmark_runtime import validate_runtime; validate_runtime()'
