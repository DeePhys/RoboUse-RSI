"""Method packages use real loaders, memory, execution and verification on CPU fixtures."""

import importlib
import json
import sys
from types import SimpleNamespace

import pytest
from test_agent_capabilities import Script, World, build

from openrsi.config.agent import validate_config
from openrsi.config.documents import load_mapping
from openrsi.core.decisions import Decision, ToolCall
from openrsi.evaluation.verification.subgoal import SubgoalVerifier
from openrsi.methods.catalog import METHODS_ROOT, available, create, describe
from openrsi.methods.example.workflow import Workflow
from openrsi.methods.registry import builtin_methods
from openrsi.orchestration.agents.policies import DecisionPolicy


def test_reference_packages_expose_settings_for_their_actual_entrypoints():
    descriptions = {method.name: method for method in available()}
    assert set(descriptions) >= {
        "roboicl",
        "roboprobe",
        "pyrualean",
        "hexashell",
        "harness_vla",
        "spotter",
        "emerge",
        "embodied_evo",
        "example",
    }
    from openrsi.config.launch import LaunchConfig
    from openrsi.config.motion_batch import load_manifest
    from openrsi.config.pyrualean import PyRUALeanConfig
    from openrsi.config.robot_cells import RobotCellsConfig
    from openrsi.config.services import parse_services

    for name in ("emerge", "embodied_evo", "harness_vla", "example"):
        config = load_mapping(descriptions[name].settings_path)
        validate_config(config)
        builtin_methods().build(config["method"], context_kind="agent")
    for name, config_class in (("pyrualean", PyRUALeanConfig), ("hexashell", RobotCellsConfig)):
        config = config_class.load(descriptions[name].settings_path)
        builtin_methods().build(config.method, context_kind="native_policy")
        assert config.policy_python.is_absolute()
    assert load_manifest(descriptions["roboprobe"].settings_path)
    launch = LaunchConfig.load(descriptions["roboicl"].settings_path)
    assert launch.command == ("icl",) and launch.options["shots"] == 1
    spotter = load_mapping(descriptions["spotter"].settings_path)
    parse_services(spotter["services"], spotter["bindings"])
    builtin_methods().build(spotter["method"], context_kind="window_supervision")


def test_create_method_loads_edited_workflow_without_registry_changes(tmp_path, monkeypatch):
    import openrsi.methods

    directory = create("local_research", root=tmp_path)
    source = directory / "workflow.py"
    source.write_text("""from openrsi.core.workflows import AgentContext

class Workflow:
    context_kind = "agent"

    def __init__(self, *, history_limit):
        self.limit = history_limit

    def run(self, context: AgentContext):
        return context.finish(f"custom_limit_{self.limit}")
""")
    monkeypatch.setattr(openrsi.methods, "__path__", [str(tmp_path), *openrsi.methods.__path__])
    importlib.invalidate_caches()
    config = load_mapping(directory / "settings.json")
    config["method"]["settings"]["history_limit"] = 3
    try:
        workflow = builtin_methods().build(config["method"], context_kind="agent")
        runner, _ = build(World(), Script([]))
        runner.workflow = workflow
        result = runner.run()
        assert result.status == "custom_limit_3"
        assert result.tool_calls == result.decisions == 0
        with pytest.raises(FileExistsError):
            create("local_research", root=tmp_path)
        assert source.read_text().startswith("from openrsi.core.workflows")
        assert (
            describe("local_research", root=tmp_path).settings_path == directory / "settings.json"
        )
    finally:
        sys.modules.pop("openrsi.methods.local_research.workflow", None)
        sys.modules.pop("openrsi.methods.local_research", None)


@pytest.mark.parametrize("name", ["../outside", "bad-name", "class", "_hidden"])
def test_create_rejects_invalid_package_names_without_writing(tmp_path, name):
    with pytest.raises(ValueError):
        create(name, root=tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("history_limit", [1, 3])
def test_example_changes_planner_context_without_discarding_memory_or_verification(history_limit):
    decisions = [
        Decision("call", (ToolCall(f"move-{index}", "robot.execute_chunk", {"count": 1}),))
        for index in range(4)
    ]
    script = Script([*decisions, Decision("finish", result={"message": "done"})])
    world = World()
    runner, _ = build(world, script)
    requests = []

    def judge(payload, **options):
        requests.append(payload)
        return {"verdict": "passed", "reason": "The measured position advanced."}

    verifier = SubgoalVerifier(SimpleNamespace(call=judge), DecisionPolicy("Inspect the action."))
    workflow = Workflow(history_limit=history_limit)
    workflow.configure_verification(verifier, max_recoveries=1)
    runner.workflow = workflow
    result = runner.run()
    assert result.status == "finish" and result.tool_calls == 4
    assert world.step == 4 and len(runner.memory.units()) == 4
    assert len(requests) == 4
    assert len(script.inputs[-1].history) == history_limit
    assert script.inputs[-1].feedback[0].call.id == "move-3"
    assert script.inputs[-1].trigger["verification"]["verified_step"] == 4
    assert len(runner.memory.context(world.get_obs())) >= 4


def test_example_stops_after_failed_verification_before_another_action():
    script = Script(
        [
            Decision("call", (ToolCall("move", "robot.execute_chunk", {"count": 1}),)),
            Decision("call", (ToolCall("must-not-run", "robot.execute_chunk", {"count": 1}),)),
        ]
    )
    world = World()
    runner, _ = build(world, script)
    verifier = SubgoalVerifier(
        SimpleNamespace(call=lambda *args, **kwargs: {"verdict": "failed", "reason": "missed"}),
        DecisionPolicy("Inspect the action."),
    )
    workflow = Workflow(history_limit=1)
    workflow.configure_verification(verifier, max_recoveries=0)
    runner.workflow = workflow
    result = runner.run()
    assert result.status == "finish" and result.tool_calls == 1
    assert world.step == 1 and len(script.inputs) == 1
    assert workflow.verifications[0]["verdict"] == "failed"


def test_example_cli_dry_run_starts_no_model_or_environment(capsys):
    from openrsi.cli.main import main

    assert (
        main(["agent", "--config", str(METHODS_ROOT / "example/settings.json"), "--dry-run"]) == 0
    )
    preview = json.loads(capsys.readouterr().out)
    assert preview["execution"] == "not_started"
    assert preview["method"]["name"] == "openrsi.methods.example.workflow:Workflow"


@pytest.mark.parametrize(
    "name",
    [
        "openrsi.methods.example.workflow:missing",
        "openrsi.methods.example.workflow:__doc__",
        "openrsi.methods.example.workflow:Workflow:invalid",
    ],
)
def test_invalid_explicit_factories_fail_before_execution(name):
    with pytest.raises(ValueError):
        builtin_methods().build({"name": name}, context_kind="agent")


def test_explicit_factory_preserves_context_and_setting_validation():
    name = "openrsi.methods.example.workflow:Workflow"
    with pytest.raises(ValueError, match="different runtime"):
        builtin_methods().build({"name": name}, context_kind="window_supervision")
    with pytest.raises(ValueError, match="history_limit"):
        builtin_methods().build(
            {"name": name, "settings": {"history_limit": 0}}, context_kind="agent"
        )


@pytest.mark.parametrize("method", ["hexashell", "pyrualean"])
def test_code_method_commands_use_their_own_settings_by_default(method, monkeypatch, capsys):
    from openrsi.cli.main import main

    runner = "robot_cells" if method == "hexashell" else "pyrualean"
    module = importlib.import_module(f"openrsi.runtime.launch.{runner}")
    selected = []

    def preview(args):
        selected.append(args.config)
        return {"completed": True}

    monkeypatch.setattr(module, "run_from_options", preview)
    assert main([method, "--dry-run"]) == 0
    assert selected == [METHODS_ROOT / method / "settings.json"]
    assert json.loads(capsys.readouterr().out)["completed"]


def test_explicit_emerge_factory_can_use_role_orchestration(tmp_path, capsys):
    from openrsi.cli.main import main

    config = load_mapping(METHODS_ROOT / "emerge/settings.json")
    config["method"]["name"] = "openrsi.methods.emerge.workflow:EmergeWorkflow"
    path = tmp_path / "custom-emerge.json"
    path.write_text(json.dumps(config))
    assert main(["agent", "--config", str(path), "--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out)["execution"] == "not_started"


def test_missing_orchestration_hooks_fail_before_services_start(tmp_path, monkeypatch):
    from openrsi.cli.main import main

    config = load_mapping(METHODS_ROOT / "emerge/settings.json")
    config["method"]["name"] = "openrsi.methods.example.workflow:Workflow"
    path = tmp_path / "invalid-method.json"
    path.write_text(json.dumps(config))

    def forbidden(*args, **kwargs):
        pytest.fail("A service was constructed before workflow capability validation")

    monkeypatch.setattr("openrsi.orchestration.assembly.agent.ServiceRuntime", forbidden)
    with pytest.raises(ValueError, match="configure_orchestration"):
        main(["agent", "--config", str(path), "--dry-run"])
