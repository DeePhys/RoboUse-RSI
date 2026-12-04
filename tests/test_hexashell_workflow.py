import hashlib
import json
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from robouse_rsi.config.execution.policies.hexashell import HexaShellConfig
from robouse_rsi.config.execution.policies.shell_profiles import (
    COMMIT,
    profile,
    task_prompt,
    verify_source,
)
from robouse_rsi.config.integrations.task_packs import pack_root
from robouse_rsi.execution.tools.shell_protocol import base_commands, parse_command
from robouse_rsi.orchestration.registry import builtin_workflows

ROOT = Path(__file__).resolve().parents[1]

SOURCE = pack_root()


@pytest.fixture
def hexa():
    if not (SOURCE / "interface/INTERFACE.md").is_file():
        pytest.skip(
            "Prepare optional task tools: python -m robouse_rsi assets task-pack robodojo-shell"
        )
    for package in ("numpy", "scipy", "cv2", "PIL", "transforms3d"):
        pytest.importorskip(package)
    from robouse_rsi.config.execution.policies.shell_profiles import activate

    activate(SOURCE)
    from robouse_rsi.execution.tools.shell_registry import Registry

    return Registry


def test_workflow_registration_and_context_boundary():
    method = builtin_workflows().build({"name": "shell_commands"}, context_kind="shell")
    calls = []
    context = SimpleNamespace(
        start=lambda: calls.append("start"),
        ended=lambda: "execute" in calls,
        next_command=lambda: "request",
        execute=lambda request: calls.append("execute"),
        finish=lambda: calls.append("finish"),
    )
    method.run(context)
    assert calls == ["start", "execute", "finish"]
    with pytest.raises(ValueError, match="different runtime context"):
        builtin_workflows().build({"name": "shell_commands"}, context_kind="agent")


@pytest.mark.parametrize(
    "values",
    [
        {"max_wall_seconds": 0},
        {"max_wall_seconds": True},
        {"max_wall_seconds": float("nan")},
        {"reasoning_effort": 'xhigh"\n'},
        {"model": ""},
    ],
)
def test_invalid_settings(values):
    with pytest.raises(ValueError):
        HexaShellConfig(**values)


def test_config_relative_paths_and_rejection_of_credentials(tmp_path):
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"source_root": "source", "codex_bin": "bin/codex"}))
    parsed = HexaShellConfig.load(config)
    assert parsed.source_root == tmp_path / "source"
    assert parsed.codex_bin == tmp_path / "bin/codex"
    config.write_text('{"api_key":"do-not-store-keys"}')
    with pytest.raises(ValueError, match="Unknown"):
        HexaShellConfig.load(config)


@pytest.mark.parametrize(
    "argv",
    [
        [],
        "robo wait 1",
        ["unknown"],
        ["wait"],
        ["wait", "nan"],
        ["move", "both"],
        ["move", "left", "--dx"],
        ["move", "left", "--d", "1"],
        ["move", "left", "--dx", "1", "--dx", "2"],
        ["point", "left", "down"],
    ],
)
def test_protocol_rejects_invalid_requests(argv):
    with pytest.raises(ValueError):
        parse_command(argv, base_commands())


def test_protocol_converts_values_and_preserves_negative_positionals():
    name, args = parse_command(["robo", "move", "left", "--dx=-0.1"], base_commands())
    assert name == "move" and args == {"arm": "left", "dx": -0.1, "dy": 0.0, "dz": 0.0}
    assert parse_command(["wait", "-1"], base_commands())[1] == {"sec": -1.0}


def test_all_34_profiles_load_and_random_variants_use_identical_tools(hexa):
    tasks = sorted(p.parent.name for p in (SOURCE / "tasks").glob("*/enabled_tools.txt"))
    assert len(tasks) == 34
    for task in tasks:
        registry = hexa(SOURCE, task)
        assert registry.descriptors == hexa(SOURCE, task + "_random").descriptors
        assert len(registry.descriptors) == len(registry.commands) + 9
        assert registry.manual.startswith((SOURCE / "interface/INTERFACE.md").read_text())
        for tool in profile(SOURCE, task):
            assert (tool / "interface.md").read_text() in registry.manual
    assert verify_source(SOURCE)["commit"] == COMMIT
    with pytest.raises(ValueError, match="Open tasks"):
        profile(SOURCE, "general_pickup")
    with pytest.raises(ValueError):
        profile(SOURCE, "../../fold_clothes")


def test_prompt_uses_native_instruction_and_released_text(hexa):
    prompt = task_prompt(
        SOURCE, "fold_clothes_random", "Fold this clothing.", use_reference_notes=True
    )
    assert prompt.startswith("Fold this clothing.\n\nEXTERNAL TASK RECIPE")
    assert (SOURCE / "tasks/fold_clothes/notes.md").read_text() in prompt
    # The pinned upstream has no swap_blocks notes; do not invent them.
    assert "TASK NOTES" not in task_prompt(SOURCE, "swap_blocks", "Swap blocks.")
    with pytest.raises(ValueError, match="instruction"):
        task_prompt(SOURCE, "fold_clothes", "")


def test_source_drift_is_rejected_before_import(hexa, monkeypatch):
    # Owned algorithms may be extended; profile paths are validated without changing sys.path.
    from robouse_rsi.config.execution.policies.shell_profiles import activate

    before = list(sys.path)
    assert activate(SOURCE)["implementation"] == "robouse_rsi"
    assert sys.path == before
    with pytest.raises(FileNotFoundError):
        activate(SOURCE / "missing")


@pytest.fixture
def env(monkeypatch):
    import numpy as np

    from robouse_rsi.integrations.benchmarks.control.shell_episode import EpisodeAPI

    robots = [
        SimpleNamespace(tag=tag, arm_name=tag + "_arm", gripper_name=tag + "_gripper")
        for tag in ("left", "right")
    ]
    positions = {robot.tag: np.zeros(6) for robot in robots}
    manager = SimpleNamespace(
        robot_list=robots,
        get_joint=lambda r: {0: positions[r.tag].copy()},
        get_real_endpose=lambda r: {0: [0, 0, 1, 1, 0, 0, 0]},
        process_name=lambda name: name + "_joint_state",
    )
    value = SimpleNamespace(
        robot_manager=manager,
        take_action_cnt=[0],
        step_lim=20,
        control_freq=25,
        reward_manager=SimpleNamespace(get_reward=lambda final_check: [0.25]),
        get_obs=lambda: {
            "instruction": "Fold the clothing.",
            "state": {f"{tag}_arm_joint_state": positions[tag].copy() for tag in positions},
            "vision": {
                name: {"color": np.zeros((16, 16, 3), dtype=np.uint8)}
                for name in ("cam_head", "cam_left_wrist", "cam_right_wrist")
            },
        },
        is_episode_end=lambda: value.take_action_cnt[0] >= value.step_lim,
    )

    def action(payload):
        for tag in positions:
            positions[tag] = np.asarray(payload[f"{tag}_arm_joint_state"])
        value.take_action_cnt[0] += 1

    value.take_action = action
    monkeypatch.setattr(
        EpisodeAPI,
        "observe",
        lambda self: {
            "png": dict.fromkeys(
                ("cam_head", "cam_left_wrist", "cam_right_wrist"), b"fixture image"
            ),
            "cameras": {},
        },
    )
    return value


class ScriptedSession:
    """Run the real robo transport client without a model or simulator."""

    script = """
import subprocess

subprocess.run(["bin/robo", "wait", ".04"], check=True)
subprocess.run(["bin/robo", "done"], check=True)
"""

    def __init__(self, config, workspace, output):
        self.workspace = workspace
        self.process = None

    def start(self, prompt):
        self.process = subprocess.Popen(
            [sys.executable, "-c", self.script], cwd=self.workspace, stdout=subprocess.DEVNULL
        )

    def poll(self):
        return self.process.poll()

    def completed(self):
        return self.poll() == 0

    def close(self, *, grace):
        if self.process is not None:
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()


@pytest.mark.parametrize("source", [None, SOURCE])
def test_real_shell_client_reaches_workflow_scoring_and_records(env, tmp_path, monkeypatch, source):
    import robouse_rsi.execution.code.shell.controller as runtime

    monkeypatch.setattr(runtime, "CodexShellSession", ScriptedSession)
    monkeypatch.setattr(runtime, "check_installation", lambda config: "fixture")
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps({"source_root": str(source) if source else None, "max_wall_seconds": 10})
    )
    result = runtime.run(env, config, tmp_path / "run", task="fold_clothes")
    assert result["completed"] and result["scored"] and result["success"] is False
    assert result["benchmark"]["metrics"]["episode_score"] == 0.25
    assert result["steps"] == 1 and result["commands"] == 1
    records = [
        json.loads(line) for line in (tmp_path / "run/commands.jsonl").read_text().splitlines()
    ]
    assert len(records) == 2 and records[0]["step_after"] == 1
    assert records[-1]["result"]["episode_over"]
    assert (tmp_path / "run/observations/000_initial/state.json").is_file()
    assert (tmp_path / "run/benchmark-result.json").is_file()


@pytest.mark.parametrize(
    "script,timeout,error",
    [
        ("raise SystemExit(7)", 5, RuntimeError),
        ("import time; time.sleep(5)", 0.1, TimeoutError),
    ],
)
def test_model_failure_or_timeout_never_becomes_scored(
    env, tmp_path, monkeypatch, script, timeout, error
):
    import robouse_rsi.execution.code.shell.controller as runtime

    monkeypatch.setattr(ScriptedSession, "script", script)
    monkeypatch.setattr(runtime, "CodexShellSession", ScriptedSession)
    monkeypatch.setattr(runtime, "check_installation", lambda config: "fixture")
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"source_root": str(SOURCE), "max_wall_seconds": timeout}))
    with pytest.raises(error):
        runtime.run(env, config, tmp_path / "run", task="fold_clothes")
    result = json.loads((tmp_path / "run/result.json").read_text())
    assert not result["completed"] and not result["scored"] and result["success"] is None
    assert not (tmp_path / "run/benchmark-result.json").exists()


def test_capture_never_starts_model_or_scores(env, tmp_path, monkeypatch):
    import robouse_rsi.execution.code.shell.controller as runtime

    def forbidden(*args):
        raise AssertionError("Model/scorer must not be called")

    monkeypatch.setattr(runtime.CodexShellSession, "start", forbidden)
    monkeypatch.setattr(runtime, "check_installation", forbidden)
    env.reward_manager.get_reward = forbidden
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"source_root": str(SOURCE)}))
    result = runtime.run(env, config, tmp_path / "run", task="fold_clothes", capture_only=True)
    assert result["completed"] and not result["scored"] and result["steps"] == 0


def test_request_replay_is_rejected(env, tmp_path):
    from robouse_rsi.execution.code.shell.controller import HexaShellContext

    output, workspace = tmp_path / "run", tmp_path / "agent"
    output.mkdir()
    workspace.mkdir()
    context = HexaShellContext(
        env, HexaShellConfig(), output, workspace, "fold_clothes", session_factory=ScriptedSession
    )
    try:
        context.prepare()
        request = workspace / "inbox/request.json"
        request.write_text('{"argv":["wait",".04"]}')
        context.pending = request
        context.execute(request)
        with pytest.raises(ValueError, match="current unexecuted"):
            context.execute(request)
        assert env.take_action_cnt == [1]
    finally:
        context.close()


def test_read_only_tools_cannot_dispatch_actions_and_partial_failure_keeps_budget(
    env, tmp_path, hexa
):
    import numpy as np

    from robouse_rsi.integrations.benchmarks.control.shell_episode import EpisodeAPI
    from robouse_rsi.robotics.motion.shell_motion.core import BadRequest

    api = EpisodeAPI(env, tmp_path)
    tools = hexa(SOURCE)

    def move_then_fail(api, command, args):
        api.run({"left": np.zeros((1, 6))})
        raise BadRequest("fixture failure after physics")

    try:
        tools.commands["fixture"] = (SimpleNamespace(run=move_then_fail), {"budget": False})
        tools.descriptors["fixture"] = {"name": "fixture", "budget": False}
        _, code = tools.execute(api, ["fixture"])
        assert code == 1 and api.step == 0 and api.commands_used == 0
        tools.commands["fixture"][1]["budget"] = True
        _, code = tools.execute(api, ["fixture"])
        assert code == 2 and api.step == 1 and api.commands_used == 1
        api.deadline = time.monotonic() - 1
        with pytest.raises(TimeoutError):
            api.run({"left": np.zeros((1, 6))})
    finally:
        api.close()


def test_session_sandbox_and_config_serialization(tmp_path):
    from robouse_rsi.integrations.providers.codex_shell import native_command

    args = native_command(
        tmp_path, model="requested-model", effort="high", codex_bin="/usr/bin/codex"
    )
    assert args[args.index("--model") + 1] == "requested-model"
    assert "permissions.hexashell.network.enabled=false" in args
    assert "--ignore-user-config" in args and "--ignore-rules" in args
    assert "--ephemeral" in args and "--json" in args
    assert not any("dangerously-bypass" in value for value in args)
    assert replace(HexaShellConfig(), source_root=tmp_path).to_dict()["source_root"] == str(
        tmp_path
    )


@pytest.mark.parametrize("write_report", [True, False])
def test_native_evaluator_owns_setup_and_report(env, tmp_path, monkeypatch, write_report):
    import robouse_rsi.execution.code.shell.controller as runtime

    monkeypatch.setattr(runtime, "CodexShellSession", ScriptedSession)
    monkeypatch.setattr(runtime, "check_installation", lambda config: "fixture")
    env.success = [True]
    env.env_seeds = [0]
    env.is_episode_end = lambda: env.take_action_cnt[0] >= env.step_lim or not env.success[0]
    env.eval_one_episode = lambda: None
    original = env.eval_one_episode
    registrations = []
    env.run_reward = lambda: registrations.append("reward")
    env.get_score = lambda: registrations.append("score")
    env.reward_manager.get_score = lambda: [25.0]
    env.save_dir = tmp_path / "native"
    env.save_dir.mkdir()

    def evaluate():
        env.run_reward()
        env.get_score()
        registrations.append("support_arm_setup")
        env.eval_one_episode()
        if write_report:
            (env.save_dir / "_result.json").write_text(
                json.dumps(
                    {
                        "details": {"0": {"layout_id": 0, "success": False, "score": 0.25}},
                    }
                )
            )

    env.run_eval = evaluate
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"source_root": str(SOURCE), "max_wall_seconds": 10}))
    if write_report:
        result = runtime.run_native(env, config, tmp_path / "run", task="fold_clothes")
        assert result["scored"] and result["native_score"] == 25
        assert result["benchmark"]["metrics"]["episode_score"] == 0.25
        assert (
            result["native_report_sha256"]
            == hashlib.sha256((env.save_dir / "_result.json").read_bytes()).hexdigest()
        )
    else:
        with pytest.raises(FileNotFoundError):
            runtime.run_native(env, config, tmp_path / "run", task="fold_clothes")
        result = json.loads((tmp_path / "run/result.json").read_text())
        assert result["execution"]["status"] == "error"
        assert result["task"]["success"] is None
    assert env.eval_one_episode is original
    assert registrations == ["reward", "score", "support_arm_setup"]


def test_cli_preview_and_check_do_not_start_external_processes(tmp_path, monkeypatch, hexa, capsys):
    from robouse_rsi.cli.main import main

    def forbidden(*args, **kwargs):
        raise AssertionError("Preview/check cannot launch external processes")

    import robouse_rsi.runtime.launch.code_policy as shared_launcher

    monkeypatch.setattr(shared_launcher, "owned_process", forbidden)
    output = tmp_path / "unused"
    assert (
        main(
            [
                "hexashell",
                "--mode",
                "shell",
                "--variant",
                "random",
                "--seed",
                "2",
                "--layout",
                "3",
                "--dry-run",
                "--output",
                str(output),
            ]
        )
        == 0
    )
    preview = json.loads(capsys.readouterr().out)
    assert (
        preview["task"] == "fold_clothes_random" and preview["seed"] == 2 and preview["layout"] == 3
    )
    assert preview["command"][preview["command"].index("--rollout") + 1] == "hexashell"
    assert not output.exists()
    assert (
        main(
            [
                "hexashell",
                "--mode",
                "shell",
                "--task",
                "pack_objects_into_box",
                "--check",
                "--output",
                str(output),
            ]
        )
        == 0
    )
    checked = json.loads(capsys.readouterr().out)
    assert checked["completed"] and not checked["scored"] and "move" in checked["commands"]
    assert "grasp_at" not in checked["commands"]
    assert not output.exists()


def test_planner_uses_framework_live_articulation_limits(env, tmp_path, monkeypatch):
    import numpy as np

    from robouse_rsi.integrations.benchmarks.control.shell_episode import EpisodeAPI
    from robouse_rsi.robotics.motion.shell_motion import motion

    manager = env.robot_manager
    manager.num_envs = 1
    limits = np.array(
        [[[-2.0, 2.0], [-3.0, 3.0], [-4.0, 4.0], [-5.0, 5.0], [-6.0, 6.0], [-7.0, 7.0]]]
    )
    manager.robot_key = [
        SimpleNamespace(data=SimpleNamespace(joint_pos_limits=limits)) for _ in manager.robot_list
    ]
    for robot in manager.robot_list:
        robot.arm_joint_indices = list(range(6))
        robot.robot_name = robot.tag
    manager.ik_solver = {r.tag: object() for r in manager.robot_list}
    captured = []
    monkeypatch.setattr(
        motion, "plan_line", lambda *args, **kwargs: captured.append(args) or np.zeros((1, 6))
    )
    api = EpisodeAPI(env, tmp_path)
    try:
        api._plan(api.arm("left"), np.eye(4))
        np.testing.assert_array_equal(captured[0][-1], limits[0].T)
        np.testing.assert_allclose(captured[0][-2], api.arm("left").tcp_to_ee)
    finally:
        api.close()
