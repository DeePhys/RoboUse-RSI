"""Launch recipes must parse with IsaacLab's public underscore-only options."""

import argparse

from openrsi.config.launch import LaunchConfig
from openrsi.runtime.hosts.kit_args import disable_hang_dialog, normalize_native_arguments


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
