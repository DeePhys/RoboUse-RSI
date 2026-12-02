"""Validate the separately installed geometry required by HexaShell robot cells."""

import hashlib
import json
import shlex
from pathlib import Path

from robouse_rsi.config.robots.robodojo_x5 import ROBOT_MODEL_ROOT
from robouse_rsi.utils.paths import bundled_root

ASSET_MANIFEST = bundled_root() / "assets/manifests/robodojo_robot_geometry.json"


def check_robot_geometry(root=None):
    """Check the complete pinned asset pair without loading models or the simulator.

    The URDF alone is insufficient: multi-view perception also needs the matching
    robot silhouette model. Do not fall back to an unrelated benchmark checkout.
    """
    root = Path(root if root is not None else ROBOT_MODEL_ROOT).expanduser().absolute()
    manifest = json.loads(ASSET_MANIFEST.read_text())
    paths = [(root / item["path"], item) for item in manifest]
    missing = [str(path) for path, _ in paths if not path.is_file()]
    if missing:
        command = shlex.join(
            [
                "python",
                "-m",
                "robouse_rsi",
                "assets",
                "download",
                "--manifest",
                str(ASSET_MANIFEST),
                "--destination",
                str(root),
                "--receipt",
                str(root / "download.json"),
            ]
        )
        raise FileNotFoundError(
            "HexaShell robot geometry is incomplete; missing: "
            + ", ".join(missing)
            + ". Install the pinned URDF and robot mask together: "
            + command
        )
    verified = {}
    for path, item in paths:
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if len(data) != item["size"] or digest != item["sha256"]:
            raise ValueError(f"Robot geometry digest or size mismatch: {path}")
        verified[path.name] = {"path": str(path), "sha256": digest, "size": len(data)}
    return {"geometry_ready": True, "robot_model_root": str(root), "geometry": verified}
