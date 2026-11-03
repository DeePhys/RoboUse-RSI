"""Own services, attempt resets, artifacts and publication for an outer method."""

import json
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from threading import Event
from uuid import uuid4

from openrsi.components.context.evidence import encode_evidence
from openrsi.components.memory.management.corpus import ExperienceCorpus
from openrsi.components.memory.memory_in.distillation import ExperienceDistiller
from openrsi.config.exploration import validate_exploration
from openrsi.core.exploration import AttemptResult
from openrsi.core.types import EpisodeResult
from openrsi.methods.registry import builtin_methods
from openrsi.runtime.agent_run import assemble, save_agent_artifacts
from openrsi.runtime.artifacts import ArtifactStore
from openrsi.runtime.services import ServiceRuntime, builtin_registry
from openrsi.utils.serialization import plain


class ExplorationRunner:
    def __init__(self, config, services, output, *, workflow=None, cancel=None):
        self.run_config, _, _ = validate_exploration(config)
        self.config, self.services, self.output = config, services, Path(output)
        self.workflow = workflow or builtin_methods().build(
            config.get("method"), context_kind="exploration"
        )
        if self.workflow.context_kind != "exploration":
            raise ValueError("ExplorationRunner requires an exploration workflow")
        self.cancel = cancel or Event()
        self.session = uuid4().hex
        self._attempts, self._reflected, self._published = {}, set(), set()
        self.corpus = ExperienceCorpus(self.run_config["experience"]["root"])
        role = config.get("distiller", {}).get("role", self.run_config["agent"]["role"])
        client = services.role(role)
        self.distiller = ExperienceDistiller(
            lambda payload, **options: client.call(payload, operation="generate", **options),
            instructions=config.get("distiller", {}).get("instructions", ""),
        )

    def cancelled(self):
        return self.cancel.is_set()

    def _save(self, path, value):
        Path(path).write_text(json.dumps(plain(value), ensure_ascii=False, indent=2))

    def event(self, kind, **values):
        with (self.output / "events.jsonl").open("a") as stream:
            stream.write(json.dumps(plain({"kind": kind, **values}), ensure_ascii=False) + "\n")

    def run(self):
        self.output.mkdir(parents=True, exist_ok=False)
        self._save(self.output / "config.json", self.config)
        self.corpus.root.mkdir(parents=True, exist_ok=True)
        self._save(self.output / "memory-before.json", self.corpus.snapshot())
        try:
            return self.workflow.run(self)
        except BaseException as exc:
            self.event("error", error_type=type(exc).__name__, error=str(exc))
            raise
        finally:
            self._save(self.output / "memory-after.json", self.corpus.snapshot())

    def attempt(self, index):
        if self.cancelled():
            raise RuntimeError("Exploration cancelled")
        if index != len(self._attempts):
            raise ValueError("Attempts must execute once in order")
        cell = f"{self.config['cell']}_a{index}"
        directory = self.output / cell
        directory.mkdir()
        config = deepcopy(self.run_config)
        config["experience"]["cell"] = cell
        environment, runner = assemble(config, self.services, directory, session=self.session)
        runner.cancel = self.cancel
        environment.reset(**self.config.get("reset", {}))
        trigger = {
            "action_contract": environment.client.call(operation="action_schema"),
            "experience": {
                "root": "memory/",
                "index": "memory/MEMORY.md",
                "inbox": f"memory/_internal/inbox/{cell}/",
                "output": "output/",
                "cell": cell,
                "mode": "explore",
            },
        }
        try:
            result = runner.run(trigger=trigger)
            verdict = environment.client.call(operation="result")
            if not isinstance(verdict, EpisodeResult) or type(verdict.success) is not bool:
                raise TypeError(
                    "Environment must supply EpisodeResult, not a planner success claim"
                )
            self._save(
                directory / "result.json", {"agent": asdict(result), "benchmark": asdict(verdict)}
            )
            # Runtime-owned audit and actual tool sequence, separate from agent-authored files.
            audit = {"cell": cell, "benchmark": asdict(verdict), "agent": asdict(result)}
            self._save(directory / f"{cell}.json", audit)
            with (directory / f"{cell}_recipe.jsonl").open("w") as stream:
                for unit in runner.memory.units():
                    stream.write(
                        json.dumps(ArtifactStore(directory).encode(unit), ensure_ascii=False) + "\n"
                    )
            attempt = AttemptResult(index, cell, str(directory), verdict, result.status)
            self._attempts[index] = (attempt, runner)
            self.event("attempt", result=asdict(attempt))
            return attempt
        except Exception as exc:
            # Preserve the actual environment verdict even if generation failed.
            # Propagate the error: this is not a completed attempt or a publishable success.
            self._save(
                directory / "execution-error.json",
                {
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                    "benchmark": asdict(environment.client.call(operation="result")),
                },
            )
            raise
        finally:
            save_agent_artifacts(runner, directory)

    def _owned(self, attempt):
        if attempt.index not in self._attempts or self._attempts[attempt.index][0] is not attempt:
            raise ValueError("Attempt does not belong to this runtime")
        return self._attempts[attempt.index][1]

    def reflect(self, attempt):
        runner = self._owned(attempt)
        if attempt.index in self._reflected:
            raise ValueError("Attempt already reflected")
        self._reflected.add(attempt.index)
        evidence = {
            "attempt": asdict(attempt),
            "interactions": [asdict(unit) for unit in runner.memory.units()],
            "memory_reads": runner.experience.reads,
        }
        evidence, images = encode_evidence(evidence)
        value = self.distiller.extract(
            evidence,
            images=images,
            cell=attempt.cell,
            directory=str(Path(attempt.directory) / "reflection"),
        )
        for draft in value["drafts"]:
            runner.experience.write(
                f"memory/_internal/inbox/{attempt.cell}/{draft['filename']}", draft["content"]
            )
        self._save(Path(attempt.directory) / "reflection.json", value)
        self.event("reflection", cell=attempt.cell, drafts=len(value["drafts"]))
        return value

    def publish(self, attempt):
        self._owned(attempt)
        if attempt.index in self._published:
            raise ValueError("Attempt already published")
        report = self.corpus.publish(
            attempt.cell, attempt.directory, solved=attempt.verdict.success
        )
        self._published.add(attempt.index)
        self._save(Path(attempt.directory) / "publication.json", report)
        self.event("publication", cell=attempt.cell, report=report)
        return report

    def finish(self, attempts):
        if tuple(a for a, _ in self._attempts.values()) != attempts:
            raise ValueError("Workflow result does not match executed attempts")
        result = {
            "cancelled": self.cancelled(),
            "attempts": [asdict(a) for a in attempts],
            "success": any(a.verdict.success for a in attempts),
        }
        self._save(self.output / "result.json", result)
        return result


def run_exploration(config, output, *, dry_run=False):
    _, definitions, bindings = validate_exploration(config)
    workflow = builtin_methods().build(config.get("method"), context_kind="exploration")
    if dry_run:
        return {
            "execution": "not_started",
            "method": config.get("method", {"name": "exploration"}),
            "services": list(definitions),
            "memory": config["run"]["experience"],
            "reference": config.get("reference"),
        }
    with ServiceRuntime(definitions, bindings, builtin_registry()) as services:
        return ExplorationRunner(config, services, output, workflow=workflow).run()
