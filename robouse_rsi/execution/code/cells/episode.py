import hashlib
import importlib.util
import json
import time
from dataclasses import asdict
from pathlib import Path

from robouse_rsi.config.execution.policies.robot_cells import source_record
from robouse_rsi.config.prompt_sources import read_prompt
from robouse_rsi.config.robotics.geometry import check_robot_geometry
from robouse_rsi.context.assembly.image_window import Conversation
from robouse_rsi.core.recording import record_evidence
from robouse_rsi.execution.code.cells.host import RobotHost
from robouse_rsi.execution.code.cells.model import CellDecisionModel
from robouse_rsi.execution.code.kernel.host import Kernel
from robouse_rsi.execution.code.native.bridge import EpisodeOver as BridgeOver
from robouse_rsi.execution.tools.robot_api import describe_api
from robouse_rsi.execution.tools.robot_cell_schema import NUDGE
from robouse_rsi.robotics.motion.pose_control.driver import EpisodeOver
from robouse_rsi.robotics.motion.pose_control.ik import SPEEDS
from robouse_rsi.robotics.perception.robot_state import parse_obs
from robouse_rsi.utils.paths import PACKAGE_ROOT


def check_dependencies():
    from robouse_rsi.execution.code.kernel import isolation  # noqa: F401

    return {
        **source_record(),
        **check_robot_geometry(),
        "sam3_installed": importlib.util.find_spec("sam3") is not None,
    }


class RobotBridge:
    def __init__(self, bridge):
        self.bridge = bridge
        self.seq = 0

    @property
    def over(self):
        return self.bridge.over is not None

    @property
    def verdict(self):
        return self.bridge.over

    def act(self, action):
        try:
            obs = self.bridge.step(action)
        except BridgeOver:
            raise EpisodeOver(self.bridge.over) from None
        self.seq += 1
        return self.seq, obs


def task_prompt(host, config):
    sources = config.system_prompt_files
    if sources is None:
        sources = [
            str(p) for p in sorted((PACKAGE_ROOT / "execution/code/cells/prompts").glob("*.md"))
        ]
    system = "\n\n".join(read_prompt(source) for source in sources)
    contract = describe_api(config.robot_api)
    if "{{robot_api}}" in system:
        system = system.replace("{{robot_api}}", contract)
    else:
        system += "\n\n" + contract
    text = (
        str(host._task())
        + f"\nUp to {config.max_turns} replies and {config.max_wall_seconds / 60:g} minutes."
    )
    used = {}
    if config.instructions:
        text += "\n\n## Experiment instructions\n" + config.instructions
    for label, name in (
        ("Explicit task skill", "skill_file"),
        ("Public task scoring description", "score_file"),
    ):
        value = getattr(config, name)
        if value:
            resource_path = Path(value)
            data = resource_path.read_bytes()
            text += f"\n\n## {label}\n" + data.decode("utf-8")
            used[name] = {"path": str(resource_path), "sha256": hashlib.sha256(data).hexdigest()}
    if not config.score_file:
        text += "\nNo scoring table is supplied. Follow the benchmark instruction; only its native verdict determines success."
    return system, text, used


class CellContext:
    def __init__(self, config, bridge, output):
        self.config = config
        self.bridge = bridge
        self.output = Path(output)
        self.deadline = time.monotonic() + config.max_wall_seconds
        self.turns = self.cells = 0
        self.nudges_remaining = config.nudges
        self.finished = None
        self.pictures = []
        self.scene = self.kernel = None
        self.model = CellDecisionModel(config)
        self.host = RobotHost(
            RobotBridge(bridge),
            parse_obs(bridge.get_obs(), 0),
            log=self.log,
            attach=self.attach,
            speed=SPEEDS[config.motion],
            robot_api=config.robot_api,
        )
        system, text, used = task_prompt(self.host, config)
        self.conversation = Conversation(
            system,
            images_max=config.images_max,
            images_low=config.images_low,
            bytes_max=config.images_bytes_max,
            quality=config.jpeg_quality,
        )
        pictures = [
            self.conversation.picture(image, f"{cam} at start", pinned=True, kind="initial")
            for cam, image in self.host.snap.images.items()
        ]
        self.conversation.user(text, pictures)
        (self.output / "prompt.txt").write_text(system + "\n\n" + text)
        record_evidence(
            "runtime",
            "code_policy.context",
            source=source_record(),
            resources=used,
            settings=config.to_dict(),
        )

    def log(self, event):
        record_evidence("runtime", "robot_cells." + event.get("kind", "event"), **event)

    @property
    def over(self):
        return self.bridge.over is not None

    def start(self):
        from robouse_rsi.integrations.models.sam3_candidates import Sam3Client
        from robouse_rsi.integrations.models.sam3_multi import LocalCandidates
        from robouse_rsi.robotics.perception.multiview.scene import Scene

        client = (
            Sam3Client(self.config.sam3_url)
            if self.config.sam3_url
            else LocalCandidates(self.config.checkpoint())
        )
        self.scene = Scene(self.config.sam3_url or "local", client=client, log=self.log)
        self.host.bind_scene(self.scene)
        self.kernel = Kernel(
            self.output / "workspace",
            self.host.dispatch,
            cpu_s=self.config.cell_cpu_seconds,
            idle_s=self.config.cell_idle_seconds,
            total_s=self.config.cell_total_seconds,
            log=self.log,
        )
        self.kernel.start()
        self.model.start(self.output, self.log)

    def trim(self):
        dropped = self.conversation.trim()
        if dropped:
            record_evidence(
                "runtime",
                "memory.images_trimmed",
                pictures=dropped,
                thinking_cleared=self.conversation.thinking_cleared,
            )

    def ask(self):
        messages = self.conversation.wire()
        return self.model.ask(messages, deadline=self.deadline, stop=lambda: self.over)

    def next_calls(self):
        self.trim()
        reply = self.ask()
        self.turns += 1
        turn = self.turns
        calls = []
        for call_index, raw in enumerate(reply.calls):
            function = raw.get("function") or {}
            arguments = function.get("arguments", {})
            calls.append(
                {
                    "id": raw.get("id") or f"call_{turn}_{call_index}",
                    "type": "function",
                    "function": {
                        "name": str(function.get("name") or ""),
                        "arguments": arguments
                        if isinstance(arguments, str)
                        else json.dumps(arguments),
                    },
                }
            )
        self.remember(reply, calls)
        return calls

    def budget_exhausted(self):
        return self.turns >= self.config.max_turns or time.monotonic() >= self.deadline

    def nudge(self):
        if self.nudges_remaining == 0:
            raise RuntimeError("Model exhausted its no-tool-call allowance")
        self.nudges_remaining -= 1
        self.conversation.user(NUDGE)

    def answer(self, call):
        if self.finished or self.over:
            return "Not run: the episode has ended."
        name = call["function"]["name"]
        try:
            args = json.loads(call["function"]["arguments"])
            if not isinstance(args, dict):
                raise ValueError("arguments must be an object")
        except (ValueError, TypeError) as exc:
            return f"Invalid tool arguments: {exc}"
        if name == "python":
            code = args.get("code")
            if not isinstance(code, str) or not code.strip():
                return "python requires nonempty code."
            return self.execute_cell(code)
        if name == "finish":
            if args.get("status") not in ("no_budget", "stuck", "keep_partial") or not isinstance(
                args.get("summary"), str
            ):
                return "finish requires a valid status and summary."
            self.finished = args
            return "Episode ended; the benchmark judges the actual scene."
        return f"Unknown tool {name!r}; use python or finish."

    def remember(self, reply, calls):
        self.conversation.assistant(
            reply.text,
            calls,
            reply.raw_message.get("_blocks"),
            reply.reasoning
            if self.config.history_reasoning and self.config.api == "openai"
            else None,
        )

    def attach(self, kind, image, caption):
        self.pictures.append(self.conversation.picture(image, caption, kind=kind))

    def begin_tools(self):
        self.pictures = []

    def execute_cell(self, code):
        self.cells += 1
        before = self.host.snap.step
        picture_start = len(self.pictures)
        result = self.kernel.run(code)
        record_evidence(
            "runtime",
            "code_policy.cell",
            number=self.cells,
            code=code,
            step_before=before,
            step_after=self.host.snap.step,
            requested_images=[
                {
                    "type": "image_url",
                    "image_url": {"url": pic.url},
                    "caption": pic.caption,
                    "number": pic.number,
                }
                for pic in self.pictures[picture_start:]
            ],
            **asdict(result),
        )
        text = result.output.strip()
        if result.error:
            text += "\n" + result.error
        if len(text) > 16000:
            text = text[:10000] + "\n[output middle truncated]\n" + text[-6000:]
        text = (
            (text.strip() or "(no output)")
            + f"\n— step {self.host.snap.step} of {self.host.snap.step_limit}; reply {self.turns} of {self.config.max_turns}"
        )
        if result.restarted:
            text += "\nPython worker restarted; variables were lost."
        if result.stopped or self.over:
            text += "\n" + self.host.over_reason()
        return text

    def feedback(self, call, text):
        self.conversation.tool(call["id"], text)
        record_evidence(
            "runtime",
            "tool_results",
            record={
                "call_id": call["id"],
                "name": call["function"]["name"],
                "cell": self.cells,
                "content": text,
            },
        )

    def end_tools(self):
        if self.pictures:
            self.conversation.user(
                "Pictures from robot.look() in this turn (latest 8):", self.pictures[-8:]
            )
        self.host.pictures_shown()

    def close(self):
        for item in (self.kernel, self.model, self.scene):
            if item is not None:
                item.close()


def play(config, bridge, output, *, capture_only=False):
    from robouse_rsi.orchestration.registry import builtin_workflows

    # Native and batch launchers can bypass the standalone CLI's --check path.
    # Check both assets before receiving observations or constructing motion/perception.
    geometry = check_robot_geometry()
    record_evidence("runtime", "code_policy.geometry", **geometry)
    context = CellContext(config, bridge, output)
    try:
        if capture_only:
            record_evidence(
                "runtime",
                "code_policy.capture",
                messages=context.conversation.wire(),
                training_eligible=False,
            )
            return {"status": "capture_only", "scored": False, "success": None}
        context.start()
        status = (
            builtin_workflows().build(config.cell_method, context_kind="robot_cells").run(context)
        )
        bridge.finish()
        verdict = bridge.verdict(timeout_s=config.wrap_up_seconds)
        if verdict is None:
            raise TimeoutError("Benchmark did not report a final verdict")
        return {
            "status": status,
            "environment_success": bool(verdict.get("success")),
            "turns": context.turns,
            "cells": context.cells,
            "pictures_dropped": context.conversation.dropped,
            "finish": context.finished,
            "source": source_record(),
        }
    finally:
        context.close()
