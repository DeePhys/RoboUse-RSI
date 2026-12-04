import json
from pathlib import Path

import pytest
from external_assets import asset_file

from robouse_rsi.evaluation.comparison.acceleration_cases import (
    METHODS,
    POLICY_METHODS,
    prepare_case,
)


def prepare(tmp_path, method, **overrides):
    if method == "hexashell":
        asset_file("robouse_rsi/config/robot_cells.example.json")
    elif method == "embodied_evo":
        asset_file("robouse_rsi/config/embodied_evo.example.json")
        asset_file("robouse_rsi/config/embodied_evo.robodojo.example.json")
    settings = {
        "mode": "accelerated",
        "directory": tmp_path / method,
        "task": "stack_bowls",
        "seed": 0,
        "layout": 0,
        "max_steps": 60,
        "socket_path": "/tmp/test-kit.sock",
        "worker_id": 1,
        "machine": {"port_base": 19300},
    }
    settings.update(overrides)
    return prepare_case(method, **settings)


def read(result, name):
    return json.loads(
        next(Path(p).read_text() for p in result["config_paths"] if p.endswith("/" + name))
    )


def test_eight_methods_keep_distinct_native_algorithms(tmp_path):
    results = {method: prepare(tmp_path, method) for method in METHODS}
    assert len(results) == 8
    assert {m: r["recipe"]["options"]["rollout"] for m, r in results.items()} == {
        "roboicl": "icl",
        "spotter": "supervised",
        "rpent": "agent",
        "roboprobe": "motion_eef",
        "hexashell": "robot_cells",
        "pyrualean": "pyrualean",
        "emerge": "agent",
        "embodied_evo": "agent",
    }
    for method in ("rpent", "emerge", "embodied_evo"):
        config = read(results[method], "agent.json")
        assert config["method"]["name"] == ("agent" if method == "rpent" else method)
        assert config["max_policy_steps"] == 60
    for method, result in results.items():
        assert result["requires_policy"] == (method in POLICY_METHODS)
        assert result["recipe"]["options"]["max_steps"] == 60
        assert result["recipe"]["options"]["task"] == "stack_bowls"
        assert "--max-steps" in result["command"]


def test_comparison_arms_preserve_model_and_rng(tmp_path):
    for method in ("rpent", "emerge", "pyrualean"):
        arms = [
            prepare(tmp_path, method, mode=mode, directory=tmp_path / mode / method)
            for mode in ("baseline", "accelerated")
        ]
        name = "cells.json" if method == "pyrualean" else "agent.json"
        policies = [read(result, name)["services"]["policy"] for result in arms]
        assert (
            policies[0]
            == policies[1]
            == {
                "adapter": "roboscope_policy",
                "settings": {
                    "socket_path": "/tmp/test-kit.sock",
                    "seed": 0,
                    "task": "stack_bowls",
                    "timeout": 900,
                },
            }
        )
        assert arms[0]["results_root"] != arms[1]["results_root"]
    left, right = [prepare(tmp_path, "rpent", directory=tmp_path / x) for x in ("left", "right")]
    assert (
        read(left, "agent.json")["experience"]["root"]
        != read(right, "agent.json")["experience"]["root"]
    )


def test_emerge_retries_stalled_attempt_without_extending_total_call_budget(tmp_path):
    for mode in ("baseline", "accelerated"):
        result = prepare(tmp_path, "emerge", mode=mode, directory=tmp_path / mode)
        config = read(result, "agent.json")
        for binding in config["bindings"].values():
            if binding.get("service") == "model":
                assert binding["profile"] == {
                    "effort": "medium",
                    "timeout": 360,
                    "attempt_timeout": 180,
                    "timeout_retries": 1,
                }


def test_evo_arms_use_native_playground_instructions_and_separate_knowledge(tmp_path):
    from robouse_rsi.execution.code.configuration import code_session_options

    configs = [
        read(prepare(tmp_path, "embodied_evo", mode=mode, directory=tmp_path / mode), "agent.json")
        for mode in ("baseline", "accelerated")
    ]
    for config in configs:
        assert config["services"]["environment"]["adapter"] == "attached_benchmark"
        assert code_session_options(config["code_session"])["allow_reset"] is True
        instructions = config["agent"]["policy"]["instructions"]
        assert "reset is unavailable" not in instructions
        assert "native dual-arm action" in instructions
        assert "same rigid scene" in instructions
    assert configs[0]["agent"]["policy"] == configs[1]["agent"]["policy"]
    for key in ("knowledge_root", "frozen_root"):
        assert configs[0]["code_session"][key] != configs[1]["code_session"][key]


def test_worker_services_have_disjoint_ports_and_use_native_transport(tmp_path):
    first = prepare(tmp_path, "spotter", worker_id=0)
    second = prepare(tmp_path, "roboicl", worker_id=1)
    assert first["services"][0]["port"] == 19300
    assert second["services"][0]["port"] == 19310
    assert "robouse_rsi.cli.entrypoints.roboscope_bridge" in first["services"][0]["command"]
    assert read(second, "icl-policy.json")["model"] == "icl"
    assert "ASTRA_DEMO_MANIFEST" in second["unset_env"]


def test_cells_configs_are_accepted_by_native_config_parsers(tmp_path):
    from robouse_rsi.config.execution.policies.pyrualean import PyRUALeanConfig
    from robouse_rsi.config.execution.policies.robot_cells import RobotCellsConfig

    for method, parser in (("hexashell", RobotCellsConfig), ("pyrualean", PyRUALeanConfig)):
        result = prepare(tmp_path, method)
        path = next(p for p in result["config_paths"] if p.endswith("cells.json"))
        config = parser.load(path)
        assert config.model_transport == "codex"
        assert config.policy_python.is_absolute()


def test_agent_and_icl_configs_pass_native_validation(tmp_path):
    from robouse_rsi.config.execution.policies.action_dialogue import load_config
    from robouse_rsi.config.orchestration.agent import validate_config

    for method in ("rpent", "emerge", "embodied_evo"):
        validate_config(read(prepare(tmp_path, method), "agent.json"))
    result = prepare(tmp_path, "roboicl", machine={"codex_binary": "/opt/codex"})
    load_config(result["env"]["ASTRA_HARNESS_CONFIG"])
    assert result["env"]["ROBOUSE_RSI_CODEX_BIN"] == "/opt/codex"
    assert Path(result["env"]["ASTRA_LOG_DIR"]).is_relative_to(result["results_root"])


def test_no_existing_output_is_overwritten(tmp_path):
    prepare(tmp_path, "emerge")
    with pytest.raises(FileExistsError):
        prepare(tmp_path, "emerge")
    sentinel = tmp_path / "sentinel"
    sentinel.write_text("keep")
    with pytest.raises(FileExistsError):
        prepare(tmp_path, "rpent", directory=sentinel)
    assert sentinel.read_text() == "keep"


def test_venv_interpreter_symlinks_are_preserved(tmp_path):
    target = tmp_path / "base-python"
    target.write_text("placeholder")
    executable = tmp_path / "venv/bin/python"
    executable.parent.mkdir(parents=True)
    executable.symlink_to(target)
    result = prepare(
        tmp_path,
        "roboicl",
        machine={"sim_python": str(executable), "policy_python": str(executable)},
    )
    assert result["command"][0] == str(executable)
    assert result["services"][0]["command"][0] == str(executable)


@pytest.mark.parametrize(
    "overrides",
    [
        {"max_steps": 0},
        {"seed": True},
        {"task": "../secret"},
        {"mode": "native"},
        {"worker_id": 9999},
        {"socket_path": ""},
        {"machine": {"sam3_device": "cpu"}},
    ],
)
def test_invalid_cases_fail_before_writing(tmp_path, overrides):
    with pytest.raises(ValueError):
        prepare(tmp_path, "rpent", **overrides)
    assert not (tmp_path / "rpent").exists()
