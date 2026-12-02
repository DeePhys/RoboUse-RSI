#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 environment/setup-benchmarks.py --prepare
python3 environment/prepare_sources.py openwam
export PATH="$HOME/.local/bin:$PATH"
export UV_HTTP_TIMEOUT=600 UV_CONCURRENT_DOWNLOADS=8 UV_LOCK_TIMEOUT=7200
mkdir -p "$HOME/.cache/robouse-rsi-wheels/ready"
if [[ ! -x .venv/bin/python ]]; then
  uv venv --python 3.12 --seed .venv
fi
.venv/bin/python -c 'import sys; assert sys.version_info[:2] == (3, 12), sys.version'
uv pip install --python .venv/bin/python --no-deps \
  --override environment/controller/unified-overrides.txt \
  -r environment/controller/unified-resolved.txt \
  --extra-index-url https://pypi.nvidia.com \
  --extra-index-url https://download.pytorch.org/whl/cu128 \
  --find-links "$HOME/.cache/robouse-rsi-wheels/ready" \
  --index-strategy unsafe-best-match
.venv/bin/python - <<'PYTHON'
from pathlib import Path
import imageio_ffmpeg
p = Path('.venv/bin/ffmpeg')
if not p.exists():
    p.symlink_to(imageio_ffmpeg.get_ffmpeg_exe())
PYTHON
.venv/bin/python environment/setup-benchmarks.py
.venv/bin/python -m pytest -q tests
.venv/bin/python environment/controller/smoke-unified.py models

# The controller/model snapshot is not the RoboDojo simulation environment.
printf '%s\n' 'RoboDojo: install its supported runtime with bash environment/install-robodojo.sh'
