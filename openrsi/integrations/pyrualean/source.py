"""Select an unmodified PyRUA-Lean checkout, independent of other installed copies."""

import importlib
import subprocess
import sys
from pathlib import Path

COMMIT = "a8ed9fab9084c971d684136faf6d21e1afabd5b0"
URL = "https://github.com/DAGroup-PKU/PyRUA-Lean"
ROBOT = "robodojo_xpl_rgb"


def verify_source(root):
    root = Path(root).resolve()
    if not (root / "src/pyrualean/play.py").is_file():
        raise FileNotFoundError("Run git submodule update --init third_party/PyRUA-Lean")

    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()

    if Path(git("rev-parse", "--show-toplevel")).resolve() != root:
        raise ValueError("PyRUA-Lean source_root must be its own pinned Git checkout")
    if git("rev-parse", "HEAD") != COMMIT or git("status", "--porcelain", "--untracked-files=all"):
        raise ValueError(f"PyRUA-Lean must be clean and pinned to {COMMIT}")
    return {"url": URL, "commit": COMMIT, "source_root": str(root)}


def activate(root):
    source = verify_source(root)
    directory = Path(root).resolve() / "src"
    loaded = sys.modules.get("pyrualean")
    if loaded is not None and Path(loaded.__file__).resolve().parent != directory / "pyrualean":
        raise ValueError("Another PyRUA-Lean package is already imported")
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
    importlib.invalidate_caches()
    return source


def check_dependencies(root):
    source = activate(root)
    for name in (
        "mcp.server.lowlevel",
        "mcp.server.streamable_http_manager",
        "uvicorn",
        "httpx",
        "scipy",
        "PIL",
    ):
        importlib.import_module(name)
    from pyrualean.arms import ArmToolkit
    from pyrualean.hosts.xpolicylab_bridge import Bridge
    from pyrualean.mcp_server import ArmMcpServer
    from pyrualean.play import play_episode
    from pyrualean.robots import get_adapter

    adapter = get_adapter(ROBOT)
    return {
        "source": source,
        "robot": adapter.name,
        "imports": [obj.__name__ for obj in (ArmToolkit, Bridge, ArmMcpServer, play_episode)],
        "sam3_installed": importlib.util.find_spec("sam3") is not None,
        "execution": "imports_only",
        "scored": False,
    }
