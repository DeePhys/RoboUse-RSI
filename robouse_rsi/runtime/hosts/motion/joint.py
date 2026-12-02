# Adapted from RoboProbe (Apache-2.0); see LICENSE.
# RoboUse-RSI changes: canonical recording, shared action codec, actual execution receipts.
"""Motion planning runtime using the same evidence and dataset path as other methods."""

from __future__ import annotations

import os
from dataclasses import asdict
from pathlib import Path

from robouse_rsi.config.motion_planning import validate_rgb_only_depth
from robouse_rsi.core.motion import CapabilityFailure, InfrastructureFailure
from robouse_rsi.core.types import ActionChunk
from robouse_rsi.execution.actions.robodojo import RoboDojoExecution
from robouse_rsi.integrations.benchmarks.robodojo.motion.adapter import _action_spec
from robouse_rsi.integrations.providers.tool_codex import planner_client_from_env
from robouse_rsi.orchestration.workflows.motion_planning import MotionPlanningWorkflow
from robouse_rsi.runtime.recording import ExperimentRecorder
from robouse_rsi.utils.plugins import load_factory


class RecordedToolClient:
    """Record one complete request/response, retaining provider evidence in that call."""

    def __init__(self, client, recorder):
        self.client, self.recorder = client, recorder

    def __getattr__(self, name):
        return getattr(self.client, name)

    def complete(self, messages, tools):
        def invoke():
            from robouse_rsi.core.recording import record_evidence

            response = self.client.complete(messages, tools)
            if response.get("usage"):
                record_evidence("llm", "usage.reported", usage=response["usage"])
            return response

        return self.recorder.call(
            "llm",
            "generate",
            invoke,
            {"messages": messages, "tools": tools},
            role="planner",
            metadata={"model": getattr(self.client, "model", None)},
        )


class MotionPlanningContext:
    def __init__(self, environment, policy, recorder, *, stop_hold=False):
        self.policy, self.recorder = policy, recorder
        self.execution = RoboDojoExecution(environment)
        self.stop_hold = stop_hold
        self.reason = "benchmark_terminal"
        self.decisions = 0

    def done(self):
        return self.execution.done()

    def finish(self):
        return asdict(self.execution.finish_policy())

    def observe(self):
        return self.recorder.call(
            "benchmark",
            "observe",
            lambda: self.execution.motion_observation(self.decisions),
            role="environment",
        )

    def decide(self, observation):
        plan = self.policy.act(observation)
        self.decisions += 1
        self.recorder.event(
            "runtime",
            "motion.planned",
            data={
                "step": observation.step,
                "waypoints": len(plan.actions),
                "details": plan.meta,
            },
        )
        return plan

    def execute(self, plan):
        stop = next(
            (action.metadata for action in plan.actions if action.metadata.get("request_stop")),
            None,
        )
        # A finish decision is not a physical action. Only an explicitly selected
        # reference protocol executes the upstream final hold step.
        actions = tuple(plan.actions) if not stop or self.stop_hold else ()
        if actions:
            chunk = ActionChunk(actions, source="motion_planning")
            receipt = self.recorder.call(
                "benchmark",
                "execute_motion",
                lambda: self.execution.execute(chunk),
                {"actions": actions},
                role="executor",
            )
            self.policy.confirm_executed(receipt.executed)
            if receipt.executed == 0 and not self.done():
                raise InfrastructureFailure(
                    "Native controller accepted no action; execution stopped"
                )
        else:
            self.policy.confirm_executed(0)
        if stop:
            self.reason = (
                "call_budget_exhausted"
                if "budget exhausted" in str(stop.get("stop_detail", "")).lower()
                else str(stop["stop_reason"])
            )
            self.recorder.event("runtime", "motion.stopped", data=dict(stop))
            return False
        return True


def eval_one_episode(
    TASK_ENV, model_client, *, policy_factory=None, directory=None, options=None, workflow=None
):
    del model_client
    if workflow is None:
        workflow = MotionPlanningWorkflow()
    if workflow.context_kind != "motion_planning":
        raise ValueError("Expected a motion_planning workflow")
    settings = dict(os.environ if options is None else options)
    validate_rgb_only_depth(settings)
    output = (
        directory
        or settings.get("ROBOUSE_RSI_MOTION_OUTPUT")
        or getattr(TASK_ENV, "_robouse_rsi_motion_directory", None)
    )
    identity = getattr(
        TASK_ENV,
        "_robouse_rsi_experiment",
        {
            "benchmark": "robodojo",
            "task": getattr(TASK_ENV, "task_name", "unknown"),
            "method": "motion-eef" if policy_factory else "motion-joint",
        },
    )
    if output is None:
        from robouse_rsi.config.experiment import experiment_identity
        from robouse_rsi.runtime.launch.run_paths import run_directory

        output = run_directory(
            experiment_identity({"experiment": identity}),
            Path(settings.get("ROBOUSE_RSI_RESULTS_ROOT", "runs")),
        )
    experiment = ExperimentRecorder(
        output,
        {
            "experiment": identity,
            "recording": {"dataset_root": settings.get("ROBOUSE_RSI_DATASET_ROOT")},
        },
    )
    recorder = experiment.episode()
    context = None
    reason = "infrastructure_error"
    verdict = None
    try:
        action_spec = _action_spec(TASK_ENV)
        settings.setdefault("L3_INSPECT_CODEX_DIR", str(recorder.workspace / "planner"))
        client = RecordedToolClient(planner_client_from_env(settings), recorder)
        policy = (
            load_factory(
                settings.get(
                    "ROBOUSE_RSI_MOTION_POLICY_FACTORY",
                    "robouse_rsi.methods.robo_probe.policy.joint:JointAgentPolicy",
                )
            )(action_spec=action_spec, env=settings, client=client)
            if policy_factory is None
            else policy_factory(
                action_spec=action_spec, env=settings, task_env=TASK_ENV, client=client
            )
        )
        context = MotionPlanningContext(
            TASK_ENV,
            policy,
            recorder,
            stop_hold=settings.get("ROBOUSE_RSI_MOTION_STOP_HOLD", "0") == "1",
        )
        if hasattr(policy, "audit_config"):
            recorder.event("runtime", "motion.configured", data=policy.audit_config())
        with recorder.scope():
            workflow.run(context)
        reason = context.reason
        verdict = context.finish()
    except CapabilityFailure as error:
        reason = "policy_error"
        recorder.event("runtime", "motion.failed", data={"error": str(error), "kind": "capability"})
        if context is not None:
            verdict = context.finish()
    except BaseException as error:
        reason = "interrupted" if isinstance(error, KeyboardInterrupt) else "infrastructure_error"
        # The host checks this marker after the native evaluator; an SDK outage
        # must not be silently reported as a scored task failure.
        TASK_ENV._robouse_rsi_motion_error = error
        raise
    finally:
        if context is not None:
            recorder.event(
                "runtime",
                "motion.summary",
                data={
                    "llm_calls": context.policy.calls,
                    "decisions": context.decisions,
                },
            )
        recorder.finish(reason, verdict=verdict, source="benchmark.result" if verdict else None)
        experiment.finish(reason)
        experiment.close()
    return {"termination": reason, "result": verdict}


def eval_one_episode_batch(TASK_ENV, model_client):
    if int(getattr(TASK_ENV, "num_envs", 1)) != 1:
        raise InfrastructureFailure("Motion planning requires one conversation per environment")
    return eval_one_episode(TASK_ENV, model_client)
