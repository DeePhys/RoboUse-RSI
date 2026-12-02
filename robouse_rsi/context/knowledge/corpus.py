# Copyright 2026 The RPent Authors.
# Licensed under the Apache License, Version 2.0.
# Merge semantics adapted from rpent/memory/manager.py at
# RLinf/RPent 0e406bb96d670d0c18a4cea9a6ea047119661d19.
"""Published experience, isolated exploration drafts, and provenance snapshots."""

import fcntl
import hashlib
import json
import shutil
from pathlib import Path

from robouse_rsi.context.protocols.layered_files import (
    LayeredFileProtocol,
    parse_document,
    render_document,
    safe_name,
)


class ExperienceCorpus:
    def __init__(self, root, *, protocol=None):
        self.root = Path(root).resolve()
        self.protocol = protocol or LayeredFileProtocol()

    def path(self, relative):
        relative = Path(relative)
        if relative.is_absolute() or ".." in relative.parts:
            raise PermissionError("Memory paths must be relative to their corpus")
        target = (self.root / relative).resolve()
        if not target.is_relative_to(self.root):
            raise PermissionError("Memory symlink leaves its corpus")
        return target

    def snapshot(self):
        if not self.root.is_dir():
            raise FileNotFoundError(f"Memory corpus does not exist: {self.root}")
        files = {}
        for path in sorted(self.root.rglob("*")):
            relative = path.relative_to(self.root)
            if relative.parts[0] in ("_internal", ".cache"):
                continue
            target = self.path(relative)
            if target.is_file():
                files[relative.as_posix()] = hashlib.sha256(target.read_bytes()).hexdigest()
        digest = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
        return {"sha256": digest, "files": files}

    def verify(self, expected):
        if self.snapshot() != expected:
            raise ValueError("Memory corpus differs from the pinned snapshot")

    def entries(self):
        return tuple(
            self.protocol.decode(
                path.relative_to(self.root).as_posix(),
                self.path(path.relative_to(self.root)).read_text(),
            )
            for directory in self.protocol.directories.values()
            for path in sorted(self.path(directory).glob("*.md"))
        )

    def publish(self, cell, run_dir, *, solved):
        """Called by runtime with an environment verdict, never an agent claim.

        Conflicting prose is archived, while new evidence is credited as in the
        reference algorithm. Invalid drafts remain in the inbox for correction.
        An existing successful recipe is never overwritten.
        """
        safe_name(cell)
        if type(solved) is not bool:
            raise TypeError("Publication requires an explicit boolean verdict")
        inbox = self.path(f"_internal/inbox/{cell}")
        internal = self.path("_internal")
        internal.mkdir(parents=True, exist_ok=True)
        report = {"published": [], "evidence": [], "conflicts": [], "skipped": [], "task": False}
        with (internal / "merge.lock").open("a+") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            for source in sorted(inbox.glob("*.md")):
                try:
                    source = self.path(source.relative_to(self.root))
                    relative, metadata, body = self.protocol.draft(source.name, source.read_text())
                    if cell not in metadata["evidence"]["cells"]:
                        raise ValueError("Draft must cite its producing cell")
                except (ValueError, PermissionError) as exc:
                    report["skipped"].append({"file": source.name, "error": str(exc)})
                    continue
                target = self.path(relative)
                target.parent.mkdir(parents=True, exist_ok=True)
                if not target.exists():
                    target.write_text(render_document(metadata, body))
                    report["published"].append(relative)
                else:
                    try:
                        old, old_body = parse_document(target.read_text())
                        if not old:
                            raise ValueError("Existing plain Markdown has no mergeable evidence")
                    except ValueError:
                        old, old_body = {}, target.read_text()
                    credited = cell in (old.get("evidence", {}).get("cells") or [])
                    if old and not credited:
                        merged = self.protocol.merge_evidence(old, metadata)
                        target.write_text(render_document(merged, old_body))
                        report["evidence"].append(relative)
                    if not credited and body.strip() != old_body.strip():
                        conflict = self.path(f"_internal/conflicts/{target.stem}__from_{cell}.md")
                        conflict.parent.mkdir(parents=True, exist_ok=True)
                        if conflict.exists() and conflict.read_text() != source.read_text():
                            conflict = conflict.with_name(
                                conflict.stem
                                + "-"
                                + hashlib.sha256(source.read_bytes()).hexdigest()[:12]
                                + ".md"
                            )
                        conflict.write_text(source.read_text())
                        report["conflicts"].append(conflict.relative_to(self.root).as_posix())
                archive = self.path(f"_internal/merged/{cell}/{source.name}")
                archive.parent.mkdir(parents=True, exist_ok=True)
                if archive.exists() and archive.read_bytes() != source.read_bytes():
                    archive = archive.with_name(
                        archive.stem
                        + "-"
                        + hashlib.sha256(source.read_bytes()).hexdigest()[:12]
                        + archive.suffix
                    )
                shutil.move(str(source), archive)
            if solved:
                run_dir = Path(run_dir).resolve()
                pair = [run_dir / f"{cell}.json", run_dir / f"{cell}_recipe.jsonl"]
                for source in pair:
                    if source.exists() and not source.resolve().is_relative_to(run_dir):
                        raise PermissionError("Task artifact leaves its run directory")
                targets = [self.path(f"task-specific/{p.name}") for p in pair]
                if all(p.is_file() for p in pair) and not any(p.exists() for p in targets):
                    json.loads(pair[0].read_text())
                    arrays = set()

                    def collect(value):
                        if isinstance(value, dict):
                            if set(value) == {"array_artifact", "shape", "dtype"}:
                                arrays.add(value["array_artifact"])
                            for child in value.values():
                                collect(child)
                        elif isinstance(value, list):
                            for child in value:
                                collect(child)

                    for line in pair[1].read_text().splitlines():
                        if line.strip():
                            collect(json.loads(line))
                    resources = []
                    for relative in sorted(arrays):
                        leaf = Path(relative)
                        source = (run_dir / leaf).resolve()
                        if (
                            leaf.is_absolute()
                            or len(leaf.parts) != 2
                            or leaf.parts[0] != "arrays"
                            or ".." in leaf.parts
                            or not source.is_relative_to(run_dir)
                        ):
                            raise PermissionError("Recipe array leaves its artifact directory")
                        if not source.is_file():
                            raise FileNotFoundError(source)
                        destination = self.path(f"task-specific/{relative}")
                        if destination.exists() and destination.read_bytes() != source.read_bytes():
                            raise ValueError("Conflicting recipe array artifact")
                        resources.append((source, destination))
                    for source, destination in resources:
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        if not destination.exists():
                            shutil.copyfile(source, destination)
                    targets[0].parent.mkdir(parents=True, exist_ok=True)
                    for source, target in zip(pair, targets):
                        shutil.copyfile(source, target)
                    report["task"] = True
                elif any(p.exists() for p in targets) and not all(p.exists() for p in targets):
                    report["skipped"].append(
                        {"error": "Incomplete existing task audit/recipe pair"}
                    )
            self.rebuild_index()
        return report

    def rebuild_index(self):
        lines = ["# Layered memory index", ""]
        count = 0
        for directory in ("global", "task-family"):
            lines.extend([f"## {directory}", ""])
            for path in sorted(self.path(directory).glob("*.md")):
                try:
                    metadata, _ = parse_document(self.path(path.relative_to(self.root)).read_text())
                except ValueError:
                    continue
                if metadata:
                    lines.append(
                        f"- [{metadata.get('title') or path.stem}]({directory}/{path.name}) — {metadata.get('applies_when', '')}"
                    )
                    count += 1
        if count:
            self.path("MEMORY.md").write_text("\n".join(lines) + "\n")


class CorpusAccess:
    """Agent access is limited to published memory, its inbox and its artifacts."""

    def __init__(self, corpus, output, *, mode="evaluate", cell=None):
        if mode not in ("evaluate", "explore"):
            raise ValueError("Unknown memory access mode")
        self.corpus, self.output = corpus, Path(output).resolve()
        self.mode, self.cell = mode, safe_name(cell) if cell is not None else None
        if mode == "explore" and cell is None:
            raise ValueError("Exploration needs a cell identifier")
        if self.output.is_relative_to(corpus.root) or corpus.root.is_relative_to(self.output):
            raise ValueError("Published memory and run output must be separate directories")
        self.reads = []

    def resolve(self, path, *, write=False):
        """Paths use memory/ or output/ prefixes; absolute paths inside those roots work."""
        value = Path(path)
        if value.is_absolute():
            target = value.resolve()
        elif value.parts and value.parts[0] in ("memory", "output"):
            root = self.corpus.root if value.parts[0] == "memory" else self.output
            target = (root / Path(*value.parts[1:])).resolve()
        else:
            raise PermissionError("Use memory/ or output/ paths")
        if target.is_relative_to(self.output):
            return target
        if not target.is_relative_to(self.corpus.root):
            raise PermissionError("Path is outside this run's memory and artifacts")
        relative = target.relative_to(self.corpus.root)
        parts = relative.parts
        if self.mode == "explore" and parts[:3] == ("_internal", "inbox", self.cell):
            return target
        if write:
            raise PermissionError("Published memory is read-only")
        if (
            not parts
            or parts[0] in ("global", "task-family", "task-specific", "results", "flash")
            or (len(parts) == 1 and target.suffix == ".md")
        ):
            return target
        raise PermissionError("Internal experience from other attempts is unavailable")

    def read(self, path, max_chars=40000):
        if type(max_chars) is not int or not 1 <= max_chars <= 1000000:
            raise ValueError("Invalid read size")
        target = self.resolve(path)
        text = target.read_text(encoding="utf-8")
        content = text[:max_chars]
        self.reads.append(
            {
                "path": str(target),
                "sha256": hashlib.sha256(text.encode()).hexdigest(),
                "chars": len(content),
            }
        )
        return {
            "path": str(target),
            "content": content,
            "size": len(text),
            "truncated": len(content) < len(text),
        }

    def write(self, path, content):
        if not isinstance(content, str):
            raise TypeError("Text required")
        target = self.resolve(path, write=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return {"path": str(target), "bytes_written": len(content.encode())}

    def list(self, path="output/"):
        target = self.resolve(path)
        visible = []
        for child in sorted(target.iterdir()):
            try:
                self.resolve(str(child))
                visible.append(child.name)
            except PermissionError:
                pass
        return {"path": str(target), "files": visible}


def import_corpus(source, destination):
    source = ExperienceCorpus(source)
    snapshot = source.snapshot()
    destination = Path(destination).resolve()
    if destination.exists() or destination.is_relative_to(source.root):
        raise ValueError("Import requires a new directory outside the source corpus")
    # Validate input documents before copying; preserve all published bytes.
    source.entries()
    destination.mkdir(parents=True)
    for relative in snapshot["files"]:
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source.path(relative), target)
    ExperienceCorpus(destination).verify(snapshot)
    return snapshot
