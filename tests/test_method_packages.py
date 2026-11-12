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
from openrsi.memory.selection.recent import RecentInteractionView
from openrsi.memory.tool_memory import ToolMemory
from openrsi.methods.catalog import METHODS_ROOT, available, create, describe
from openrsi.orchestration.agents.policies import DecisionPolicy
from openrsi.orchestration.registry import builtin_methods
from openrsi.orchestration.workflows.verified_agent import VerifiedAgentWorkflow

REFERENCE_METHODS = (
    "roboicl",
    "roboprobe",
    "pyrualean",
    "hexashell",
    "harness_vla",
    "spotter",
    "emerge",
    "embodied_evo",
    "example",
)


def test_reference_packages_expose_settings_for_their_actual_entrypoints():
    descriptions = {method.name: method for method in available()}
    assert set(descriptions) >= set(REFERENCE_METHODS)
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
    assert not (directory / "workflow.py").exists()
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
    config["method"] = {
        "name": "openrsi.methods.local_research.workflow:Workflow",
        "settings": {"history_limit": 3},
    }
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


@pytest.mark.parametrize("source", REFERENCE_METHODS)
def test_copy_preset_keeps_its_runner_and_resources_without_algorithm_code(source, tmp_path):
    from openrsi.config.pyrualean import PyRUALeanConfig
    from openrsi.config.robot_cells import RobotCellsConfig

    original = describe(source)
    directory = create("my_method", source=source, root=tmp_path)
    copied = describe("my_method", root=tmp_path)
    assert copied.command == original.command
    assert copied.config_option == original.config_option
    assert sorted(p.name for p in directory.glob("*.py")) == ["__init__.py"]
    config = load_mapping(copied.settings_path)
    assert config.get("method") == load_mapping(original.settings_path).get("method")
    if source in ("hexashell", "pyrualean"):
        loader = RobotCellsConfig if source == "hexashell" else PyRUALeanConfig
        before, after = loader.load(original.settings_path), loader.load(copied.settings_path)
        assert before.policy_python == after.policy_python
        assert before.sam3_checkpoint == after.sam3_checkpoint


def test_unknown_source_does_not_leave_a_partial_method(tmp_path):
    with pytest.raises(FileNotFoundError):
        create("my_method", source="missing_method", root=tmp_path)
    assert not list(tmp_path.iterdir())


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
    runner, _ = build(world, script, memory=ToolMemory(RecentInteractionView(history_limit)))
    requests = []

    def judge(payload, **options):
        requests.append(payload)
        return {"verdict": "passed", "reason": "The measured position advanced."}

    verifier = SubgoalVerifier(SimpleNamespace(call=judge), DecisionPolicy("Inspect the action."))
    workflow = builtin_methods().build({"name": "verified_agent"}, context_kind="agent")
    workflow.configure_verification(verifier, max_recoveries=1)
    runner.workflow = workflow
    result = runner.run()
    assert result.status == "finish" and result.tool_calls == 4
    assert world.step == 4 and len(runner.memory.units()) == 4
    assert len(requests) == 4
    assert runner.memory.selection.count == history_limit
    assert (
        len([entry for entry in script.inputs[-1].history if entry.get("kind") == "feedback"])
        == history_limit
    )
    assert script.inputs[-1].feedback[0].call.id == "move-3"
    assert script.inputs[-1].trigger["verification"]["verified_step"] == 4
    assert len(runner.memory.units()) == 4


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
    workflow = VerifiedAgentWorkflow()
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
    assert preview["method"]["name"] == "verified_agent"


@pytest.mark.parametrize(
    "name",
    [
        "openrsi.orchestration.workflows.agent:missing",
        "openrsi.orchestration.workflows.agent:__doc__",
        "openrsi.orchestration.workflows.agent:AgentWorkflow:invalid",
    ],
)
def test_invalid_explicit_factories_fail_before_execution(name):
    with pytest.raises(ValueError):
        builtin_methods().build({"name": name}, context_kind="agent")


def test_explicit_factory_preserves_context_and_setting_validation():
    name = "openrsi.orchestration.workflows.code_dialogue:CodeDialogueWorkflow"
    with pytest.raises(ValueError, match="different runtime"):
        builtin_methods().build({"name": name}, context_kind="window_supervision")
    with pytest.raises(ValueError, match="nudges"):
        builtin_methods().build(
            {"name": name, "settings": {"nudges": -1}}, context_kind="code_dialogue"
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
    config["method"]["name"] = "openrsi.orchestration.workflows.emerge:EmergeWorkflow"
    path = tmp_path / "custom-emerge.json"
    path.write_text(json.dumps(config))
    assert main(["agent", "--config", str(path), "--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out)["execution"] == "not_started"


def test_missing_orchestration_hooks_fail_before_services_start(tmp_path, monkeypatch):
    from openrsi.cli.main import main

    config = load_mapping(METHODS_ROOT / "emerge/settings.json")
    config["method"]["name"] = "verified_agent"
    path = tmp_path / "invalid-method.json"
    path.write_text(json.dumps(config))

    def forbidden(*args, **kwargs):
        pytest.fail("A service was constructed before workflow capability validation")

    monkeypatch.setattr("openrsi.orchestration.assembly.agent.ServiceRuntime", forbidden)
    with pytest.raises(ValueError, match="configure_orchestration"):
        main(["agent", "--config", str(path), "--dry-run"])


@pytest.mark.parametrize("execution", ["actions", "code"])
@pytest.mark.parametrize("verification", [True, False])
def test_configuration_composes_shared_execution_memory_and_verification(
    execution, verification, tmp_path, monkeypatch
):
    """A new recipe runs real components; only the model and physics are fixtures."""
    from test_native_methods_recording import Scene, call, finish

    from openrsi.core.services import BaseAdapter
    from openrsi.integrations.benchmarks.libero_standard import StandardLiberoCodec
    from openrsi.integrations.benchmarks.protocol import BenchmarkSession
    from openrsi.orchestration.assembly.agent import assemble
    from openrsi.runtime.services import ServiceRuntime, builtin_registry

    directory = create("composed", root=tmp_path)
    config = load_mapping(directory / "settings.json")
    config.pop("planning")
    config["memory"] = {"strategy": "recent", "count": 1}
    config["services"]["model"] = {"adapter": "fixture_model"}
    config["max_decisions"] = config["max_tool_calls"] = 8
    if not verification:
        config["method"] = {"name": "agent"}
        config.pop("verification")
    if execution == "code":
        config.pop("actions")
        config["code_session"] = {
            "phase": "playground",
            "knowledge_root": str(tmp_path / "knowledge"),
            "frozen_root": str(tmp_path / "frozen"),
        }
        tool = "python.execute"
        requests = [
            call(tool, {"code": "x = 1; step({'value': [0.1, 0, 0, 0, 0, 0, 0]})"}),
            call(tool, {"code": "x += 1; step({'value': [0.1, 0, 0, 0, 0, 0, 0]}); print(x)"}),
        ]
    else:
        tool = "robot.execute_chunk"
        requests = [call(tool, {"actions": [{"value": [0.1, 0, 0, 0, 0, 0, 0]}]})] * 2
    config["agent"]["policy"]["allowed_tools"] = [tool]
    requests.append(finish())
    (directory / "settings.json").write_text(json.dumps(config))
    config = load_mapping(directory / "settings.json")
    scene = Scene()
    monkeypatch.setattr(
        "openrsi.integrations.benchmarks.loading.load_benchmark",
        lambda *a, **k: BenchmarkSession("libero", scene, StandardLiberoCodec()),
    )
    operator_inputs, verifier_inputs = [], []

    class Model(BaseAdapter):
        operations = frozenset({"generate"})

        def call(self, operation, payload, options, context):
            if context.role == "verifier":
                verifier_inputs.append(payload)
                return {"verdict": "passed", "reason": "Fixture position advanced."}
            operator_inputs.append(json.loads(payload["prompt"].split("\n")[-1]))
            return requests.pop(0)

    registry = builtin_registry()
    registry.register("fixture_model", lambda _: Model())
    definitions, bindings = validate_config(config)
    with ServiceRuntime(definitions, bindings, registry) as services:
        environment, runner = assemble(config, services, tmp_path / "run")
        environment.reset()
        result = runner.run()
        assert result.status == "finish" and result.tool_calls == 2
        assert scene.steps == 2
        assert len(runner.memory.units()) == 2
        assert runner.memory.selection.count == 1
        assert len(verifier_inputs) == (2 if verification else 0)
        history = operator_inputs[-1]["history"]
        assert len([item for item in history if item.get("kind") == "feedback"]) == 1
        if execution == "code":
            outcome = operator_inputs[-1]["feedback"][0]["outcome"]
            assert outcome["status"] == "completed" and "2" in outcome["data"]["stdout"]
            assert len(list((tmp_path / "run/programs").glob("*.py"))) == 2
    assert sorted(p.name for p in directory.glob("*.py")) == ["__init__.py"]
