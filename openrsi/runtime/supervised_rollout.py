"""Policy-led window supervision with one bounded background screen.

Simulation and repairs stay on the owning thread. Reviewers only receive copied
snapshots; the expert always reviews fresh evidence after a confirmed screen.
"""

from __future__ import annotations

import json
import time
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path
from threading import get_ident

from openrsi.components.agent import StructuredAgent
from openrsi.components.context.window_review import review_payload
from openrsi.components.intervention.pipeline import InterventionPipeline, InterventionRequest
from openrsi.components.intervention.window_review import PlanReviewStrategy
from openrsi.components.memory.episode import InteractionMemory
from openrsi.components.memory.memory_out.reviews import review_history
from openrsi.components.tools import ModelAPI
from openrsi.config.context import ReviewHistory, ReviewPresentation
from openrsi.config.documents import load_mapping
from openrsi.core.types import Action, ActionChunk, ExecutionReceipt, Interaction, MonitorResult
from openrsi.methods.policies import ConsecutiveRisk
from openrsi.methods.registry import builtin_methods
from openrsi.methods.workflows.window_supervision import WindowSupervisionWorkflow
from openrsi.runtime.policy_failure import policy_call
from openrsi.runtime.services import RoleBinding, ServiceRuntime, ServiceSpec, builtin_registry
from openrsi.runtime.services.objects import ObjectAdapter
from openrsi.utils.serialization import plain


def save_observation(observation, root):
    from PIL import Image, ImageDraw

    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    # One labeled image per timestamp. Both wrist views remain available.
    canvas = Image.new("RGB", (1440, 392), "white")
    draw = ImageDraw.Draw(canvas)
    for i, (name, frame) in enumerate(observation.images.items()):
        image = Image.fromarray(frame).convert("RGB")
        image.thumbnail((480, 360))
        canvas.paste(image, (i * 480, 32))
        draw.text((i * 480 + 8, 8), f"step {observation.step}: {name}", fill="black")
    image_path = root / f"step-{observation.step:06d}.jpg"
    canvas.save(image_path, quality=92)
    metadata = {
        "step": observation.step,
        "instruction": observation.instruction,
        "robot_state": plain(observation.robot_state),
        "image": str(image_path),
    }
    (root / f"step-{observation.step:06d}.json").write_text(json.dumps(metadata, indent=2))
    return replace(observation, images={"montage": str(image_path)}), metadata


class WindowSupervisor:
    def __init__(
        self,
        *,
        environment,
        policy,
        bridge,
        screen,
        judge,
        repair_api,
        directory,
        window_chunks=1,
        confirm_windows=2,
        risk_threshold=7,
        max_interventions=2,
        bounded=True,
        workflow=None,
        history_config=None,
        examples=None,
    ):
        for name, value, minimum in (
            ("window_chunks", window_chunks, 1),
            ("max_interventions", max_interventions, 0),
        ):
            if type(value) is not int or value < minimum:
                raise ValueError(f"{name} must be an integer >= {minimum}")
        ConsecutiveRisk(risk_threshold, confirm_windows)
        if type(bounded) is not bool:
            raise ValueError("bounded must be a boolean")
        if history_config is not None and not isinstance(history_config, ReviewHistory):
            raise ValueError("history_config must be ReviewHistory")
        self.workflow = workflow if workflow is not None else WindowSupervisionWorkflow()
        if self.workflow.context_kind != "window_supervision":
            raise ValueError("WindowSupervisor requires a window_supervision workflow")
        self._pending = None
        self._workers = None
        self._owner = get_ident()
        self._running = False
        self.env, self.policy, self.bridge = environment, policy, bridge
        self.screen, self.judge = StructuredAgent(screen), StructuredAgent(judge)
        self.repair_api = repair_api
        self.root = Path(directory)
        self.root.mkdir(parents=True, exist_ok=True)
        self.presentation = ReviewPresentation(
            executor_description="a frozen robot policy in simulation; it owns ordinary task actions",
            return_target="frozen policy",
        )
        self.window_chunks = window_chunks
        self.confirm_windows, self.risk_threshold = confirm_windows, risk_threshold
        self.max_interventions, self.bounded = max_interventions, bounded
        self.memory = InteractionMemory()
        self.history_config = history_config if history_config is not None else ReviewHistory()
        self.examples = examples
        self.windows = self.interventions = self.calls = 0
        self.verification_due = False
        self.reason = "benchmark_terminal"

    def event(self, kind, **values):
        value = {"time": time.time(), "event": kind, **plain(values)}
        with (self.root / "events.jsonl").open("a") as stream:
            stream.write(json.dumps(value) + "\n")
        print("[supervision] " + json.dumps(value), flush=True)

    def observe(self):
        return save_observation(self.bridge.observe(), self.root / "observations")

    def history_view(self):
        # Context comes from canonical memory units, not rereading artifact files.
        return review_history(self.memory.records(), **asdict(self.history_config))[0]

    def _check_active(self):
        if not self._running or get_ident() != self._owner:
            raise RuntimeError("Supervision execution requires its active owning thread")

    def window(self):
        self._check_active()
        if self._pending is not None and self.windows > self._pending[1]["metadata"]["window"]:
            raise RuntimeError("Await the pending screen before another look-ahead window")
        before, before_meta = self.observe()
        actions = []
        for _ in range(self.window_chunks):
            if self.env.is_episode_end():
                break
            policy_call(self.env, self.policy, "update_obs", obs=self.env.get_obs())
            chunk = policy_call(self.env, self.policy, "get_action")
            if len(chunk) == 0:
                raise ValueError("Empty policy chunk")
            for action in chunk:
                if self.env.is_episode_end():
                    break
                self.env.take_action(action)
                actions.append(Action("robot", "native_policy", plain(action)))
        after, after_meta = self.observe()
        if not actions:
            raise RuntimeError("No progress in a policy window")
        self.memory.append(
            Interaction(
                before,
                ActionChunk(tuple(actions), source="policy"),
                ExecutionReceipt(len(actions), len(actions), "completed", final_step=after.step),
                after,
                provenance="policy",
            )
        )
        self.windows += 1
        metadata = {"window": self.windows, "before": before_meta, "after": after_meta}
        self.event(
            "policy_window",
            window=self.windows,
            start=before.step,
            end=after.step,
            actions=len(actions),
        )
        return {"metadata": metadata, "images": [before.images["montage"], after.images["montage"]]}

    def review(self, role, snapshot, *, trigger=None, verification=False):
        self.calls += 1
        telemetry, past_reviews = review_history(
            self.memory.records(), **asdict(self.history_config)
        )
        payload = review_payload(
            snapshot,
            telemetry,
            role=role,
            trigger=trigger,
            verification=verification,
            risk_threshold=self.risk_threshold,
            presentation=self.presentation,
            past_reviews=past_reviews if role == "judge" else (),
            examples=self.examples if role == "judge" else None,
        )
        # Background worker never touches the simulator or mutable memory.
        client = self.screen if role == "screen" else self.judge
        options = {"directory": str(self.root / f"{self.calls:03d}-{role}"), "timeout": 360}
        return client, payload, options

    def ended(self):
        return self.env.is_episode_end()

    def start_screen(self, snapshot, *, asynchronous):
        self._check_active()
        if self._pending is not None:
            raise RuntimeError("Only one screen may be in flight")
        if self._workers is None:
            raise RuntimeError("Screens require an active supervision run")
        client, payload, options = self.review("screen", snapshot)
        if asynchronous:
            future = self._workers.submit(lambda: client.decide(payload, **options).result)
        else:
            future = Future()
            future.set_result(client.decide(payload, **options).result)
        self._pending = (future, snapshot)
        return self._pending

    def await_screen(self, ticket):
        self._check_active()
        if ticket is not self._pending or ticket is None:
            raise ValueError("Screen ticket is not pending")
        future, snapshot = ticket
        self._pending = None
        return future.result(), snapshot

    def record_screen(self, verdict, snapshot):
        self.event("screen", screened_window=snapshot["metadata"]["window"], **verdict)

    def expert(self, *, trigger=None, verification=False):
        self._check_active()
        obs, meta = self.observe()
        executed = [i for i in self.memory.records() if i.provenance != "judge"]
        previous = executed[-1].observation if executed else obs
        snapshot = {"metadata": meta, "images": [previous.images["montage"], obs.images["montage"]]}
        client, payload, options = self.review(
            "judge", snapshot, trigger=trigger, verification=verification
        )
        result = client.decide(payload, **options).result
        # A judgment is a zero-action annotation in the same canonical memory.
        # Only public snapshot evidence is retained; prompts are not nested.
        review_observation = replace(
            obs, images={f"review_{i}": image for i, image in enumerate(snapshot["images"])}
        )
        self.memory.append(Interaction(
            review_observation,
            ActionChunk((), source="judge"),
            ExecutionReceipt(0, 0, "observed", final_step=obs.step),
            review_observation,
            monitor_events=(MonitorResult(
                source="judge", reason=result["reason"],
                evidence={"snapshot": snapshot["metadata"], "decision": result},
            ),),
            provenance="judge",
        ))
        pipeline = InterventionPipeline(
            (PlanReviewStrategy(lambda request: result, verification=verification),)
        )
        decision = pipeline.handle(
            InterventionRequest(
                MonitorResult(
                    reason=(trigger or {}).get("reason", "review"), recommended_action="recover"
                ),
                obs,
                None,
            )
        )
        self.event("verification" if verification else "judgment", step=obs.step, **result)
        if decision.terminate:
            self.reason = "expert_stop"
            self.bridge.stop()
            return True
        if decision.action is None or self.env.is_episode_end():
            return False
        if self.interventions >= self.max_interventions:
            self.event("repair_budget_exhausted", step=obs.step)
            return False
        self.bridge.begin_repair()
        feedback = self.repair_api.execute_plan(decision.action.actions[0].parameters["plan"])
        after, _ = self.observe()
        steps = after.step - obs.step
        # A repair decision and its feedback are a normal memory interaction.
        self.memory.append(
            Interaction(
                obs,
                ActionChunk(
                    (Action("robot", "repair_plan", {"plan": result["plan"]}),),
                    source="repair",
                    execution_note=json.dumps(feedback),
                ),
                ExecutionReceipt(
                    steps,
                    steps,
                    "completed" if feedback["ok"] else "interrupted",
                    final_step=after.step,
                ),
                after,
                provenance="repair",
                intervention_events=(decision.event,),
            )
        )
        self.interventions += 1
        self.event("repair", step=after.step, feedback=feedback)
        policy_call(self.env, self.policy, "reset")  # discard all pre-repair queued predictions
        self.verification_due = True
        return True

    def run(self):
        if get_ident() != self._owner or self._running:
            raise RuntimeError("WindowSupervisor requires its idle owning thread")
        self._running = True
        try:
            policy_call(self.env, self.policy, "reset")
            with ThreadPoolExecutor(max_workers=1, thread_name_prefix="screen") as workers:
                self._workers = workers
                self.workflow.run(self)
                if self._pending is not None:
                    raise RuntimeError("Workflow returned with an unresolved screen")
        except BaseException as exc:
            self.reason = "infrastructure_error"
            self.event("error", type=type(exc).__name__, reason=str(exc))
            self.env._policy_failure = {
                "method": "supervision",
                "exception_type": type(exc).__name__,
                "classification": "supervision_service_failure",
                "official_score": None,
            }
            raise
        finally:
            self._running = False
            self._workers = self._pending = None
            report = {
                "termination": self.reason,
                "windows": self.windows,
                "interventions": self.interventions,
                "review_calls": self.calls,
                "memory_units": len(self.memory.units()),
                "supervision": {
                    "risk_threshold": self.risk_threshold,
                    "confirm_windows": self.confirm_windows,
                    "window_chunks": self.window_chunks,
                    "bounded": self.bounded,
                    "max_interventions": self.max_interventions,
                    "history": asdict(self.history_config),
                    "screening": getattr(self.workflow, "screening", None),
                    "judge_without_screen": getattr(self.workflow, "judge_without_screen", None),
                    "examples": (self.examples or {}).get("examples", []),
                },
                **self.bridge.result(),
            }
            (self.root / "result.json").write_text(json.dumps(report, indent=2))
            (self.root / "memory.json").write_text(
                json.dumps(plain([asdict(x) for x in self.memory.units()]), indent=2)
            )
        return report


def run_episode(
    env, client, bridge, *, directory, model="gpt-6-astra", window_chunks=1,
    reviewer_config=None, task=None
):
    # Reviewer runtime is separate from main-thread environment transport: a
    # blocking network request must not acquire the simulator's service lock.
    method_spec = None
    supervision = {}
    if reviewer_config is None:
        services = {"vlm": ServiceSpec("codex_structured", {"model": model})}
        bindings = {
            "screen": RoleBinding("vlm", ("generate",), {"effort": "medium"}),
            "judge": RoleBinding("vlm", ("generate",), {"effort": "xhigh"}),
        }
    else:
        from openrsi.config.services import parse_services

        config = load_mapping(reviewer_config)
        services, bindings = parse_services(config["services"], config["bindings"])
        method_spec = config.get("method")
        supervision = config.get("supervision", {})
    workflow = builtin_methods().build(method_spec, context_kind="window_supervision")
    required_roles = {"judge"} | ({"screen"} if getattr(workflow, "screening", True) else set())
    if not required_roles <= bindings.keys():
        raise ValueError(f"Reviewer bindings require {sorted(required_roles)}")
    if not isinstance(supervision, dict) or set(supervision) - {
        "history", "bounded", "confirm_windows", "risk_threshold", "max_interventions",
        "one_shot", "fewshot_bank", "window_chunks",
    }:
        raise ValueError("Unknown native supervision settings")
    history_settings = supervision.get("history", {})
    if not isinstance(history_settings, dict) or set(history_settings) - {
        "telemetry_chunks", "keep_recent_turns",
    }:
        raise ValueError("history requires telemetry_chunks and/or keep_recent_turns")
    history_config = ReviewHistory(**history_settings)
    one_shot = supervision.get("one_shot", False)
    if type(one_shot) is not bool or type(supervision.get("bounded", True)) is not bool:
        raise ValueError("one_shot and bounded must be booleans")
    examples = None
    if one_shot:
        from openrsi.components.context.examples import examples_payload
        from openrsi.components.memory.supervision_examples import load_supervision_examples

        if not task or not supervision.get("fewshot_bank"):
            raise ValueError("one_shot requires task and fewshot_bank")
        bank = Path(supervision["fewshot_bank"]).expanduser()
        if not bank.is_absolute():
            bank = Path(reviewer_config).resolve().parent / bank
        bank = bank.resolve()
        entries = load_supervision_examples(bank, family="robodojo", task=task, count=1)
        examples = examples_payload(entries, family="robodojo", task=task, bank=bank)
    reviewer = ServiceRuntime(services, bindings, builtin_registry())
    registry = builtin_registry()
    registry.register(
        "repair_controls",
        lambda _: ObjectAdapter(
            {"execute_plan": lambda payload: bridge.execute_plan(payload["plan"])},
            thread_bound=True,
        ),
    )
    controls = ServiceRuntime(
        {"robot": ServiceSpec("repair_controls")},
        {"repair": RoleBinding("robot", ("execute_plan",))},
        registry,
    )
    with reviewer, controls:
        Path(directory).mkdir(parents=True, exist_ok=True)
        (Path(directory) / "bindings.json").write_text(
            json.dumps(
                {
                    "review": reviewer.describe(),
                    "control": controls.describe(),
                },
                indent=2,
            )
        )
        return WindowSupervisor(
            environment=env,
            policy=client,
            bridge=bridge,
            screen=reviewer.role("screen") if "screen" in bindings else None,
            judge=reviewer.role("judge"),
            repair_api=ModelAPI(service=controls.role("repair")),
            directory=directory,
            window_chunks=supervision.get("window_chunks", window_chunks),
            workflow=workflow,
            history_config=history_config,
            examples=examples,
            **{key: supervision[key] for key in (
                "bounded", "confirm_windows", "risk_threshold", "max_interventions"
            ) if key in supervision},
        ).run()
