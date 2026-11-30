#!/usr/bin/env bash
# Install the inference transport only; do not rebuild a simulator or model stack.
set -euo pipefail

project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
python_path=${1:-"$project_dir/.venv/bin/python"}
if [[ $# -gt 1 || "${1:-}" == --help || "${1:-}" == -h ]]; then
  printf 'Usage: [ROBOUSE_RSI_SETUP_NATIVE_FFMPEG=1] bash environment/setup-roboscope.sh [virtualenv-python]\n'
  exit "$(( $# > 1 ))"
fi
if [[ ! -x "$python_path" ]]; then
  printf 'Python is not executable: %s\n' "$python_path" >&2
  exit 1
fi

kit_version=0.8.0b33
kit_revision=9174d1b6fb557c0285deb4b3d7d28cc66e2f4ba4
snapshot=$(mktemp)
trap 'rm -f -- "$snapshot"' EXIT

"$python_path" - "$snapshot" <<'PY'
import importlib.metadata as metadata
import json
import sys
from pathlib import Path

if sys.version_info < (3, 11):
    raise SystemExit("RoboScope Kit requires Python 3.11 or newer.")
if sys.prefix == sys.base_prefix:
    raise SystemExit("Select a virtual environment; this installer does not modify system Python.")
try:
    version = metadata.version("numpy")
except metadata.PackageNotFoundError:
    raise SystemExit("Install the validated model/runtime NumPy dependency before RoboScope Kit.")
if tuple(map(int, version.split(".")[:2])) < (1, 24):
    raise SystemExit("RoboScope Kit requires NumPy >= 1.24; update the model/runtime environment separately.")
preserved = {}
for package in metadata.distributions():
    name = package.metadata["Name"].lower().replace("_", "-")
    if name in {"torch", "torchvision", "torchaudio", "numpy", "triton"} or name.startswith("nvidia-"):
        preserved[name] = package.version
Path(sys.argv[1]).write_text(json.dumps(preserved))
PY

# Framework environments may deliberately omit pip. ensurepip uses the bundled
# installer and does not resolve or upgrade model/runtime dependencies.
if ! "$python_path" -m pip --version >/dev/null 2>&1; then
  "$python_path" -m ensurepip
fi

if ! "$python_path" -c 'import msgpack' >/dev/null 2>&1; then
  "$python_path" -m pip --disable-pip-version-check install --no-deps \
    --only-binary=:all: --index-url https://pypi.org/simple 'msgpack==1.2.4'
fi
"$python_path" - <<'PY'
from importlib.metadata import version

installed = tuple(map(int, version("msgpack").split(".")[:3]))
if not (1, 0, 8) <= installed < (2, 0, 0):
    raise SystemExit("Existing msgpack must satisfy >=1.0.8,<2; resolve this environment separately.")
PY

if ! "$python_path" -m pip --disable-pip-version-check install --no-deps \
  --only-binary=:all: --index-url https://pypi.org/simple "roboscope-kit==$kit_version"; then
  printf 'Pinned wheel unavailable; installing exact source revision %s.\n' "$kit_revision" >&2
  "$python_path" -m pip --disable-pip-version-check install --no-deps \
    "roboscope-kit @ git+https://github.com/MINT-SJTU/RoboScope-Kit.git@$kit_revision#subdirectory=packages/roboscope-kit"
fi

"$python_path" - "$snapshot" "$kit_version" <<'PY'
import importlib.metadata as metadata
import json
import sys
from pathlib import Path

from roboscope_kit.client import PolicyClient
from roboscope_kit.policy import Policy

expected = json.loads(Path(sys.argv[1]).read_text())
changed = {name: (before, metadata.version(name)) for name, before in expected.items()
           if metadata.version(name) != before}
if changed:
    raise SystemExit(f"Unexpected model/runtime dependency changes: {changed}")
actual = metadata.version("roboscope-kit")
if actual != sys.argv[2]:
    raise SystemExit(f"Expected RoboScope Kit {sys.argv[2]}, found {actual}")
print(json.dumps({"python": sys.executable, "roboscope-kit": actual,
                  "msgpack": metadata.version("msgpack"), "preserved": expected,
                  "imports": [Policy.__name__, PolicyClient.__name__]}, indent=2))
PY

# Native RoboDojo evaluation invokes `ffmpeg` by name. Reuse the video binary
# bundled with the existing imageio-ffmpeg installation; never install a system
# package or overwrite an existing executable.
if [[ "${ROBOUSE_RSI_SETUP_NATIVE_FFMPEG:-0}" == 1 ]]; then
  "$python_path" - <<'PY'
import os
import sys
from pathlib import Path

import imageio_ffmpeg

target = Path(sys.executable).parent / "ffmpeg"
if not target.exists() and not target.is_symlink():
    source = Path(imageio_ffmpeg.get_ffmpeg_exe())
    if not source.is_file() or not os.access(source, os.X_OK):
        raise SystemExit(f"Bundled FFmpeg is not executable: {source}")
    target.symlink_to(source)
if not target.is_file() or not os.access(target, os.X_OK):
    raise SystemExit(f"Existing FFmpeg entry is unusable; inspect without overwriting: {target}")
print(f"Native evaluation FFmpeg: {target}")
PY
fi
