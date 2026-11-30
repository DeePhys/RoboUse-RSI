"""Run the owned Python cells policy behind a private simulator connection."""

import json
import os
import socket
import threading
import traceback
from pathlib import Path

from robouse_rsi.config.pyrualean import PyRUALeanConfig
from robouse_rsi.config.python_cells_source import ROBOT
from robouse_rsi.core.execution import EXECUTION_STATUS_KEY
from robouse_rsi.integrations.models.segmentation_provenance import dependency_record
from robouse_rsi.integrations.transport.native_policy import receive, send


def serve(
    config_path, fd, output, *, capture_only=False, config_type=PyRUALeanConfig, episode_runner=None
):
    config = config_type.load(config_path)
    from robouse_rsi.execution.code.native.bridge import Bridge

    output = Path(output).absolute()
    output.mkdir(parents=True, exist_ok=False)
    bridge = Bridge(poll_s=0.1)
    result = None
    done = threading.Event()
    with socket.socket(fileno=fd) as channel:
        request = receive(channel)
        if request.get("operation") != "start":
            raise ValueError("First policy request must be start")
        observation = request["observation"]
        info = observation["additional_info"][EXECUTION_STATUS_KEY]
        if episode_runner is None:
            from robouse_rsi.execution.code.native import host
            from robouse_rsi.execution.code.native.episode import play_episode
            from robouse_rsi.execution.code.presentation.prompt import build_prompt
            from robouse_rsi.execution.code.primitives.adapters import get_adapter

            cell = host.Cell(
                suite="arx_x5", task=info["task_name"], seed=info["layout"], cuda_device=0
            )
        bridge.reset()
        bridge.update_obs(observation)

        def play_unrecorded():
            nonlocal result
            try:
                if episode_runner is not None:
                    result = episode_runner(config, bridge, output, capture_only=capture_only)
                    (output / "result.json").write_text(json.dumps(result, indent=2))
                    return
                checkpoint = None if capture_only else config.checkpoint()
                from robouse_rsi.core.recording import record_evidence

                record_evidence(
                    "runtime", "code_policy.dependencies", **dependency_record(checkpoint)
                )
                (output / "dependencies.json").write_text(
                    json.dumps(dependency_record(checkpoint), indent=2)
                )
                if capture_only:
                    toolkit, _ = host.boot(cell, output, bridge=bridge, env_only=True)
                    card = host.dump_card(toolkit, cell, output)
                    prompt = build_prompt(
                        "cells",
                        card,
                        budget_s=int(config.max_wall_seconds),
                        max_programs=None,
                        images="on-demand",
                        feedback="pure",
                        budget_mode="calls",
                        adapter=get_adapter(ROBOT),
                        primitives=getattr(config, "primitives", "no-vla"),
                        instructions=config.instructions,
                        prompt_file=config.prompt_file,
                    )
                    record_evidence(
                        "runtime",
                        "code_policy.capture",
                        prompt=prompt,
                        images=dict(card.images),
                        training_eligible=False,
                    )
                    (output / "prompt.txt").write_text(prompt)
                    result = {"status": "capture_only", "scored": False, "success": None}
                    (output / "result.json").write_text(json.dumps(result, indent=2))
                else:
                    os.environ["SAM3_CHECKPOINT_PATH"] = str(checkpoint)
                    result = play_episode(
                        cell,
                        output,
                        arm="cells",
                        robot=ROBOT,
                        runtime="openai",
                        model_transport=config.model_transport,
                        model=config.model,
                        reasoning_effort=config.reasoning_effort,
                        max_turns=config.max_turns,
                        budget_s=config.max_wall_seconds,
                        images="on-demand",
                        feedback="pure",
                        primitives=getattr(config, "primitives", "no-vla"),
                        instructions=config.instructions,
                        prompt_file=config.prompt_file,
                        max_attempts=1,
                        base_url=config.endpoint(),
                        api_key_env=config.api_key_env,
                        boot_options={"bridge": bridge, "policy_config": config},
                        openai_options={
                            "max_tokens": config.max_tokens,
                            "nudges": config.nudges,
                            "request_timeout_s": config.request_timeout_seconds,
                            "extra_body": {"reasoning_effort": config.reasoning_effort},
                        },
                    )
            except BaseException as exc:
                result = {
                    "status": "worker_error",
                    "error": {"type": type(exc).__name__, "detail": str(exc)},
                }
                (output / "worker-error.json").write_text(json.dumps(result, indent=2))
                traceback.print_exc()
            finally:
                bridge.finish()
                done.set()

        def play():
            root = os.environ.get("ROBOUSE_RSI_NATIVE_RECORDING_ROOT")
            if not root:
                return play_unrecorded()
            from robouse_rsi.runtime.recording import ExperimentRecorder

            experiment = ExperimentRecorder(root, attach=True)
            try:
                with experiment.episode().scope():
                    play_unrecorded()
            finally:
                experiment.close()

        thread = threading.Thread(target=play, name="code-policy-episode", daemon=True)
        thread.start()
        send(channel, {"ok": True})
        try:
            while True:
                request = receive(channel)
                op = request.get("operation")
                if op == "observe":
                    bridge.update_obs(request["observation"])
                    response = None
                elif op == "action":
                    response = bridge.get_action()
                    if bridge.action_operation and isinstance(response, list) and response:
                        response = {
                            "actions": response,
                            "parent_operation_id": bridge.action_operation,
                        }
                elif op == "end":
                    bridge.episode_end(request["verdict"])
                    response = None
                elif op == "result":
                    response = result if done.is_set() else None
                elif op == "close":
                    send(channel, {"ok": True})
                    break
                else:
                    raise ValueError(f"Unknown policy operation: {op}")
                send(channel, {"ok": True, "result": response})
        except EOFError:
            pass
        finally:
            bridge.abandon()
    return 0
