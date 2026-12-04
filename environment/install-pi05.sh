#!/usr/bin/env bash
set -euo pipefail
project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$project_dir"
[[ -f third_party/FlashVLA/flashvla/policies/pi05/modeling_pi05.py ]] || {
  echo 'Prepare the pinned FlashVLA checkout from environment/sources/model-sources.json first.' >&2
  exit 1
}
.venv/bin/python -m venv .venvs/pi05
.venvs/pi05/bin/python - <<'PY'
from pathlib import Path
import site
root = Path.cwd()
Path(site.getsitepackages()[0], 'robouse-rsi-shared.pth').write_text('\n'.join(map(str, [
    root / '.venv/lib/python3.12/site-packages', root / 'third_party/FlashVLA', root,
])) + '\n')
PY
# The overlay deliberately retains shared torch rather than asking LeRobot's
# historical constraints to replace the validated simulator torch installation.
uv pip install --python .venvs/pi05/bin/python --no-deps lerobot==0.5.1
uv pip install --python .venvs/pi05/bin/python transformers==4.57.6 huggingface-hub==0.36.2 \
  numpy==2.3.5 av==16.0.1 datasets==4.8.5 pyserial==3.5 deepdiff==9.1.0
