"""Native host, executed budgets and failure isolation for migrated RoboProbe."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from openrsi.core.roboprobe import Action, ActionChunk, CapabilityFailure, InfrastructureFailure
from openrsi.integrations.benchmarks.roboprobe.adapter import _observation
from openrsi.runtime.roboprobe import joint


class FakeEnvironment:
    def __init__(self, limit=2):
        self.step_lim = limit
        self.take_action_cnt = [0]
        self.success = [True]
        self.actions = []
        self.env_seeds = [7]
        self.task_name = "unit"
        self.reads = 0
        self.model_client = object()

    def get_obs(self):
        self.reads += 1
        return {
            "vision": {"cam_head": {"color": np.full((4, 4, 3), [255, 0, 0], dtype=np.uint8)}},
            "state": {
                "left_arm_joint_state": np.zeros(6),
                "left_ee_joint_state": np.zeros(1),
                "right_arm_joint_state": np.zeros(6),
                "right_ee_joint_state": np.zeros(1),
            },
            "instruction": "pick the block",
            "env_idx": 0,
            "score": "private",
        }

    def take_action(self, action):
        assert not self.is_episode_end(), "action after official termination"
        self.actions.append(action)
        self.take_action_cnt[0] += 1

    def is_episode_end(self):
        return not self.success[0] or self.take_action_cnt[0] >= self.step_lim


class FakePolicy:
    calls = 1
    hindsight = None

    def __init__(self, error=None, stop=False):
        self.error = error
        self.stop = stop
        self.confirmed = []

    def prepare(self, observation):
        self.observation = observation

    def audit_config(self):
        return {"scene": {"init_seed": 7}}

    def transcript(self):
        return []

    def act(self, observation):
        if self.error is not None:
            raise self.error
        meta = {"request_stop": True, "stop_reason": "give_up"} if self.stop else {}
        return ActionChunk([Action(observation.state, meta=meta) for _ in range(4)])

    def confirm_executed(self, played):
        self.confirmed.append(played)


@pytest.fixture
def episode(monkeypatch, tmp_path):
    monkeypatch.setenv("L3_INSPECT_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("L3_INSPECT_TRACE_DIR", str(tmp_path))
    monkeypatch.setenv("ROBODOJO_RUN_ID", "unit")
    monkeypatch.setenv("XPL_LIVE_FRAMES", "0")
    monkeypatch.delenv("L3_INSPECT_ENV_STEP_LIMIT", raising=False)
    monkeypatch.delenv("L3_INSPECT_EMBODIMENT_PROBE", raising=False)
    labels = tuple(f"joint-{i}" for i in range(14))
    monkeypatch.setattr(joint, "_action_spec", lambda env: SimpleNamespace(labels=labels))
    return tmp_path / "unit/layout-7/l3_inspect_transcript.json"


def run(env, policy):
    joint.eval_one_episode(env, None, policy_factory=lambda **kwargs: policy)


def test_loop_records_actual_prefix_and_observes_every_executed_waypoint(episode):
    env, policy = FakeEnvironment(limit=2), FakePolicy()
    run(env, policy)
    assert len(env.actions) == 2
    assert env.reads == 3
    assert policy.confirmed == [2]
    result = json.loads(episode.read_text())
    execution = result["turns"][0]["execution"]
    assert execution["executed_waypoints"] == 2
    assert execution["env_step_end"] == 2
    assert execution["episode_end_mid_chunk"]


def test_runtime_override_respects_host_action_cap(monkeypatch, episode):
    env = FakeEnvironment(limit=2)
    env._openrsi_step_limit = 2
    monkeypatch.setenv("L3_INSPECT_ENV_STEP_LIMIT", "100")
    run(env, FakePolicy())
    assert env.step_lim == 2 and len(env.actions) == 2


def test_live_transcript_leaves_official_outcome_unknown(monkeypatch, episode):
    snapshots = []
    write_transcript = joint._write_transcript

    def record(*args, **kwargs):
        write_transcript(*args, **kwargs)
        snapshots.append(json.loads(episode.read_text()))

    monkeypatch.setattr(joint, "_write_transcript", record)
    run(FakeEnvironment(limit=99), FakePolicy(stop=True))

    assert snapshots[0]["in_progress"] is True
    assert snapshots[0]["official_success"] == [None]
    assert snapshots[-1]["in_progress"] is False
    assert snapshots[-1]["official_success"] == [False]


@pytest.mark.parametrize("error", [None, CapabilityFailure("bad tool")])
def test_policy_stop_and_capability_failure_mark_incomplete_episode_failed(episode, error):
    env = FakeEnvironment(limit=99)
    run(env, FakePolicy(error, stop=True))
    assert env.success == [False]
    assert json.loads(episode.read_text())["official_success"] == [False]


def test_stopping_policy_cannot_override_native_final_success():
    class RewardCompleteEnvironment(FakeEnvironment):
        def is_episode_end(self):
            if not self.success[0]:
                # RoboDojo makes its final reward check when the active flag drops.
                self.success[0] = True
                return True
            return False

    env = RewardCompleteEnvironment(limit=99)
    joint._mark_incomplete_episode_failed(env)
    assert env.success == [True]


def test_provider_failure_escapes_layout_loop_without_becoming_task_failure(episode):
    env = FakeEnvironment(limit=99)
    with pytest.raises(InfrastructureFailure, match="503"):
        run(env, FakePolicy(InfrastructureFailure("HTTP 503")))
    assert env.success == [True]
    assert not issubclass(InfrastructureFailure, Exception)
    assert json.loads(episode.read_text())["failure_kind"] == "infrastructure"
    assert json.loads(episode.read_text())["official_success"] == [None]


def test_unexpected_failures_are_redacted(monkeypatch, episode):
    monkeypatch.setenv("OPENAI_API_KEY", "private-test-credential")
    with pytest.raises(InfrastructureFailure) as exc:
        run(FakeEnvironment(), FakePolicy(RuntimeError("private-test-credential")))
    assert "private-test-credential" not in str(exc.value)
    assert "private-test-credential" not in episode.read_text()


def test_finalize_error_preserves_original_provider_failure(monkeypatch, episode):
    def fail(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(joint, "_write_transcript", fail)
    with pytest.raises(InfrastructureFailure, match="503"):
        run(FakeEnvironment(), FakePolicy(InfrastructureFailure("HTTP 503")))


def test_public_observation_keeps_rgb_and_excludes_score():
    observation = _observation(FakeEnvironment(), policy_step=3)
    assert observation.images["cam_head"][0, 0].tolist() == [255, 0, 0]
    assert observation.extra["layout_id"] == 7
    assert observation.remaining_steps == 2
    assert observation.step == 3
    assert "score" not in observation.extra


@pytest.mark.parametrize("name", ["roboprobe_joint", "roboprobe_eef"])
def test_host_binds_selected_episode_without_policy_server(monkeypatch, name):
    from openrsi.runtime.roboprobe import eef
    from openrsi.runtime.roboprobe.host import bind_rollout

    module = joint if name.endswith("joint") else eef
    calls = []
    monkeypatch.setattr(module, "eval_one_episode", lambda env, client: calls.append((env, client)))
    environment = FakeEnvironment()
    bind_rollout(environment, name)
    environment.eval_one_episode()
    assert calls == [(environment, environment.model_client)]


@pytest.mark.parametrize("value", [None, "", "  "])
def test_native_host_keeps_reference_eval_image_history_defaults(tmp_path, value):
    from openrsi.runtime.roboprobe.host import prepare_environment_paths

    env = {} if value is None else {
        "L3_INSPECT_KEEP_ALL_IMAGES": value, "L3_INSPECT_IMAGE_HORIZON": value,
    }
    prepare_environment_paths(tmp_path, tmp_path / "runs", env)
    assert env["L3_INSPECT_KEEP_ALL_IMAGES"] == "0"
    assert env["L3_INSPECT_IMAGE_HORIZON"] == "2"
    assert env["L3_INSPECT_REASONING_EFFORT"] == "medium"
    assert env["L3_INSPECT_HARD_TIMEOUT_S"] == "90"
    assert "L3_INSPECT_MAX_LLM_CALLS" not in env
    assert "L3_INSPECT_ENV_STEP_LIMIT" not in env


def test_reference_defaults_preserve_explicit_experiment_overrides():
    from openrsi.runtime.roboprobe.host import apply_reference_defaults

    env = {
        "L3_INSPECT_KEEP_ALL_IMAGES": "1", "L3_INSPECT_IMAGE_HORIZON": "5",
        "L3_INSPECT_MAX_LLM_CALLS": "23", "L3_INSPECT_ENV_STEP_LIMIT": "50",
        "L3_INSPECT_REASONING_EFFORT": "high", "L3_INSPECT_HARD_TIMEOUT_S": "0",
    }
    assert apply_reference_defaults(dict(env)) == env


def test_reference_deadline_keeps_kimi_profile():
    from openrsi.runtime.roboprobe.host import apply_reference_defaults

    env = apply_reference_defaults({"L3_INSPECT_PLANNER": "kimi"})
    assert env["L3_INSPECT_REASONING_EFFORT"] == "high"
    assert env["L3_INSPECT_HARD_TIMEOUT_S"] == "240"


def test_cli_accepts_rollout_and_rejects_unsupported_backend_before_importing_simulator():
    from openrsi.cli.run_commands import build_robodojo_parser
    from openrsi.runtime.hosts.robodojo import run_from_options

    args = build_robodojo_parser().parse_args([
        "--task", "align_blocks", "--seed", "0", "--layout", "0",
        "--data-root", "data", "--results-root", "runs", "--port", "19000",
        "--rollout", "roboprobe_eef", "--runtime-backend", "steppable",
    ])
    with pytest.raises(ValueError, match="runtime-backend eval"):
        run_from_options(args)


def test_eef_planner_uses_live_robot_and_isolates_mount_pose():
    from openrsi.integrations.benchmarks.roboprobe.planner import _planner

    robot = SimpleNamespace(robot_name="x5", entity_origin_pose=[1, 2, 3])
    def plan(current, target, real_robot_pose):
        real_robot_pose[0] = 99
        return current, target

    manager = SimpleNamespace(
        get_robot_by_arm_name=lambda name: robot,
        get_joint=lambda robot, env_idx_list: {0: [0] * 6},
        planner={"x5": SimpleNamespace(plan_path=plan)},
    )
    result = _planner(SimpleNamespace(robot_manager=manager))(arm="left", target_pose=[1] * 7)
    assert result == ([0] * 6, [1] * 7)
    assert robot.entity_origin_pose == [1, 2, 3]


def test_native_host_uses_noop_port_zero_and_keeps_official_result(monkeypatch, tmp_path):
    from openrsi.integrations.benchmarks import loading
    from openrsi.runtime.hosts import robodojo

    class Config(dict):
        def __getattr__(self, name):
            return self[name]

        def __setattr__(self, name, value):
            self[name] = value

    def create(value):
        return Config({k: create(v) for k, v in value.items()}) if isinstance(value, dict) else value

    def update(config, key, value, **kwargs):
        *parents, name = key.split(".")
        for parent in parents:
            config = config.setdefault(parent, Config())
        config[name] = value

    def yaml(path):
        if Path(path).name == "arx_x5.yml":
            return {"config": {k: k for k in ("sim", "scene", "camera", "robot")},
                    "observation": {"collect_freq": 25}}
        return {"scene": {}, "seed": [0]} if Path(path).name == "sim.yml" else {}

    application_closes = []
    def close(exit_code=0):
        application_closes.append(exit_code)

    native_module = SimpleNamespace(WsModelClient=None)
    monkeypatch.setitem(sys.modules, "isaaclab.app", SimpleNamespace(
        AppLauncher=lambda args: SimpleNamespace(app=SimpleNamespace(close=close))))
    monkeypatch.setitem(sys.modules, "omegaconf", SimpleNamespace(
        OmegaConf=SimpleNamespace(create=create, update=update)))
    monkeypatch.setitem(sys.modules, "env.global_configs", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "src.eval_client.eval_env", native_module)
    monkeypatch.setitem(sys.modules, "utils.load_file", SimpleNamespace(load_yaml=yaml))
    monkeypatch.setitem(sys.modules, "utils.pipeline_utils", SimpleNamespace(
        process_config=lambda config, **kwargs: (config, None),
        process_randomization=lambda config: config))
    monkeypatch.setitem(sys.modules, "task.RoboDojo.task_registry", SimpleNamespace(
        task_config_path=lambda root, task: root / f"{task}.yml"))
    monkeypatch.setattr(robodojo, "configure_imports", lambda role: None)
    benchmark = tmp_path / "benchmark"
    monkeypatch.setattr(robodojo, "ROBODOJO", benchmark)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ROBODOJO_ROOT", "/stale/benchmark")
    monkeypatch.setenv("L3_INSPECT_TRACE_DIR", "traces")
    monkeypatch.setenv("L3_INSPECT_ICL_ROOT", "demonstrations")
    monkeypatch.setenv("L3_INSPECT_ICL_TEXT_ROOT", "text-demonstrations")
    monkeypatch.setenv("L3_INSPECT_PRIOR_TRANSCRIPT", "prior.json")
    for key in ("PATH", "OPENRSI_DATA_ROOT", "OPENRSI_RESULTS_ROOT", "ROBODOJO_RUN_ID"):
        monkeypatch.setenv(key, "test" if key != "PATH" else "")
    layout = tmp_path / "data/Assets/Eval_Layout/RoboDojo/arx_x5/0/align_blocks_7.json"
    layout.parent.mkdir(parents=True)
    layout.write_text("{}")
    captured = {}

    class NativeEnvironment:
        step_lim = 100
        seed_manager = SimpleNamespace()
        def __init__(self, config):
            self.config = config
            self.model_client = native_module.WsModelClient("http://127.0.0.1:0")

        def reset(self, **options):
            self.model_client.call(func_name="reset")
            captured["reset"] = options

        def run_eval(self):
            self.eval_one_episode()
            # Only the native evaluator emits the score, after the policy returns.
            path = tmp_path / "results/eval_result/RoboDojo/align_blocks/roboprobe_joint/_result.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({"score": 75, "details": [{"score": 0.75}]}))
            captured["result"] = path

        def close(self):
            captured["closed"] = True

    def construct(name, config, **kwargs):
        assert name == "robodojo"
        captured["environment"] = NativeEnvironment(config)
        return captured["environment"]

    monkeypatch.setattr(loading, "create_environment", construct)
    monkeypatch.setattr(joint, "eval_one_episode", lambda env, client: captured.update(
        invoked=(env, client), limit=env.step_lim))
    args = SimpleNamespace(
        rollout="roboprobe_joint", runtime_backend="eval", task="align_blocks", seed=0,
        layout=7, data_root=tmp_path / "data", results_root=tmp_path / "results", port=0,
        host="127.0.0.1", policy_name="roboprobe_joint", capture_only=False, max_steps=2,
    )
    assert robodojo.run_from_options(args) == 0
    env = captured["environment"]
    assert captured["invoked"] == (env, env.model_client)
    assert captured["limit"] == 2
    assert captured["reset"] == {"seed": [7]}
    assert env.config.eval_cfg.additional_info == "action_type=joint"
    assert env.config.deploy_cfg.port == 0
    assert json.loads(captured["result"].read_text())["details"] == [{"score": 0.75}]
    assert captured["closed"] and application_closes == [0]
    import os

    assert os.environ["ROBODOJO_ROOT"] == str(benchmark)
    assert os.environ["L3_INSPECT_ICL_ROOT"] == str(tmp_path / "demonstrations")
    assert os.environ["L3_INSPECT_TRACE_DIR"] == str(tmp_path / "traces")
    assert os.environ["L3_INSPECT_ICL_TEXT_ROOT"] == str(tmp_path / "text-demonstrations")
    assert os.environ["L3_INSPECT_PRIOR_TRANSCRIPT"] == str(tmp_path / "prior.json")
