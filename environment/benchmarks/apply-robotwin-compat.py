"""Apply RoboTwin's documented MPLib screw-planner compatibility adjustment.

Reference: third_party/RoboTwin/scripts/_install.sh and the official installation guide.
Use the RoboTwin interpreter. Atomic replacement avoids modifying uv's hardlinked cache.
"""

from importlib.metadata import distribution
from pathlib import Path

path = Path(distribution("mplib").locate_file("mplib/planner.py"))
old = "if np.linalg.norm(delta_twist) < 1e-4 or collide or not within_joint_limit:"
new = "if np.linalg.norm(delta_twist) < 1e-4 or not within_joint_limit:"
source = path.read_text()
if old in source:
    assert source.count(old) == 1
    temporary = path.with_suffix(".robouse-rsi-tmp")
    temporary.write_text(source.replace(old, new))
    temporary.chmod(path.stat().st_mode)
    temporary.replace(path)
    print("Applied documented RoboTwin MPLib adjustment")
elif new in source:
    print("RoboTwin MPLib adjustment already applied")
else:
    raise RuntimeError(f"Unexpected MPLib planner source: {path}")
