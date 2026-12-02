# Copyright 2026 PyRUA-Lean Contributors. Licensed under Apache-2.0.
# Adapted by RoboUse-RSI; see THIRD_PARTY_NOTICES.md#pyrua-lean.
"""Assemble the cells loop over injected native primitives and model transport."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from robouse_rsi.execution.code.dialogue.dialogue import run_openai_agent
from robouse_rsi.execution.code.dialogue.toolkit import ArmToolkit
from robouse_rsi.execution.code.native import host
from robouse_rsi.execution.code.native.model import recorded_transport
from robouse_rsi.execution.code.presentation.prompt import build_prompt
from robouse_rsi.execution.code.primitives.adapters import get_adapter
from robouse_rsi.execution.code.primitives.backend import Ledger


def play_episode(
    cell,
    out_dir,
    *,
    model,
    reasoning_effort="high",
    max_turns=100,
    budget_s=5400,
    base_url=None,
    api_key_env="OPENAI_API_KEY",
    boot_options=None,
    openai_options=None,
    arm="cells",
    robot="robodojo_xpl_rgb",
    runtime="openai",
    model_transport="http",
    images="on-demand",
    feedback="pure",
    primitives="no-vla",
    max_attempts=1,
    instructions="",
    prompt_file=None,
):
    if (arm, runtime, max_attempts) != ("cells", "openai", 1) or primitives not in (
        "full",
        "no-vla",
    ):
        raise ValueError("This preset implements online cells with one attempt")
    out_dir = Path(out_dir).absolute()
    out_dir.mkdir(exist_ok=True, parents=True)
    workspace = out_dir / "workspace"
    workspace.mkdir(exist_ok=True)
    previous = Path.cwd()
    started = time.monotonic()
    toolkit = None
    cells = None
    ledger = Ledger()
    result = {"status": "boot_error", "error": None, "environment_success": False}
    try:
        toolkit, _ = host.boot(cell, out_dir, **(boot_options or {}))
        backend = host.make_backend(toolkit)
        adapter = get_adapter(robot)
        card = host.dump_card(toolkit, cell, out_dir)
        robo = adapter.robot_cls(backend, ledger=ledger, primitives=primitives)
        cells = ArmToolkit(
            robo,
            arm=arm,
            workspace=workspace,
            program_timeout_s=budget_s,
            images=images,
            feedback=feedback,
            max_turns=max_turns,
        )
        prompt = build_prompt(
            arm,
            card,
            budget_s=int(budget_s),
            max_programs=None,
            images=images,
            feedback=feedback,
            budget_mode="calls",
            adapter=adapter,
            primitives=primitives,
            instructions=instructions,
            prompt_file=prompt_file,
        )
        (out_dir / "prompt.txt").write_text(prompt)
        os.chdir(workspace)
        transport = None
        if model_transport == "codex":
            from robouse_rsi.integrations.providers.code_chat import codex_transport

            transport = codex_transport(
                model=model, effort=reasoning_effort, directory=out_dir / "model-calls"
            )
        generation = run_openai_agent(
            prompt,
            list(card.images.values()),
            cells,
            model=model,
            base_url=base_url,
            api_key=os.environ.get(api_key_env),
            max_turns=max_turns,
            budget_s=budget_s,
            out_dir=out_dir,
            arm=arm,
            on_timeout=lambda: robo._stop_episode("timeout"),
            should_stop=backend.episode_over,
            transport=recorded_transport(
                os.environ.get(api_key_env), transport, provider=model_transport
            ),
            **(openai_options or {}),
        )
        generation["transport"] = model_transport
        backend.conclude()
        status = generation["status"]
        if status == "completed" and cells.turn_budget_exhausted:
            status = "call_budget"
        result.update(
            status=status,
            generation=generation,
            openai_returncode=generation["returncode"],
            finish=cells.finish,
            environment_success=bool(backend.solved()),
            env_steps_total=backend.env_steps(),
        )
    except BaseException as exc:
        result.update(status="error", error={"type": type(exc).__name__, "detail": str(exc)})
    finally:
        if toolkit is not None:
            toolkit.close()
        os.chdir(previous)
        result.update(
            calls=len(ledger),
            stateful_calls=ledger.stateful_calls(),
            env_steps=ledger.env_steps(),
            total_wall_s=time.monotonic() - started,
        )
        (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    return result
