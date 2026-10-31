"""Apply the reviewed Sim 6 compatibility patches; fail on conflicting edits."""
from pathlib import Path
import subprocess

root = Path(__file__).resolve().parents[1]
for relative, name in [
    ("third_party/RoboDojo/third_party/IsaacLab", "isaaclab-sim6.patch"),
    ("third_party/RoboDojo", "robodojo-sim6.patch"),
    ("third_party/RoboDojo", "robodojo-openrsi-services.patch"),
    ("third_party/RoboDojo/third_party/IsaacLab", "isaaclab-disable-hang-dialog.patch"),
]:
    command = ["git", "-C", str(root / relative), "apply"]
    patch = str(root / "environment/patches" / name)
    if subprocess.run(command + ["--reverse", "--check", patch], capture_output=True).returncode == 0:
        print(name, "already applied")
        continue
    subprocess.run(command + ["--check", patch], check=True)
    subprocess.run(command + [patch], check=True)
    print(name, "applied")
