"""Independently authored Skills/Lessons snapshot, following workspace-session-v1.

No EmbodiedEvo source or learned knowledge is copied (upstream license pending).
"""

import hashlib
import json
from pathlib import Path
from time import time_ns

from robouse_rsi.utils.io.json import atomic_json


class WorkspaceKnowledge:
    def __init__(self, root, *, access, frozen_root):
        if access not in ("write", "read"):
            raise ValueError("access must be write or read")
        self.access = access
        self.root, self.frozen_root = Path(root), Path(frozen_root)
        if self.root.resolve().is_relative_to(
            self.frozen_root.resolve()
        ) or self.frozen_root.resolve().is_relative_to(self.root.resolve()):
            raise ValueError("Working and frozen knowledge must be separate")
        self.frozen = None
        if access == "read":
            bundle = json.loads((self.frozen_root / "knowledge.json").read_text())
            if bundle.get("protocol") != "workspace-session-v1" or not isinstance(
                bundle.get("files"), dict
            ):
                raise ValueError("Invalid frozen knowledge protocol")
            files = bundle["files"]
            if bundle["sha256"] != self.digest(files):
                raise ValueError("Frozen knowledge hash mismatch")
            for name, value in files.items():
                self.validate_name(name)
                if not isinstance(value, str):
                    raise ValueError("Knowledge must be text")
            self.frozen = dict(files)

    @staticmethod
    def validate_name(name):
        if not isinstance(name, str) or not name or "\x00" in name:
            raise ValueError("Knowledge name must be a relative text path")
        p = Path(name)
        if (
            p.is_absolute()
            or ".." in p.parts
            or not p.parts
            or p.parts[0] not in ("skills", "lessons")
        ):
            raise ValueError("Only relative skills/ and lessons/ files are transferable")
        if len(p.parts) < 2:
            raise ValueError("Knowledge path requires a filename")

    @staticmethod
    def digest(files):
        return hashlib.sha256(
            json.dumps(files, sort_keys=True, ensure_ascii=True).encode()
        ).hexdigest()

    def files(self):
        if self.frozen is not None:
            return dict(self.frozen)
        result = {}
        for folder in ("skills", "lessons"):
            base = self.root / folder
            if base.is_symlink():
                raise ValueError("Knowledge symlinks are forbidden")
            if base.exists():
                for path in sorted(base.rglob("*")):
                    if path.is_symlink():
                        raise ValueError("Knowledge symlinks are forbidden")
                    if path.is_file():
                        result[path.relative_to(self.root).as_posix()] = path.read_text()
        return result

    def write(self, name, content):
        if self.access != "write":
            raise PermissionError("Knowledge is read-only")
        self.validate_name(name)
        if not isinstance(content, str):
            raise ValueError("Knowledge must be text")
        target = self.root / name
        if any(p.is_symlink() for p in (target, *target.parents) if p != self.root.parent):
            raise ValueError("Knowledge symlinks are forbidden")
        if not target.resolve().is_relative_to(self.root.resolve()):
            raise ValueError("Knowledge path escapes root")
        target.parent.mkdir(parents=True, exist_ok=True)
        previous = target.read_text(encoding="utf-8") if target.exists() else None
        revision = {
            "path": name,
            "previous": previous,
            "content": content,
            "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
        }
        versions = self.root / ".versions"
        if versions.is_symlink():
            raise ValueError("Knowledge symlinks are forbidden")
        versions.mkdir(parents=True, exist_ok=True)
        version = str(time_ns()) + ".json"
        atomic_json(versions / version, revision)
        temporary = target.with_name(target.name + "." + version + ".tmp")
        temporary.write_text(content, encoding="utf-8")
        temporary.replace(target)
        return {"version": version, "sha256": revision["sha256"]}

    def freeze(self):
        if self.access != "write":
            raise PermissionError("Read-only knowledge cannot be published")
        files = self.files()
        bundle = {"files": files, "sha256": self.digest(files), "protocol": "workspace-session-v1"}
        self.frozen_root.mkdir(parents=True, exist_ok=False)
        (self.frozen_root / "knowledge.json").write_text(json.dumps(bundle, indent=2))
        return {"sha256": bundle["sha256"], "files": sorted(files)}
