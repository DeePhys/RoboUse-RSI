"""Run the unchanged upstream policy behind a private simulator connection."""

import json
import os
import socket
import threading
import traceback
from pathlib import Path

from openrsi.config.pyrualean import PyRUALeanConfig
from openrsi.integrations.pyrualean.protocol import receive, send
from openrsi.integrations.pyrualean.provenance import dependency_record
from openrsi.integrations.pyrualean.source import ROBOT, activate


def serve(config_path, fd, output, *, capture_only=False):
    config = PyRUALeanConfig.load(config_path)
    activate(config.source_root)
    from pyrualean.hosts import xpolicylab_robodojo_rgb as host
    from pyrualean.hosts.xpolicylab_bridge import Bridge
    from pyrualean.play import build_prompt, play_episode
    from pyrualean.robots import get_adapter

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
        info = observation["additional_info"]["pyrualean"]
        cell = host.Cell(suite="arx_x5", task=info["task_name"], seed=info["layout"], cuda_device=0)
        bridge.reset()
        bridge.update_obs(observation)

        def play():
            nonlocal result
            try:
                checkpoint = None if capture_only else config.checkpoint()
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
                        primitives="no-vla",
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
                        model=config.model,
                        reasoning_effort=config.reasoning_effort,
                        max_turns=config.max_turns,
                        budget_s=config.max_wall_seconds,
                        images="on-demand",
                        feedback="pure",
                        primitives="no-vla",
                        max_attempts=1,
                        base_url=config.endpoint(),
                        api_key_env=config.api_key_env,
                        boot_options={"bridge": bridge},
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

        thread = threading.Thread(target=play, name="pyrualean-episode", daemon=True)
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
