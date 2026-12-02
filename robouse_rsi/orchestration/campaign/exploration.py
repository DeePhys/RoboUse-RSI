"""Own services, attempt resets, artifacts and publication for an outer method."""

import json
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from threading import Event
from uuid import uuid4

from robouse_rsi.config.exploration import validate_exploration
from robouse_rsi.context.assembly.evidence import encode_evidence
from robouse_rsi.context.knowledge.corpus import ExperienceCorpus
from robouse_rsi.core.types import EpisodeResult
from robouse_rsi.learning.assembly import build_learner
from robouse_rsi.learning.distillation.validation import validate_drafts
from robouse_rsi.orchestration.assembly.agent import assemble
from robouse_rsi.orchestration.campaign.contracts import AttemptResult
from robouse_rsi.orchestration.registry import builtin_workflows
from robouse_rsi.runtime.artifacts import ArtifactStore
from robouse_rsi.runtime.launch.agent import (
    save_agent_artifacts,
    save_environment_artifacts,
)
from robouse_rsi.runtime.recording import ExperimentRecorder
from robouse_rsi.runtime.services import ServiceRuntime, builtin_registry
from robouse_rsi.utils.serialization import plain


class ExplorationRunner:
    def __init__(self, config, services, output, *, workflow=None, cancel=None):
        self.run_config, _, _ = validate_exploration(config)
        self.config, self.services, self.output = config, services, Path(output)
        self.workflow = workflow or builtin_workflows().build(
            config.get("method"), context_kind="exploration"
        )
        if self.workflow.context_kind != "exploration":
            raise ValueError("ExplorationRunner requires an exploration workflow")
        self.cancel = cancel or Event()
        self.session = uuid4().hex
        self._attempts, self._reflected, self._published = {}, set(), set()
        self.recorder = None
        self.corpus = ExperienceCorpus(self.run_config["experience"]["root"])
        self.distiller = None

    def cancelled(self):
        return self.cancel.is_set()

    def _save(self, path, value):
        Path(path).write_text(json.dumps(plain(value), ensure_ascii=False, indent=2))

    def event(self, kind, **values):
        episode = self.services.recorder
        if episode is not None:
            episode.event("runtime", kind, data=values)

    def run(self):
        self.output.mkdir(parents=True, exist_ok=True)
        mode = self.config.get("recording", self.run_config.get("recording", {})).get(
            "mode", "standard"
        )
        self.recorder = ExperimentRecorder(self.output, self.config, mode=mode)
        self.corpus.root.mkdir(parents=True, exist_ok=True)
        reason = "error"
        try:
            result = self.workflow.run(self)
            reason = "cancelled" if self.cancelled() else "completed"
            return result
        except BaseException as exc:
            reason = "interrupted" if isinstance(exc, KeyboardInterrupt) else "error"
            self.event("execution.failed", error_type=type(exc).__name__)
            raise
        finally:
            self.recorder.finish(reason)
            try:
                self.services.close()
            finally:
                self.recorder.close()

    def attempt(self, index):
        if self.cancelled():
            raise RuntimeError("Exploration cancelled")
        if index != len(self._attempts):
            raise ValueError("Attempts must execute once in order")
        cell = f"{self.config['cell']}_a{index}"
        episode = self.recorder.episode(
            f"episode_{index:03d}", metadata={"attempt_index": index, "cell": cell}
        )
        self.services.recorder = episode
        directory = episode.directory
        products = self.output / "products" / cell
        products.mkdir(parents=True, exist_ok=True)
        config = deepcopy(self.run_config)
        config["experience"]["cell"] = cell
        runner = None
        verdict = None
        reason = "error"
        try:
            environment, runner = assemble(config, self.services, directory, session=self.session)
            runner.cancel = self.cancel
            environment.reset(**self.config.get("reset", {}))
            trigger = {
                "action_contract": environment.action_schema(),
                "experience": {
                    "root": "memory/",
                    "index": "memory/MEMORY.md",
                    "inbox": f"memory/_internal/inbox/{cell}/",
                    "output": "output/",
                    "cell": cell,
                    "mode": "explore",
                },
            }
            result = runner.run(trigger=trigger)
            verdict = environment.result()
            if not isinstance(verdict, EpisodeResult) or type(verdict.success) is not bool:
                raise TypeError(
                    "Environment must supply EpisodeResult, not a planner success claim"
                )
            reason = result.status
            save_environment_artifacts(environment, self.services, config, episode)
            # Runtime-owned audit and actual tool sequence, separate from agent-authored files.
            audit = {"cell": cell, "benchmark": asdict(verdict), "agent": asdict(result)}
            self._save(products / f"{cell}.json", audit)
            with (products / f"{cell}_recipe.jsonl").open("w") as stream:
                for unit in runner.memory.units():
                    stream.write(
                        json.dumps(ArtifactStore(products).encode(unit), ensure_ascii=False) + "\n"
                    )
            attempt = AttemptResult(index, cell, str(directory), verdict, result.status)
            self._attempts[index] = (attempt, runner)
            self.event("attempt", result=asdict(attempt))
            return attempt
        except BaseException as exc:
            reason = "interrupted" if isinstance(exc, KeyboardInterrupt) else "error"
            self.event("attempt.failed", error_type=type(exc).__name__)
            raise
        finally:
            try:
                if runner is not None:
                    save_agent_artifacts(runner, directory)
            finally:
                episode.finish(
                    reason,
                    verdict=verdict,
                    source="benchmark.result" if verdict is not None else None,
                )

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
        if self.distiller is None:
            self.distiller = build_learner(
                self.config.get("distiller", {}),
                self.services,
                default_role=self.run_config["agent"].get("role"),
            )
        value = self.distiller.extract(
            evidence,
            images=images,
            cell=attempt.cell,
            directory=str(self.services.recorder.workspace / "reflection"),
        )
        validate_drafts(value, cell=attempt.cell, protocol=self.corpus.protocol)
        for draft in value["drafts"]:
            runner.experience.write(
                f"memory/_internal/inbox/{attempt.cell}/{draft['filename']}", draft["content"]
            )
        self._save(self.output / "products" / attempt.cell / "reflection.json", value)
        self.event("reflection", cell=attempt.cell, drafts=len(value["drafts"]))
        return value

    def publish(self, attempt):
        self._owned(attempt)
        if attempt.index in self._published:
            raise ValueError("Attempt already published")
        report = self.corpus.publish(
            attempt.cell, self.output / "products" / attempt.cell, solved=attempt.verdict.success
        )
        self._published.add(attempt.index)
        self._save(self.output / "products" / attempt.cell / "publication.json", report)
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
        self.event("exploration.finished", result=result)
        return result


def run_exploration(config, output, *, dry_run=False):
    _, definitions, bindings = validate_exploration(config)
    workflow = builtin_workflows().build(config.get("method"), context_kind="exploration")
    if dry_run:
        return {
            "execution": "not_started",
            "output": str(output),
            "method": config.get("method", {"name": "exploration"}),
            "services": list(definitions),
            "memory": config["run"]["experience"],
            "reference": config.get("reference"),
        }
    with ServiceRuntime(definitions, bindings, builtin_registry()) as services:
        return ExplorationRunner(config, services, output, workflow=workflow).run()
