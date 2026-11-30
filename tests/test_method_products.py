"""Remaining method runtimes: real orchestration/HTTP/IPC, external test doubles only."""

import json
import sys
from contextlib import contextmanager
from types import SimpleNamespace

from acceptance_records import check_products
from test_pyrualean import FakeEnv, scripted_endpoint

from robouse_rsi.core.recording import record_evidence


def test_hexashell_cells_products(tmp_path, monkeypatch):
    import robouse_rsi.execution.code.native.controller as runtime
    from robouse_rsi.execution.code.cells.controller import run_native

    original = runtime.owned_process
    bootstrap = """
import sys
from robouse_rsi.integrations.models import sam3_multi
from types import SimpleNamespace
sam3_multi.LocalCandidates = lambda checkpoint: SimpleNamespace(health=lambda: {"ok": True}, close=lambda: None)
from robouse_rsi.cli.robot_cells_commands import worker
raise SystemExit(worker(sys.argv[1:]))
"""

    @contextmanager
    def process(command, **kwargs):
        assert command[4] == "robot-cells-worker"
        with original([command[0], "-u", "-c", bootstrap, *command[5:]], **kwargs) as proc:
            yield proc

    monkeypatch.setattr(runtime, "owned_process", process)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    checkpoint = tmp_path / "fixture-sam3.pt"
    checkpoint.touch()
    calls = [
        ("python", {"code": "robot.look('all', tile=True)\nprint(robot.wait(2))"}),
        ("finish", {"status": "keep_partial", "summary": "bounded test"}),
    ]
    with scripted_endpoint(calls) as (endpoint, requests):
        config = tmp_path / "config.json"
        config.write_text(
            json.dumps(
                {
                    "policy_python": sys.executable,
                    "base_url": endpoint,
                    "stream": False,
                    "sam3_checkpoint": str(checkpoint),
                    "max_wall_seconds": 45,
                    "wrap_up_seconds": 5,
                    "max_turns": 3,
                }
            )
        )
        env = FakeEnv(limit=20)
        env.save_dir = tmp_path / "native"
        output = tmp_path / "run"
        result = run_native(env, config, output, task="general_pickup")
    assert result["steps"] == 2 and len(requests) == 2
    check_products(output, method="hexashell_cells", frames=2, llm_samples=2, cameras=3)


def test_spotter_products(tmp_path):
    from robouse_rsi.orchestration.recovery.execution.robodojo_supervision import (
        RoboDojoSupervision,
    )
    from robouse_rsi.orchestration.supervision.runner import WindowSupervisor

    env = FakeEnv(limit=12)
    env.end_flag = [False]
    bridge = RoboDojoSupervision(env)
    bridge.result = lambda: {
        "steps": env.take_action_cnt[0],
        "success": False,
        "terminal": env.is_episode_end(),
    }

    class Policy:
        def call(self, func_name, **kwargs):
            if func_name == "get_action":
                return [
                    {
                        **{k: v.tolist() for k, v in env.state.items()},
                        "left_arm_joint_state": [0.01] * 6,
                    }
                ]

    judges = []

    def screen(payload, **options):
        record_evidence("llm", "request.submitted", **payload)
        answer = {"risk": 8, "reason": "fixture missed grasp"}
        record_evidence("llm", "response.received", body={"raw_text": json.dumps(answer)})
        return answer

    def judge(payload, **options):
        judges.append(payload)
        record_evidence("llm", "request.submitted", **payload)
        answer = {"verdict": "continue", "reason": "fixture progress", "plan": []}
        if len(judges) == 1:
            answer = {
                "verdict": "repair",
                "reason": "open gripper",
                "plan": [{"op": "gripper", "arm": "right", "delta": [0, 0, 0], "gripper": "open"}],
            }
        record_evidence("llm", "response.received", body={"raw_text": json.dumps(answer)})
        return answer

    output = tmp_path / "run"
    loop = WindowSupervisor(
        environment=env,
        policy=Policy(),
        bridge=bridge,
        screen=SimpleNamespace(call=screen),
        judge=SimpleNamespace(call=judge),
        repair_api=bridge,
        directory=output,
        window_chunks=1,
    )
    report = loop.run()
    assert judges and report["steps"] == 12
    assert report["interventions"] == 1
    check_products(output, method="spotter", frames=12, cameras=3)


def test_supervision_image_is_never_truncated_during_review(tmp_path, monkeypatch):
    import numpy as np
    from PIL import Image

    from robouse_rsi.core.types import Observation
    from robouse_rsi.orchestration.supervision.runner import save_observation

    observation = Observation(
        "fixture", 3, {"overview": np.full((8, 8, 3), 80, dtype=np.uint8)}, {}
    )
    first, _ = save_observation(observation, tmp_path)
    reader_path = first.images["montage"]
    original = Image.Image.save

    def during_write(image, destination, *args, **kwargs):
        # Simulate a reviewer read exactly while the writer's target is empty.
        from pathlib import Path

        Path(destination).write_bytes(b"")
        with Image.open(reader_path) as concurrent:
            concurrent.verify()
        return original(image, destination, *args, **kwargs)

    monkeypatch.setattr(Image.Image, "save", during_write)
    save_observation(observation, tmp_path)
    with Image.open(reader_path) as completed:
        completed.verify()
    assert len(list(tmp_path.glob("*.jpg"))) == 1
