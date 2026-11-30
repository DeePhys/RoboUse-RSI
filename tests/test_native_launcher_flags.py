"""Launch recipes must parse with IsaacLab's public underscore-only options."""

import argparse

import pytest

from robouse_rsi.config.launch import LaunchConfig
from robouse_rsi.runtime.hosts.kit_args import disable_hang_dialog, normalize_native_arguments


def test_recipe_native_flags_and_watchdog(tmp_path):
    recipe = tmp_path / "recipe.yaml"
    recipe.write_text(
        "command: [serve, robodojo]\noptions:\n"
        "  enable_cameras: true\n"
        "  kit_args: --enable isaacsim.sensors.camera\n"
    )
    parser = argparse.ArgumentParser()
    parser.add_argument("--enable_cameras", action="store_true")
    parser.add_argument("--kit_args", default="")
    arguments = LaunchConfig.load(recipe).command_arguments()[2:]
    args = parser.parse_args(disable_hang_dialog(normalize_native_arguments(arguments, parser)))
    assert args.enable_cameras
    assert "--enable isaacsim.sensors.camera" in args.kit_args
    assert "--/app/hangDetector/enabled=false" in args.kit_args


def test_explicit_native_values_and_registered_aliases_are_preserved():
    parser = argparse.ArgumentParser()
    parser.add_argument("--kit_args")
    parser.add_argument("--some_value")
    parser.add_argument("--some-value")
    value = "--/app/hangDetector/enabled=true"
    arguments = ["--kit-args=" + value, "--some-value", "a_b", "--some_value", "c-d"]
    normalized = normalize_native_arguments(arguments, parser)
    assert normalized == ["--kit_args=" + value, *arguments[1:]]
    assert disable_hang_dialog(normalized) == normalized


@pytest.mark.parametrize("budget", [None, 500])
def test_icl_robot_budget_reaches_simulator_only(tmp_path, budget):
    from robouse_rsi.cli.run_commands import build_icl_parser
    from robouse_rsi.runtime.launch.icl import _launch_commands

    arguments = ["pack_objects_into_box", "--shots", "1"]
    if budget is not None:
        arguments += ["--max-steps", str(budget)]
    args = build_icl_parser().parse_args(arguments)
    server, client = _launch_commands(
        args,
        policy_python="policy-python",
        sim_python="sim-python",
        port=19141,
        task=args.task,
        data_root=tmp_path,
        results_root=tmp_path,
        effort="high",
    )
    assert "--max-steps" not in server
    if budget is None:
        assert "--max-steps" not in client
    else:
        assert client[client.index("--max-steps") + 1] == str(budget)


@pytest.mark.parametrize("budget", ["0", "-1"])
def test_icl_rejects_nonpositive_robot_budget_before_startup(budget):
    from robouse_rsi.cli.run_commands import build_icl_parser
    from robouse_rsi.runtime.launch.icl import run_from_options

    args = build_icl_parser().parse_args(
        ["pack_objects_into_box", "--shots", "1", "--max-steps", budget]
    )
    with pytest.raises(ValueError, match="max-steps must be positive"):
        run_from_options(args)
