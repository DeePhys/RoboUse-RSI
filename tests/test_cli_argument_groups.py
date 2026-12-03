from pathlib import Path

import pytest

from robouse_rsi.cli.commands import evaluate, run, serve
from robouse_rsi.config.runtime import cli_defaults

EVALUATORS = {
    "branching": evaluate.build_branching_parser,
    "robocasa": evaluate.build_robocasa_parser,
    "targeted": evaluate.build_targeted_parser,
    "tracked": evaluate.build_tracked_parser,
}
EPISODE = [
    "--task",
    "fixture",
    "--seed",
    "3",
    "--trials",
    "2",
    "--server-url",
    "http://localhost:9000",
    "--output-dir",
    "results",
]


@pytest.mark.parametrize("mode", EVALUATORS)
def test_shared_evaluation_arguments_use_command_defaults_and_allow_cli_overrides(
    mode,
    monkeypatch,
):
    configured = cli_defaults._defaults()
    command = f"evaluate.{mode}"
    monkeypatch.setattr(
        cli_defaults,
        "_defaults",
        lambda: {**configured, command: {**configured[command], "chunk_size": 48}},
    )

    parser = EVALUATORS[mode]()
    args = parser.parse_args(EPISODE)
    assert args.chunk_size == 48
    assert args.task_name == "fixture"
    assert args.num_trials_per_task == 2
    assert args.output_dir == Path("results")

    overridden = parser.parse_args([*EPISODE, "--chunk-size", "24", "--no-flip-images"])
    assert overridden.chunk_size == 24
    assert overridden.flip_images is False

    other = "tracked" if mode != "tracked" else "branching"
    assert EVALUATORS[other]().parse_args(EPISODE).chunk_size == 32


@pytest.mark.parametrize("mode", ["robocasa", "targeted", "tracked"])
@pytest.mark.parametrize("option", [["--num-queries", "2"], ["--obj-instance-split", "B"]])
def test_sequential_evaluation_keeps_its_restrictions(mode, option):
    with pytest.raises(SystemExit) as error:
        EVALUATORS[mode]().parse_args([*EPISODE, *option])
    assert error.value.code == 2


def test_branching_retains_its_distinct_sampling_options():
    parser = evaluate.build_branching_parser()
    args = parser.parse_args(
        [*EPISODE, "--num-queries", "2", "--obj-instance-split", "B", "--branch-count", "7"]
    )
    assert args.num_queries_best_of_n == 2
    assert args.max_local_retry_queries == 7
    assert not hasattr(args, "request_future_images")


def test_service_arguments_preserve_benchmark_defaults_and_explicit_overrides():
    casa = serve.build_robocasa_parser().parse_args(["--output-dir", "results"])
    twin = serve.build_robotwin_parser().parse_args(["--output-dir", "results"])
    assert (casa.port, casa.render_size, casa.policy_family) == (8410, 512, "cosmos")
    assert (twin.port, twin.render_size, twin.policy_family) == (8480, 256, "pi05")

    for factory in [serve.build_robocasa_parser, serve.build_robotwin_parser]:
        args = factory().parse_args(
            ["--output-dir", "results", "--port", "9999", "--port-tries", "2", "--log", "rpc.jsonl"]
        )
        assert args.port == 9999 and args.port_tries == 2
        assert args.log == Path("rpc.jsonl")


def test_robotwin_defaults_keep_environment_then_cli_precedence(monkeypatch):
    configured = cli_defaults._defaults()
    monkeypatch.setattr(
        cli_defaults,
        "_defaults",
        lambda: {
            **configured,
            "serve.robotwin": {**configured["serve.robotwin"], "seed_source": "cache"},
        },
    )
    monkeypatch.delenv("ROBOTWIN_SEED_SOURCE", raising=False)
    assert (
        serve.build_robotwin_parser().parse_args(["--output-dir", "results"]).seed_source == "cache"
    )
    monkeypatch.setenv("ROBOTWIN_SEED_SOURCE", "expert")
    parser = serve.build_robotwin_parser()
    assert parser.parse_args(["--output-dir", "results"]).seed_source == "expert"
    assert (
        parser.parse_args(["--output-dir", "results", "--seed-source", "cache"]).seed_source
        == "cache"
    )


def test_robodojo_launch_defaults_are_configurable_without_loading_the_simulator(monkeypatch):
    configured = cli_defaults._defaults()
    monkeypatch.setattr(
        cli_defaults,
        "_defaults",
        lambda: {
            **configured,
            "run.robodojo": {
                **configured["run.robodojo"],
                "runtime_backend": "steppable",
                "placement_settle_steps": 7,
            },
        },
    )
    arguments = [
        "--task",
        "fixture",
        "--seed",
        "0",
        "--layout",
        "0",
        "--data-root",
        "data",
        "--results-root",
        "results",
        "--port",
        "8460",
    ]
    parser = run.build_robodojo_parser()
    args = parser.parse_args(arguments)
    assert (args.runtime_backend, args.placement_settle_steps) == ("steppable", 7)
    args = parser.parse_args(
        [*arguments, "--runtime-backend", "eval", "--placement-settle-steps", "20"]
    )
    assert (args.runtime_backend, args.placement_settle_steps) == ("eval", 20)


def test_command_defaults_do_not_expose_mutable_cached_values(monkeypatch):
    cached = {"example": {"options": ["first"]}}
    monkeypatch.setattr(cli_defaults, "_defaults", lambda: cached)
    settings = cli_defaults.command_defaults("example")
    settings["options"].append("second")
    assert cli_defaults.command_default("example", "options") == ["first"]
