# Adapted from RoboProbe (Apache-2.0); see licenses/RoboProbe-Apache-2.0.txt.
# OpenRSI changes: canonical recording, shared action codec, actual execution receipts.
"""Motion planning runtime using the same evidence and dataset path as other methods."""

from __future__ import annotations

import os
from dataclasses import asdict
from pathlib import Path

from openrsi.config.motion_planning import validate_rgb_only_depth
from openrsi.core.motion import CapabilityFailure, InfrastructureFailure
from openrsi.core.types import ActionChunk
from openrsi.integrations.benchmarks.codecs.robodojo import RoboDojoCodec
from openrsi.integrations.benchmarks.motion.adapter import _action_spec, _observation
from openrsi.integrations.providers.tool_codex import planner_client_from_env
from openrsi.orchestration.workflows.motion_planning import MotionPlanningWorkflow
from openrsi.runtime.recording import ExperimentRecorder
from openrsi.utils.plugins import load_factory


class RecordedToolClient:
    """Record one complete request/response, retaining provider evidence in that call."""

    def __init__(self, client, recorder):
        self.client, self.recorder = client, recorder

    def __getattr__(self, name):
        return getattr(self.client, name)

    def complete(self, messages, tools):
        def invoke():
            from openrsi.core.recording import record_evidence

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
        self.environment, self.policy, self.recorder = environment, policy, recorder
        self.codec = RoboDojoCodec()
        self.stop_hold = stop_hold
        self.reason = "benchmark_terminal"
        self.decisions = 0

    def done(self):
        return self.codec.episode_done(self.environment)

    def finish(self):
        if not self.done():
            # Native success starts True to mark an active episode. A policy
            # stop must request the final reward check before run_eval scores it.
            self.environment.success[0] = False
            self.done()
        return asdict(self.codec.result(self.environment))

    def observe(self):
        return self.recorder.call(
            "benchmark",
            "observe",
            lambda: _observation(self.environment, self.decisions),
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
                lambda: self.codec.execute(self.environment, chunk),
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


def eval_one_episode(TASK_ENV, model_client, *, policy_factory=None, directory=None, options=None):
    del model_client
    settings = dict(os.environ if options is None else options)
    validate_rgb_only_depth(settings)
    output = (
        directory
        or settings.get("OPENRSI_MOTION_OUTPUT")
        or getattr(TASK_ENV, "_openrsi_motion_directory", None)
    )
    identity = getattr(
        TASK_ENV,
        "_openrsi_experiment",
        {
            "benchmark": "robodojo",
            "task": getattr(TASK_ENV, "task_name", "unknown"),
            "method": "motion-eef" if policy_factory else "motion-joint",
        },
    )
    if output is None:
        from openrsi.config.experiment import experiment_identity
        from openrsi.runtime.run_paths import run_directory

        output = run_directory(
            experiment_identity({"experiment": identity}),
            Path(settings.get("OPENRSI_RESULTS_ROOT", "runs")),
        )
    experiment = ExperimentRecorder(
        output,
        {
            "experiment": identity,
            "recording": {"dataset_root": settings.get("OPENRSI_DATASET_ROOT")},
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
                    "OPENRSI_MOTION_POLICY_FACTORY",
                    "openrsi.methods.robo_probe.policy.joint:JointAgentPolicy",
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
            stop_hold=settings.get("OPENRSI_MOTION_STOP_HOLD", "0") == "1",
        )
        if hasattr(policy, "audit_config"):
            recorder.event("runtime", "motion.configured", data=policy.audit_config())
        with recorder.scope():
            MotionPlanningWorkflow().run(context)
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
        TASK_ENV._openrsi_motion_error = error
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
