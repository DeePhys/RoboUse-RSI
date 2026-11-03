#!/usr/bin/env bash
set -euo pipefail
project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$project_dir"
if [[ ! -x .venvs/robodojo-cloth/bin/python ]]; then
  uv venv --python 3.11 --seed .venvs/robodojo-cloth
fi
.venvs/robodojo-cloth/bin/python -c 'import sys; assert sys.version_info[:2] == (3, 11), sys.version'
# The resolved file incorporates the documented Starlette override. Do not
# re-resolve IsaacLab's livestream dependencies during installation.
env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u http_proxy -u https_proxy -u all_proxy \
  UV_HTTP_TIMEOUT=600 uv pip install --python .venvs/robodojo-cloth/bin/python \
  --no-deps -r environment/robodojo-cloth-resolved.txt \
  --extra-index-url https://pypi.nvidia.com --index-strategy unsafe-best-match
.venvs/robodojo-cloth/bin/python - <<'PY'
from pathlib import Path
import imageio_ffmpeg
path = Path('.venvs/robodojo-cloth/bin/ffmpeg')
if not path.exists():
    path.symlink_to(imageio_ffmpeg.get_ffmpeg_exe())
PY
.venvs/robodojo-cloth/bin/python environment/setup-benchmarks.py
