"""Bind and freeze existing knowledge formats without selecting a method."""

import json
import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Protocol

from robouse_rsi.context.knowledge.corpus import ExperienceCorpus
from robouse_rsi.context.knowledge.workspace import WorkspaceKnowledge


class KnowledgeProvider(Protocol):
    def bind(
        self, config: dict, executor: str, access: str, trial: Path, snapshot: Mapping | None
    ) -> None: ...
    def freeze(self) -> Mapping[str, Any]: ...
    def verify(self, snapshot: Mapping[str, Any]) -> None: ...


class SkillsLessonsProvider:
    def __init__(self, root):
        self.root = Path(root)

    def bind(self, config, executor, access, trial, snapshot=None):
        root = self.root
        base = config["run"] if executor == "exploration" else config
        if "code_session" not in base:
            raise ValueError("Skills/Lessons requires a code_session trial")
        base["code_session"].update(
            phase="playground" if access == "write" else "test",
            knowledge_root=str(root / "working" if access == "write" else trial / "test-knowledge"),
            frozen_root=str(root / "frozen"),
        )
        policy = base["agent"]["policy"]
        allowed = policy.get("allowed_tools")
        if allowed is not None:
            policy["allowed_tools"] = [
                t
                for t in allowed
                if t != "knowledge.freeze" and (access == "write" or t != "knowledge.write")
            ]
        base["code_session"]["publication"] = "external"

    def freeze(self):
        root = self.root
        knowledge = WorkspaceKnowledge(
            root / "working", access="write", frozen_root=root / "frozen"
        )
        if not knowledge.files():
            raise ValueError("No Skills/Lessons were produced; cannot claim knowledge transfer")
        snapshot = knowledge.freeze()
        return snapshot

    def verify(self, expected):
        root = self.root
        bundle = json.loads((root / "frozen" / "knowledge.json").read_text())
        files = WorkspaceKnowledge(
            root / "check", access="read", frozen_root=root / "frozen"
        ).files()
        if bundle["sha256"] != expected["sha256"] or sorted(files) != expected["files"]:
            raise ValueError("Frozen knowledge changed during evaluation")


class ExperienceProvider:
    def __init__(self, root):
        self.root = Path(root)

    def bind(self, config, executor, access, trial, snapshot=None):
        root = self.root
        base = config["run"] if executor == "exploration" else config
        settings = base.setdefault("experience", {})
        settings.pop("snapshot", None)
        settings.update(
            root=str(root / ("working" if access == "write" else "frozen")),
            mode="explore" if access == "write" else "evaluate",
        )
        if access == "write":
            settings["cell"] = trial.name.replace("-", "_")
            if executor == "exploration":
                config["cell"] = settings["cell"]
        elif executor == "exploration":
            raise ValueError("Exploration cannot consume a read-only snapshot")
        elif snapshot is not None:
            settings["snapshot"] = snapshot

    def freeze(self):
        root = self.root
        corpus = ExperienceCorpus(root / "working")
        snapshot = corpus.snapshot()
        if not any(name != "MEMORY.md" for name in snapshot["files"]):
            raise ValueError("No experience was published")
        destination = root / "frozen"
        destination.mkdir(parents=True, exist_ok=False)
        for relative in snapshot["files"]:
            source = corpus.path(relative)
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        ExperienceCorpus(destination).verify(snapshot)
        return snapshot

    def verify(self, expected):
        root = self.root
        ExperienceCorpus(root / "frozen").verify(expected)


KNOWLEDGE_PROVIDERS = {
    "skills_lessons": SkillsLessonsProvider,
    "experience_corpus": ExperienceProvider,
}
