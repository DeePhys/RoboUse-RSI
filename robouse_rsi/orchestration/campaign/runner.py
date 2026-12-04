from copy import deepcopy
from dataclasses import asdict
from importlib.metadata import entry_points
from pathlib import Path
from threading import Event

from robouse_rsi.config.orchestration.campaign import validate_campaign
from robouse_rsi.context.knowledge.publication import CampaignKnowledge
from robouse_rsi.orchestration.campaign.contracts import TrialExecutor, TrialResult
from robouse_rsi.orchestration.registry import builtin_workflows
from robouse_rsi.utils.json_io import atomic_json
from robouse_rsi.utils.redaction import redact


class AgentTrial:
    def validate(self, config):
        from robouse_rsi.config.orchestration.agent import validate_config
        from robouse_rsi.orchestration.assembly.agent import validate_workflow_capabilities

        _, bindings = validate_config(config)
        if "result" not in bindings[config.get("environment_role", "environment")].operations:
            raise ValueError("Campaign trials require authoritative benchmark results")
        workflow = builtin_workflows().build(config.get("method"), context_kind="agent")
        validate_workflow_capabilities(config, workflow)

    def run(self, config, directory, *, reset, cancel):
        from robouse_rsi.config.orchestration.agent import validate_config
        from robouse_rsi.runtime.launch.agent import execute_agent
        from robouse_rsi.runtime.services import ServiceRuntime, builtin_registry

        definitions, bindings = validate_config(config)
        with ServiceRuntime(definitions, bindings, builtin_registry()) as services:
            result = execute_agent(config, services, directory, reset=reset, cancel=cancel)
        return {"success": result["benchmark"]["success"], **result}


class ExplorationTrial:
    def validate(self, config):
        from robouse_rsi.config.orchestration.exploration import validate_exploration

        validate_exploration(config)
        builtin_workflows().build(config.get("method"), context_kind="exploration")

    def run(self, config, directory, *, reset, cancel):
        from robouse_rsi.config.orchestration.exploration import validate_exploration
        from robouse_rsi.orchestration.campaign.exploration import ExplorationRunner
        from robouse_rsi.runtime.services import ServiceRuntime, builtin_registry

        config = deepcopy(config)
        if reset:
            config["reset"] = reset
        _, definitions, bindings = validate_exploration(config)
        with ServiceRuntime(definitions, bindings, builtin_registry()) as services:
            return ExplorationRunner(config, services, directory, cancel=cancel).run()


class CampaignRunner:
    """Validate campaign stages, allocate trial directories, and track results and knowledge snapshots."""

    def __init__(
        self,
        config,
        output,
        *,
        executors=None,
        workflow=None,
        cancel=None,
        knowledge_providers=None,
    ):
        self.config = deepcopy(validate_campaign(config))
        self.stages = tuple(self.config["stages"])
        self.output = Path(output).resolve()
        self.cancel = cancel if cancel is not None else Event()
        self.executors = {
            "agent": AgentTrial(),
            "exploration": ExplorationTrial(),
            **(executors or {}),
        }
        self.workflow = workflow or builtin_workflows().build(
            config.get("method"), context_kind="campaign"
        )
        if self.workflow.context_kind != "campaign":
            raise ValueError("Campaign needs a campaign workflow")
        self.knowledge = CampaignKnowledge(
            self.output / "knowledge", config.get("knowledge", {}), providers=knowledge_providers
        )
        self.results = []
        self.publications = []
        self.completed = set()
        self.started = False
        # Validate every stage before making a service connection or modifying output.
        for stage in self.stages:
            if "freeze" not in stage:
                self.executor(stage).validate(self.trial_config(stage, 0))

    def executor(self, stage) -> TrialExecutor:
        try:
            return self.executors[stage["executor"]]
        except KeyError:
            name = stage["executor"]
            matches = list(entry_points(group="robouse_rsi.trial_executors", name=name))
            if len(matches) != 1:
                raise ValueError(f"Unknown or ambiguous campaign executor: {name}") from None
            executor = matches[0].load()()
            if not callable(getattr(executor, "validate", None)) or not callable(
                getattr(executor, "run", None)
            ):
                raise ValueError("Trial executor needs validate and run") from None
            self.executors[name] = executor
            return executor

    def cancelled(self):
        return self.cancel.is_set()

    def directory(self, stage, attempt):
        return self.output / "trials" / f"{stage['name']}-{attempt + 1:03d}"

    def trial_config(self, stage, attempt):
        config = deepcopy(stage["config"])
        if "knowledge" in stage:
            self.knowledge.bind(
                config, stage["executor"], stage["knowledge"], self.directory(stage, attempt)
            )
        return config

    def save(self, status, **extra):
        report = {
            "status": status,
            "trials": [asdict(r) for r in self.results],
            "publications": self.publications,
            **extra,
        }
        report = redact(report)
        atomic_json(self.output / "campaign.json", report)
        return report

    def run(self):
        self.output.mkdir(parents=True, exist_ok=True)
        # Existing runs may contain evidence; never resume by replaying robot actions.
        if any(self.output.iterdir()):
            raise FileExistsError(
                "Campaign output must be empty; automatic execution resume is not supported"
            )
        self.started = True
        atomic_json(self.output / "campaign-config.json", redact(self.config))
        self.save("running")
        try:
            return self.workflow.run(self)
        except BaseException as exc:
            self.save(
                "cancelled" if self.cancelled() or isinstance(exc, KeyboardInterrupt) else "error",
                error_type=type(exc).__name__,
                error=str(exc),
            )
            raise
        finally:
            self.started = False

    def trial(self, stage, attempt):
        if not self.started or self.cancelled():
            raise RuntimeError("Campaign not running")
        if stage not in self.stages or "freeze" in stage:
            raise ValueError("Unknown trial stage")
        if type(attempt) is not int or not 0 <= attempt < stage.get("attempts", 1):
            raise ValueError("Attempt outside stage budget")
        key = (stage["name"], attempt)
        if key in self.completed:
            raise ValueError("Trial already executed")
        self.completed.add(key)
        binding = stage.get("knowledge")
        if binding:
            if binding["access"] == "read":
                self.knowledge.verify(binding["name"])
            elif binding["name"] in self.knowledge.snapshots:
                raise ValueError("Cannot modify frozen knowledge")
        directory = self.directory(stage, attempt)
        config = self.trial_config(stage, attempt)
        self.save(
            "running",
            active={"stage": stage["name"], "attempt": attempt, "directory": str(directory)},
        )
        try:
            try:
                result = self.executor(stage).run(
                    config, directory, reset=stage.get("reset", {}), cancel=self.cancel
                )
            finally:
                if binding and binding["access"] == "read":
                    self.knowledge.verify(binding["name"])
            if not isinstance(result, dict) or type(result.get("success")) is not bool:
                raise TypeError("Trial executor must return authoritative boolean success")
        except BaseException as exc:
            status = (
                "cancelled" if self.cancelled() or isinstance(exc, KeyboardInterrupt) else "error"
            )
            trial = TrialResult(
                stage["name"],
                attempt,
                str(directory),
                None,
                {"error_type": type(exc).__name__, "error": str(exc)},
                status,
            )
            self.record_trial(trial)
            raise
        trial = TrialResult(stage["name"], attempt, str(directory), result["success"], result)
        self.record_trial(trial)
        return trial

    def record_trial(self, trial):
        self.results.append(trial)
        atomic_json(Path(trial.directory) / "trial-result.json", redact(asdict(trial)))
        self.save("running")

    def freeze(self, name):
        if not self.started or self.cancelled():
            raise RuntimeError("Campaign not running")
        if not any(stage.get("freeze") == name for stage in self.stages):
            raise ValueError("Freeze must be declared in campaign")
        result = self.knowledge.freeze(name)
        result["sources"] = [
            trial.directory
            for trial in self.results
            if any(
                stage["name"] == trial.stage
                and stage.get("knowledge") == {"name": name, "access": "write"}
                for stage in self.stages
            )
        ]
        self.publications.append(result)
        self.save("running")
        return result

    def finish(self):
        evaluation_trials = [
            trial
            for trial in self.results
            if any(
                stage["name"] == trial.stage and stage.get("knowledge", {}).get("access") == "read"
                for stage in self.stages
            )
        ]
        scored = [trial for trial in evaluation_trials if trial.success is not None]
        return self.save(
            "cancelled" if self.cancelled() else "completed",
            evaluation={
                "trials": len(evaluation_trials),
                "scored": len(scored),
                "unscored": len(evaluation_trials) - len(scored),
                "successes": sum(trial.success for trial in scored),
                "success_rate": sum(trial.success for trial in scored) / len(scored)
                if scored
                else None,
            },
        )


def run_campaign(config, output, *, dry_run=False):
    runner = CampaignRunner(config, output)
    if dry_run:
        return {
            "execution": "not_started",
            "output": str(runner.output),
            "stages": [
                {"name": s["name"], "freeze": s["freeze"]}
                if "freeze" in s
                else {
                    "name": s["name"],
                    "executor": s["executor"],
                    "attempts": s.get("attempts", 1),
                    "config": runner.trial_config(s, 0),
                }
                for s in runner.stages
            ],
        }
    return runner.run()
