"""Adapt immutable shell task imports without editing their verified source.

The pinned pack predates subsystem paths. A private execution copy keeps its
relative-file imports working; only known import statements are translated.
No legacy packages are installed in sys.modules and custom source is unchanged.
"""

import ast
import shutil
import tempfile
from pathlib import Path

PACK_MOTION = "components.actions.shell_motion"
CURRENT_MOTION = "robouse_rsi.robotics.motion.shell_motion"


def rewrite_imports(source):
    tree = ast.parse(source)
    lines = source.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    edits = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom) or not node.module:
            continue
        package, _, module_path = node.module.partition(".")
        if (
            node.level
            or not package
            or (module_path != PACK_MOTION and not module_path.startswith(PACK_MOTION + "."))
        ):
            continue
        module = CURRENT_MOTION + module_path[len(PACK_MOTION) :]
        names = ", ".join(a.name + (" as " + a.asname if a.asname else "") for a in node.names)
        start = offsets[node.lineno - 1] + node.col_offset
        end = offsets[node.end_lineno - 1] + node.end_col_offset
        edits.append((start, end, f"from {module} import {names}"))
    for start, end, value in sorted(edits, reverse=True):
        source = source[:start] + value + source[end:]
    return source


class TaskPackImports:
    """Own the lifetime of a private adapted copy of an already verified pack."""

    def __init__(self, source):
        source = Path(source)
        self._temporary = tempfile.TemporaryDirectory(prefix="robouse-rsi-shell-imports-")
        self.root = Path(self._temporary.name) / "pack"
        self.changed = []
        try:
            shutil.copytree(source, self.root, ignore=shutil.ignore_patterns("__pycache__"))
            for path in self.root.rglob("*.py"):
                original = path.read_text()
                adapted = rewrite_imports(original)
                if adapted != original:
                    path.write_text(adapted)
                    self.changed.append(path.relative_to(self.root).as_posix())
        except BaseException:
            self.close()
            raise

    def provenance(self):
        return {
            "name": "shell-subsystem-imports-v1",
            "from": PACK_MOTION,
            "to": CURRENT_MOTION,
            "files": sorted(self.changed),
            "source_modified": False,
        }

    def close(self):
        self._temporary.cleanup()
