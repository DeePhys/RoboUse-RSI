"""Wire general robot cells to owned providers, recording and native benchmark control."""

import hashlib
import importlib.util
import json
import os
import time
from dataclasses import asdict
from pathlib import Path

from openrsi.config.robot_cells import source_record
from openrsi.config.robot_geometry import check_robot_geometry
from openrsi.core.recording import current_sink, record_evidence
from openrsi.execution.code.cells.host import RobotHost
from openrsi.execution.code.kernel.host import Kernel
from openrsi.execution.tools.robot_cell_schema import TOOLS
from openrsi.integrations.providers.cell_gateway import AnthropicGateway, Gateway, Reply, read_usage
from openrsi.memory.context.image_window import Conversation
from openrsi.robotics.perception.robot_state import parse_obs


def check_dependencies():
    from openrsi.integrations.isolation import python_cells  # noqa: F401

    return {
        **source_record(),
        **check_robot_geometry(),
        "sam3_installed": importlib.util.find_spec("sam3") is not None,
    }


class RobotBridge:
    def __init__(self, bridge):
        self.bridge, self.seq = bridge, 0

    @property
    def over(self):
        return self.bridge.over is not None

    @property
    def verdict(self):
        return self.bridge.over

    def act(self, action):
        from openrsi.execution.code.native.bridge import EpisodeOver as BridgeOver
        from openrsi.robotics.motion.pose_control.driver import EpisodeOver

        try:
            obs = self.bridge.step(action)
        except BridgeOver:
            raise EpisodeOver(self.bridge.over) from None
        self.seq += 1
        return self.seq, obs


def task_prompt(host, config):
    from openrsi.config.prompt_sources import read_prompt
    from openrsi.utils.paths import PACKAGE_ROOT

    sources = config.system_prompt_files
    if sources is None:
        sources = [
            str(p) for p in sorted((PACKAGE_ROOT / "config/prompts/robot_cells").glob("*.md"))
        ]
    system = "\n\n".join(read_prompt(source) for source in sources)
    from openrsi.execution.tools.robot_api import describe_api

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
            p = Path(value)
            data = p.read_bytes()
            text += f"\n\n## {label}\n" + data.decode("utf-8")
            used[name] = {"path": str(p), "sha256": hashlib.sha256(data).hexdigest()}
    if not config.score_file:
        text += "\nNo scoring table is supplied. Follow the benchmark instruction; only its native verdict determines success."
    return system, text, used


class CellContext:
    def __init__(self, config, bridge, output):
        self.config, self.bridge, self.output = config, bridge, Path(output)
        self.deadline = time.monotonic() + config.max_wall_seconds
        self.turns = self.cells = 0
        self.finished = None
        self.pictures = []
        self.gateway = self.scene = self.kernel = None
        from openrsi.robotics.motion.pose_control.ik import SPEEDS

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
        from openrsi.integrations.models.sam3_candidates import Sam3Client
        from openrsi.integrations.models.sam3_multi import LocalCandidates
        from openrsi.robotics.perception.multiview.scene import Scene

        client = (
            Sam3Client(self.config.sam3_url)
            if self.config.sam3_url
            else LocalCandidates(self.config.checkpoint())
        )
        self.scene = Scene(self.config.sam3_url or "local", client=client, log=self.log)
        self.host.bind_scene(self.scene)
        s = self.config
        self.kernel = Kernel(
            self.output / "workspace",
            self.host.dispatch,
            cpu_s=s.cell_cpu_seconds,
            idle_s=s.cell_idle_seconds,
            total_s=s.cell_total_seconds,
            log=self.log,
        )
        self.kernel.start()
        if s.model_transport == "codex":
            from openrsi.execution.code.native.model import recorded_transport
            from openrsi.integrations.providers.code_chat import codex_transport

            self.post = recorded_transport(
                None,
                codex_transport(
                    model=s.model, effort=s.reasoning_effort, directory=self.output / "codex"
                ),
                provider="codex",
            )
        else:
            factory = AnthropicGateway if s.api == "anthropic" else Gateway
            self.gateway = factory(
                s.endpoint(),
                os.environ.get(s.api_key_env, ""),
                s.model,
                reasoning_effort=s.reasoning_effort,
                max_tokens=s.max_tokens,
                request_timeout_s=s.request_timeout_seconds,
                stream=s.stream,
                log=self.log,
            )
            # Capture each actual HTTP attempt; the gateway still owns retries/stream assembly.
            post = self.gateway._post

            def recorded(payload, timeout):
                body = json.loads(payload)
                response = None
                from openrsi.execution.code.native.model import ProviderResponse

                def invoke():
                    nonlocal response
                    record_evidence("llm", "request.submitted", body=body, transport=s.api)
                    response = post(payload, timeout)
                    status, data, problem = response
                    if status:
                        record_evidence(
                            "llm",
                            "response.received",
                            body=data,
                            status_code=status,
                            usage=data.get("usage") if isinstance(data, dict) else None,
                        )
                    if status != 200 or not isinstance(data, dict) or not data.get("choices"):
                        record_evidence("runtime", "provider.retry", status=status, problem=problem)
                        raise ProviderResponse(status, data)
                    return data

                sink = current_sink()
                try:
                    if sink:
                        sink.call(
                            "llm",
                            "generate",
                            invoke,
                            body,
                            role="planner",
                            metadata={"model": s.model, "transport": s.api},
                        )
                    else:
                        invoke()
                except ProviderResponse:
                    pass  # the gateway owns retries; the individual attempt is recorded failed
                return response

            self.gateway._post = recorded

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
        if self.gateway:
            return self.gateway.ask(messages, TOOLS, deadline=self.deadline, stop=lambda: self.over)
        body = {"model": self.config.model, "messages": messages, "tools": TOOLS}
        _, response = self.post(
            "codex",
            body,
            min(self.config.request_timeout_seconds, max(1, self.deadline - time.monotonic())),
        )
        choice = response["choices"][0]
        msg = choice["message"]
        return Reply(
            msg.get("content") or "",
            msg.get("tool_calls") or [],
            choice.get("finish_reason"),
            read_usage(response.get("usage")),
            raw_message=msg,
        )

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
        for item in (self.kernel, self.gateway, self.scene):
            if item is not None:
                item.close()


def play(config, bridge, output, *, capture_only=False):
    from openrsi.orchestration.registry import builtin_methods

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
            builtin_methods().build(config.cell_method, context_kind="robot_cells").run(context)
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
