"""Optional components and local algorithms reach real runtime interfaces."""

import importlib
import json
import sys
from pathlib import Path

import pytest
from external_assets import asset_file

from robouse_rsi.config.documents import load_mapping
from robouse_rsi.config.method import load_method, prepare_method
from robouse_rsi.context.selection.factory import build_selector
from robouse_rsi.methods.catalog import METHODS_ROOT, available, create
from robouse_rsi.runtime.launch.method import run_method, validate_prepared


def write(path, value):
    path.write_text(json.dumps(value))
    return path


@pytest.mark.parametrize("method", [item.name for item in available()])
def test_shared_entrypoint_validates_all_methods_without_dispatch(method):
    def forbidden(args):
        pytest.fail(f"Dry run dispatched {args}")

    preview = run_method(METHODS_ROOT / method / "settings.yaml", forbidden, dry_run=True)
    assert preview["execution"] == "not_started"
    assert preview["config"]


def test_inheritance_overrides_and_removes_components(tmp_path):
    parent = load_method(asset_file("robouse_rsi/methods/example/settings.yaml"))
    parent["extends"] = str(METHODS_ROOT / "template.yaml")
    parent["runtime"]["config_file"] = str(asset_file("robouse_rsi/methods/example/runtime.yaml"))
    write(tmp_path / "base.json", parent)
    path = write(
        tmp_path / "child.json",
        {
            "extends": "base.json",
            "components": {
                "workflow": {"factory": "robouse_rsi.orchestration.workflows.agent:AgentWorkflow"},
                "memory": {"settings": {"count": 2}},
                "verification": None,
            },
        },
    )
    prepared = prepare_method(path)
    assert prepared.config["memory"]["selector"]["settings"] == {"count": 2}
    assert "verification" not in prepared.config
    validate_prepared(prepared, tmp_path / "native.json")


def test_cyclic_or_unknown_components_fail_before_launch(tmp_path):
    a = write(tmp_path / "a.json", {"extends": "b.json"})
    write(tmp_path / "b.json", {"extends": "a.json"})
    with pytest.raises(ValueError, match="cycle"):
        load_method(a)
    write(a, {"schema_version": 1, "components": {"memroy": {}}})
    with pytest.raises(ValueError, match="Unknown method component"):
        load_method(a)


def test_clone_roboicl_can_override_anchor_without_touching_core(tmp_path, monkeypatch):
    from test_trajectory_memory import interaction

    import robouse_rsi.methods
    from robouse_rsi.context.memory.definition.unit import UnitView
    from robouse_rsi.context.memory.episode import InteractionMemory

    directory = create("my_anchors", source="robo_icl", root=tmp_path)
    (
        directory / "selection.py"
    ).write_text("""from robouse_rsi.methods.my_anchors.memory import AnchoredTrajectoryView

class EarlyAnchors(AnchoredTrajectoryView):
    def schedule(self, maximum=None):
        return (0, 6)
""")
    monkeypatch.setattr(
        robouse_rsi.methods, "__path__", [str(tmp_path), *robouse_rsi.methods.__path__]
    )
    importlib.invalidate_caches()
    recipe = load_mapping(directory / "components.yaml")
    recipe["components"]["history"]["memory"]["factory"] = (
        "robouse_rsi.methods.my_anchors.selection:EarlyAnchors"
    )
    write(directory / "components.yaml", recipe)
    try:
        prepared = prepare_method(directory / "settings.yaml")
        spec = json.loads(prepared.config["options"]["memory_selector"])
        selector = build_selector({"selector": spec, "maximum": 30})
        assert selector.anchors == (0, 6)
        memory = InteractionMemory(30, selection=selector)
        for step in range(0, 30, 5):
            memory.append(interaction(step, step + 5))
        view = memory.live.context_view(30)
        selected = [entry.unit.start for entry in view.entries if isinstance(entry, UnitView)]
        assert selected == [0, 5, 25]
        assert len(memory.units()) == 6
        assert selector.__class__.__module__.startswith("robouse_rsi.methods.my_anchors")
    finally:
        for name in tuple(sys.modules):
            if name.startswith("robouse_rsi.methods.my_anchors"):
                sys.modules.pop(name)


def test_icl_rejects_selector_missing_replay_hooks(tmp_path):
    recipe = load_method(METHODS_ROOT / "robo_icl/settings.yaml")
    recipe["extends"] = str(METHODS_ROOT / "template.yaml")
    recipe["runtime"]["config_file"] = str(METHODS_ROOT / "robo_icl/runtime.yaml")
    recipe["components"]["memory"] = {
        "factory": "robouse_rsi.context.selection.recent:RecentInteractionView",
        "settings": {"count": 2},
    }
    with pytest.raises(ValueError, match="Trajectory selector"):
        prepare_method(write(tmp_path / "settings.yaml", recipe))


def test_custom_selector_is_constructed_only_for_execution(tmp_path, monkeypatch):
    from robouse_rsi.config.agent import validate_config
    from robouse_rsi.context.selection.trajectory import FullTrajectoryView
    from robouse_rsi.methods.robo_icl import memory

    calls = []

    def custom_selector():
        calls.append("construct")
        return FullTrajectoryView()

    monkeypatch.setattr(memory, "custom_selector", custom_selector, raising=False)
    recipe = load_method(asset_file("robouse_rsi/methods/example/settings.yaml"))
    recipe["components"]["memory"] = {"factory": memory.__name__ + ":custom_selector"}
    prepared = prepare_method(write(tmp_path / "settings.yaml", recipe))
    validate_config(prepared.config)
    assert calls == []
    assert isinstance(build_selector(prepared.config["memory"]), FullTrajectoryView)
    assert calls == ["construct"]


@pytest.mark.parametrize("explore", [False, True])
@pytest.mark.parametrize("summarize", [False, True])
def test_harness_switches_build_valid_exploration_freeze_and_test_stages(
    explore, summarize, tmp_path
):
    recipe = load_method(METHODS_ROOT / "harness_vla/settings.yaml")
    recipe["extends"] = str(METHODS_ROOT / "template.yaml")
    recipe["runtime"]["config_file"] = str(METHODS_ROOT / "harness_vla/runtime.yaml")
    recipe["components"]["learning"]["settings"].update(
        explore_before_execute=explore, summarize_experience=summarize
    )
    prepared = prepare_method(write(tmp_path / "settings.yaml", recipe))
    validate_prepared(prepared, tmp_path / "native.json")
    if not explore and not summarize:
        assert prepared.kind == "agent"
        return
    assert prepared.kind == "campaign"
    stages = prepared.config["stages"]
    assert stages[0]["config"]["method"]["settings"]["reflect"] is summarize
    assert stages[0]["config"]["method"]["settings"]["attempts"] == (3 if explore else 1)
    assert stages[0]["knowledge"]["access"] == "write"
    if explore:
        assert stages[1] == {"name": "freeze", "freeze": "experience"}
        assert stages[2]["knowledge"]["access"] == "read"
        assert stages[2]["config"]["experience"]["mode"] == "evaluate"
    else:
        assert len(stages) == 1


def test_prepared_file_exists_for_entire_native_dispatch(tmp_path):
    captured = []

    def dispatch(args):
        path = Path(args[args.index("--config") + 1])
        captured.append(path)
        assert path.is_file()
        config = load_mapping(path)
        assert "components" not in config
        assert config["memory"]["selector"]["settings"]["count"] == 8
        return 0

    assert run_method(asset_file("robouse_rsi/methods/example/settings.yaml"), dispatch) == 0
    assert not captured[0].exists()


def test_packaged_prompt_does_not_depend_on_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    preview = run_method(METHODS_ROOT / "harness_vla/settings.yaml", None, dry_run=True)
    assert preview["kind"] == "agent"


def test_harness_copy_and_inheritance_keep_agent_and_experience_separate(tmp_path, monkeypatch):
    import robouse_rsi.methods
    from robouse_rsi.config.agent import policy_values

    directory = create("local_harness", source="harness_vla", root=tmp_path)
    monkeypatch.setattr(
        robouse_rsi.methods, "__path__", [str(tmp_path), *robouse_rsi.methods.__path__]
    )
    prompt = directory / "prompts/controller.md"
    prompt.write_text("Inspect the scene before moving.")
    path = write(
        tmp_path / "experiment.json",
        {
            "extends": "local_harness/settings.yaml",
            "agent": {"policy": {"max_calls": 2}},
            "components": {"memory": {"experience": {"root": str(tmp_path / "knowledge")}}},
        },
    )
    run = run_method(path, None, dry_run=True)
    config = run["config"]
    assert policy_values(config["agent"]["policy"])["instructions"] == prompt.read_text()
    assert config["agent"]["policy"]["max_calls"] == 2
    assert config["agent"]["kind"] == "native_tools"
    assert config["experience"]["root"] == str(tmp_path / "knowledge")
    assert config["experience"]["mode"] == "evaluate"
    assert "experience" not in config["memory"]["selector"]
    assert config["policies"]["pi05"]["role"] == "vla"
    assert config["skills"][0]["name"] == "pi0_pick"


@pytest.mark.parametrize("field", ["agent", "experience"])
def test_agent_only_configuration_rejected_by_other_runners(tmp_path, field):
    recipe = load_method(METHODS_ROOT / "robo_probe/settings.yaml")
    if field == "agent":
        recipe["agent"] = {"policy": {"instructions": "inspect"}}
    else:
        recipe["components"]["memory"]["experience"] = {"root": "knowledge"}
    with pytest.raises(ValueError, match=f"does not expose the {field} configuration"):
        prepare_method(write(tmp_path / "method.json", recipe))


def test_emerge_rejects_sampled_context_through_the_selector_interface():
    from robouse_rsi.config.agent import validate_config

    config = prepare_method(METHODS_ROOT / "emerge_policy/settings.yaml").config
    config["memory"] = {
        "selector": {
            "factory": "robouse_rsi.methods.robo_icl.memory:AnchoredTrajectoryView",
            "settings": {"count": 3},
        }
    }
    with pytest.raises(ValueError, match="full memory"):
        validate_config(config)


def test_cloned_icl_policy_reaches_the_native_service(tmp_path, monkeypatch):
    import robouse_rsi.methods
    from robouse_rsi.cli.commands.run import build_icl_parser
    from robouse_rsi.cli.main import main
    from robouse_rsi.runtime.launch.icl import _launch_commands

    directory = create("custom_icl", source="robo_icl", root=tmp_path)
    (directory / "policy.py").write_text("""class ICLAgent:
    def __init__(self, settings):
        self.owner = __name__
        self.settings = settings
""")
    monkeypatch.setattr(
        robouse_rsi.methods, "__path__", [str(tmp_path), *robouse_rsi.methods.__path__]
    )
    importlib.invalidate_caches()
    try:
        prepared = prepare_method(directory / "settings.yaml")
        factory = prepared.config["options"]["policy_factory"]
        args = build_icl_parser().parse_args(
            [
                "general_pickup",
                "--shots",
                "0",
                "--model",
                "fixture",
                "--policy-factory",
                factory,
            ]
        )
        server, _ = _launch_commands(
            args,
            policy_python="python3",
            sim_python="python3",
            port=19001,
            task="general_pickup",
            data_root=tmp_path,
            results_root=tmp_path,
            effort="low",
        )
        served = []
        monkeypatch.setattr(
            "robouse_rsi.runtime.launch.policy.serve", lambda policy, **kw: served.append(policy)
        )
        assert main(server[4:]) == 0
        assert served[0].owner == "robouse_rsi.methods.custom_icl.policy"
        assert served[0].settings["model"] == "fixture"
    finally:
        for name in tuple(sys.modules):
            if name.startswith("robouse_rsi.methods.custom_icl"):
                sys.modules.pop(name)


def test_motion_factory_is_forwarded_to_the_simulator_only_when_selected(tmp_path, monkeypatch):
    from robouse_rsi.config.motion_batch import DEFAULT_MANIFEST, load_manifest
    from robouse_rsi.runtime.launch.motion_planning import run_batch

    factory = "robouse_rsi.methods.robo_probe.policy.eef:EefAgentPolicy"
    environments = []
    monkeypatch.setenv("ROBOUSE_RSI_MOTION_POLICY_FACTORY", "stale:Policy")
    monkeypatch.setattr(
        "robouse_rsi.runtime.launch.motion_planning.run_process",
        lambda command, **kw: environments.append(kw["env"]) or 0,
    )
    for index, selected in enumerate((factory, None)):
        assert (
            run_batch(
                load_manifest(DEFAULT_MANIFEST),
                python="python3",
                data_root=tmp_path,
                output=tmp_path / str(index),
                policy_factory=selected,
            )
            == 0
        )
    assert environments[0]["ROBOUSE_RSI_MOTION_POLICY_FACTORY"] == factory
    assert "ROBOUSE_RSI_MOTION_POLICY_FACTORY" not in environments[1]
