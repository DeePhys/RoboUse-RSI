"""Experiment edits reach runtime behavior without repeating interface schemas."""

import json

import jsonschema
import pytest
import yaml
from external_assets import asset_file

from robouse_rsi.config.method import load_method, prepare_method
from robouse_rsi.methods.catalog import METHODS_ROOT
from robouse_rsi.runtime.launch.method import run_method


def write(path, values):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(values, sort_keys=False))
    return path


def experiment(tmp_path, method, **values):
    return write(
        tmp_path / "experiment.yaml",
        {
            "schema_version": 2,
            "extends": str(
                asset_file("robouse_rsi/methods/example/settings.yaml")
                if method == "example"
                else METHODS_ROOT / method / "settings.yaml"
            ),
            **values,
        },
    )


def test_defaults_merge_in_order_and_keep_declaration_relative_prompts(tmp_path):
    (tmp_path / "shared").mkdir()
    (tmp_path / "shared/controller.md").write_text("Inspect before moving.")
    write(
        tmp_path / "shared/first.yaml",
        {
            "schema_version": 2,
            "agent": {"instructions_file": "controller.md", "allowed_tools": ["memory.inspect"]},
            "execution": {"max_decisions": 11, "max_policy_steps": 100},
        },
    )
    write(
        tmp_path / "shared/second.yaml",
        {"schema_version": 2, "execution": {"max_policy_steps": 60}},
    )
    path = experiment(
        tmp_path,
        "example",
        defaults=["shared/first.yaml", "shared/second.yaml"],
        execution={"max_policy_steps": 50},
    )
    config = prepare_method(path).config
    assert config["max_decisions"] == 11 and config["max_policy_steps"] == 50
    assert config["agent"]["policy"]["allowed_tools"] == ["memory.inspect"]
    assert config["agent"]["policy"]["instructions_file"] == str(tmp_path / "shared/controller.md")


def test_default_can_remove_an_inherited_hook_and_preserve_false(tmp_path):
    write(tmp_path / "plain.yaml", {"schema_version": 2, "learning": None})
    path = experiment(
        tmp_path,
        "harness_vla",
        defaults=["plain.yaml"],
        memory={"experience": {"initialize_empty": False}},
    )
    assert "learning" not in load_method(path)["components"]
    prepared = prepare_method(path)
    assert prepared.kind == "agent"
    assert prepared.config["experience"]["initialize_empty"] is False


def test_icl_preset_and_inline_options_use_the_same_policy_protocol(tmp_path):
    write(
        tmp_path / "budget.yaml",
        {"schema_version": 2, "execution": {"shots": 0, "action_horizon": 5}},
    )
    path = experiment(
        tmp_path,
        "robo_icl",
        defaults=["budget.yaml"],
        environment={"task": "general_pickup", "seed": 3, "layout": 2},
        memory={"count": 6},
        execution={"memory_capacity": 6, "action_horizon": 8},
    )
    prepared = prepare_method(path)
    assert prepared.config["arguments"] == ["general_pickup"]
    options = prepared.config["options"]
    assert (options["shots"], options["action_horizon"]) == (0, 8)
    assert (options["seed"], options["layout"], options["memory_capacity"]) == (3, 2, 6)
    assert json.loads(options["memory_selector"])["settings"]["count"] == 6
    assert "shots" not in prepared.config


def test_runner_can_be_selected_by_a_default_before_inline_policy_options(tmp_path):
    path = write(
        tmp_path / "experiment.yaml",
        {
            "schema_version": 2,
            "defaults": [str(METHODS_ROOT / "robo_icl/settings.yaml")],
            "execution": {"shots": 0},
        },
    )
    config = prepare_method(path).config
    assert config["options"]["shots"] == 0
    assert "shots" not in config


def test_agent_environment_model_and_named_selector_reach_real_components(tmp_path):
    path = experiment(
        tmp_path,
        "example",
        model="fixture-model",
        environment={"task": 3, "seed": 7, "max_steps": 100},
        memory={"name": "full", "count": None},
    )
    config = prepare_method(path).config
    assert config["services"]["model"]["settings"]["model"] == "fixture-model"
    settings = config["services"]["environment"]["settings"]
    assert settings["name"] == "libero" and settings["settings"]["task"] == 3
    assert settings["settings"]["seed"] == 7 and settings["settings"]["max_steps"] == 100
    from robouse_rsi.context.selection.factory import build_selector
    from robouse_rsi.context.selection.trajectory import FullTrajectoryView

    assert isinstance(build_selector(config["memory"]), FullTrajectoryView)


def test_runner_overrides_generate_arguments_without_shell_interpretation(tmp_path):
    path = experiment(
        tmp_path,
        "spotter",
        runner={"task": "task with spaces", "seed": 4, "headless": False},
    )
    prepared = prepare_method(path)
    assert prepared.command[prepared.command.index("--task") + 1] == "task with spaces"
    assert prepared.command[prepared.command.index("--seed") + 1] == "4"
    assert "--headless" not in prepared.command
    assert "--enable_cameras" in prepared.command


def test_shared_action_interface_still_rejects_count_type_and_range_errors():
    config = prepare_method(asset_file("robouse_rsi/methods/example/settings.yaml")).config
    schema = config["actions"]["parameters"]
    action = {"value": [0.1] * 7}
    jsonschema.validate({"actions": [action]}, schema)
    for actions in ([], [action, action], [{"value": [2]}], [{"value": ["0"]}]):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({"actions": actions}, schema)


def test_shared_primitive_interface_still_requires_valid_pose_arguments():
    config = prepare_method(METHODS_ROOT / "harness_vla/settings.yaml").config
    schema = next(
        tool["parameters"] for tool in config["service_tools"] if tool["name"] == "move_to"
    )
    jsonschema.validate({"xyz": [0.1, 0.2, 0.3], "max_steps": 50}, schema)
    for value in ({}, {"xyz": [0, 0]}, {"xyz": [0, 0, 0], "max_steps": 0}):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(value, schema)


@pytest.mark.parametrize(
    "values, message",
    [
        ({"memory": {"name": "recnet"}}, "Unknown memory"),
        ({"memory": {"name": "recent", "factory": "custom:Selector"}}, "choose name or factory"),
        ({"execution": {"settings": {"max_decisions": 5}}}, "directly"),
        ({"runner": {"name": "magic"}}, "Unknown runner"),
        ({"agent": {"policy": {"max_calls": 1}}}, "directly"),
        ({"defaults": "first.yaml"}, "list"),
        ({"components": {}}, "Unknown experiment"),
        ({"schema_version": 2.0}, "schema_version"),
    ],
)
def test_invalid_experiment_fails_before_dispatch(tmp_path, values, message):
    path = experiment(tmp_path, "example", **values)
    with pytest.raises(ValueError, match=message):
        run_method(path, lambda _: pytest.fail("invalid experiment dispatched"), dry_run=True)


def test_defaults_and_extends_share_cycle_detection(tmp_path):
    write(tmp_path / "a.yaml", {"schema_version": 2, "defaults": ["b.yaml"]})
    write(tmp_path / "b.yaml", {"schema_version": 2, "extends": "a.yaml"})
    with pytest.raises(ValueError, match="cycle"):
        load_method(tmp_path / "a.yaml")
