import importlib
import json
import sys
from types import SimpleNamespace

import pytest
from external_assets import asset_file
from test_agent_capabilities import Script, World, build

from robouse_rsi.config.documents import load_mapping
from robouse_rsi.config.method import load_method, prepare_method
from robouse_rsi.config.orchestration.agent import validate_config
from robouse_rsi.context.memory.tool_memory import ToolMemory
from robouse_rsi.context.selection.recent import RecentInteractionView
from robouse_rsi.core.decisions import Decision, ToolCall
from robouse_rsi.evaluation.verification.subgoal import SubgoalVerifier
from robouse_rsi.methods.catalog import METHODS_ROOT, available, create, describe
from robouse_rsi.orchestration.agents.policies import DecisionPolicy
from robouse_rsi.orchestration.registry import builtin_workflows
from robouse_rsi.orchestration.workflows.verified_agent import VerifiedAgentWorkflow

REFERENCE_METHODS = (
    "robo_icl",
    "robo_probe",
    "pyrua_lean",
    "hexa_shell",
    "harness_vla",
    "spotter",
    "emerge_policy",
    "embodied_evo",
)


@pytest.mark.parametrize("name", REFERENCE_METHODS)
def test_copy_rebinds_method_package(name, tmp_path):
    method = describe(name)
    assert method.arguments() == ["methods", "run", name]

    directory = create("local_copy", source=name, root=tmp_path)
    recipe = json.dumps(load_method(directory / "settings.yaml"))
    original = json.dumps(load_method(method.settings_path))
    assert recipe == original.replace(str(method.directory), str(directory)).replace(
        f"robouse_rsi.methods.{name}.", "robouse_rsi.methods.local_copy."
    ).replace(f"methods/{name}/", "methods/local_copy/")


def test_copied_icl_task_overrides_reach_preflight(tmp_path, monkeypatch, capsys):
    from unittest.mock import patch

    import robouse_rsi.methods
    from robouse_rsi.cli.commands.run import build_icl_parser
    from robouse_rsi.config.execution.policies.icl_protocol import load_task
    from robouse_rsi.config.runtime.launch import LaunchConfig
    from robouse_rsi.runtime.launch import icl

    directory = create("task_limit_study", source="robo_icl", root=tmp_path)
    monkeypatch.setattr(
        robouse_rsi.methods, "__path__", [str(tmp_path), *robouse_rsi.methods.__path__]
    )
    monkeypatch.delenv("ROBOUSE_RSI_PROFILE", raising=False)
    (directory / "task_overrides.yaml").write_text(
        "insert_key:\n  harness_overrides:\n    max_rotation_rad: 0.12\n"
    )
    experiment = tmp_path / "experiment.yaml"
    experiment.write_text(
        "schema_version: 3\nextends: task_limit_study/settings.yaml\nenvironment:\n  task: insert_key\n"
        "components:\n  policy:\n    execution:\n      shots: 0\n"
    )
    with patch.dict(sys.modules):
        launch = LaunchConfig.load(experiment)
    args = build_icl_parser().parse_args(
        [
            *launch.command_arguments()[1:],
            "--sim-python",
            sys.executable,
            "--policy-python",
            sys.executable,
            "--dry-run",
        ]
    )
    monkeypatch.setattr(icl, "task_name", lambda task, variant: task)
    monkeypatch.setattr(icl, "task_source", lambda *args: experiment)
    monkeypatch.setattr(icl, "configured_layout_path", lambda *args: experiment)
    monkeypatch.setattr(icl, "asset_preflight", lambda *args: {})
    monkeypatch.setattr(icl, "verify_submodules", lambda: {})
    with patch.dict(sys.modules), patch.object(icl.socket, "socket") as socket_factory:
        socket_factory.return_value.__enter__.return_value.getsockname.return_value = (
            "127.0.0.1",
            19000,
        )
        assert icl.run_from_options(args) == 0
    assert json.loads(capsys.readouterr().out)["harness"]["max_rotation_rad"] == 0.12
    assert load_task("insert_key")["harness_overrides"]["max_rotation_rad"] == 0.16


@pytest.mark.parametrize("name", ["MyMethod", "my-method", "my__method", "方法"])
def test_create_rejects_noncanonical_or_reserved_names_without_writing(name, tmp_path):
    with pytest.raises(ValueError):
        create(name, root=tmp_path)
    assert not list(tmp_path.iterdir())


def test_reference_packages_expose_settings_for_their_actual_entrypoints():
    descriptions = {method.name: method for method in available()}
    assert set(descriptions) >= set(REFERENCE_METHODS)
    from robouse_rsi.config.execution.policies.pyrualean import PyRUALeanConfig
    from robouse_rsi.config.execution.policies.robot_cells import RobotCellsConfig
    from robouse_rsi.config.runtime.launch import LaunchConfig
    from robouse_rsi.config.runtime.services import parse_services

    for name in ("emerge_policy", "embodied_evo", "harness_vla"):
        config = prepare_method(descriptions[name].settings_path).config
        validate_config(config)
        builtin_workflows().build(config["method"], context_kind="agent")
    for name, config_class in (("pyrua_lean", PyRUALeanConfig), ("hexa_shell", RobotCellsConfig)):
        config = config_class.load(descriptions[name].settings_path)
        builtin_workflows().build(config.method, context_kind="native_policy")
        assert config.policy_python.is_absolute()
    assert prepare_method(descriptions["robo_probe"].settings_path).kind == "motion"
    launch = LaunchConfig.load(descriptions["robo_icl"].settings_path)
    assert launch.command == ("icl",) and launch.options["shots"] == 1
    spotter = prepare_method(descriptions["spotter"].settings_path).config
    parse_services(spotter["services"], spotter["bindings"])
    builtin_workflows().build(spotter["method"], context_kind="window_supervision")


def test_create_method_loads_edited_workflow_without_registry_changes(tmp_path, monkeypatch):
    import robouse_rsi.methods

    directory = create("local_research", root=tmp_path)
    assert not (directory / "workflow.py").exists()
    source = directory / "workflow.py"
    source.write_text("""from robouse_rsi.core.workflows import AgentContext

class Workflow:
    context_kind = "agent"

    def __init__(self, *, history_limit):
        self.limit = history_limit

    def run(self, context: AgentContext):
        return context.finish(f"custom_limit_{self.limit}")
""")
    monkeypatch.setattr(
        robouse_rsi.methods, "__path__", [str(tmp_path), *robouse_rsi.methods.__path__]
    )
    importlib.invalidate_caches()
    config = prepare_method(directory / "settings.yaml").config
    config["method"] = {
        "name": "robouse_rsi.methods.local_research.workflow:Workflow",
        "settings": {"history_limit": 3},
    }
    try:
        workflow = builtin_workflows().build(config["method"], context_kind="agent")
        runner, _ = build(World(), Script([]))
        runner.workflow = workflow
        result = runner.run()
        assert result.status == "custom_limit_3"
        assert result.tool_calls == result.decisions == 0
        with pytest.raises(FileExistsError):
            create("local_research", root=tmp_path)
        assert source.read_text().startswith("from robouse_rsi.core.workflows")
        assert (
            describe("local_research", root=tmp_path).settings_path == directory / "settings.yaml"
        )
    finally:
        sys.modules.pop("robouse_rsi.methods.local_research.workflow", None)
        sys.modules.pop("robouse_rsi.methods.local_research", None)


@pytest.mark.parametrize("source", REFERENCE_METHODS)
def test_copy_method_keeps_runner_resources_and_rebinds_local_extensions(
    source, tmp_path, monkeypatch
):
    import robouse_rsi.methods
    from robouse_rsi.config.execution.policies.pyrualean import PyRUALeanConfig
    from robouse_rsi.config.execution.policies.robot_cells import RobotCellsConfig

    original = describe(source)
    directory = create("my_method", source=source, root=tmp_path)
    copied = describe("my_method", root=tmp_path)
    before_recipe, after_recipe = (
        load_method(original.settings_path),
        load_method(copied.settings_path),
    )
    for key in ("kind", "command", "config_option"):
        assert after_recipe["runtime"][key] == before_recipe["runtime"][key]
    assert sorted(p.relative_to(directory) for p in directory.rglob("*.py")) == sorted(
        p.relative_to(original.directory) for p in original.directory.rglob("*.py")
    )
    assert json.dumps(after_recipe["components"]) == json.dumps(
        before_recipe["components"]
    ).replace(str(original.directory), str(directory)).replace(
        f"robouse_rsi.methods.{source}.", "robouse_rsi.methods.my_method."
    ).replace(f"methods/{source}/", "methods/my_method/")
    monkeypatch.setattr(
        robouse_rsi.methods, "__path__", [str(tmp_path), *robouse_rsi.methods.__path__]
    )
    if source in ("hexa_shell", "pyrua_lean"):
        loader = RobotCellsConfig if source == "hexa_shell" else PyRUALeanConfig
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
    workflow = builtin_workflows().build({"name": "verified_agent"}, context_kind="agent")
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
    from robouse_rsi.cli.main import main

    assert (
        main(
            [
                "agent",
                "--config",
                str(asset_file("robouse_rsi/methods/example/settings.yaml")),
                "--dry-run",
            ]
        )
        == 0
    )
    preview = json.loads(capsys.readouterr().out)
    assert preview["execution"] == "not_started"
    assert (
        preview["method"]["name"]
        == "robouse_rsi.orchestration.workflows.verified_agent:VerifiedAgentWorkflow"
    )


@pytest.mark.parametrize(
    "name",
    [
        "robouse_rsi.orchestration.workflows.agent:missing",
        "robouse_rsi.orchestration.workflows.agent:__doc__",
        "robouse_rsi.orchestration.workflows.agent:AgentWorkflow:invalid",
    ],
)
def test_invalid_explicit_factories_fail_before_execution(name):
    with pytest.raises(ValueError):
        builtin_workflows().build({"name": name}, context_kind="agent")


def test_explicit_factory_preserves_context_and_setting_validation():
    name = "robouse_rsi.orchestration.workflows.code_dialogue:CodeDialogueWorkflow"
    with pytest.raises(ValueError, match="different runtime"):
        builtin_workflows().build({"name": name}, context_kind="window_supervision")
    with pytest.raises(ValueError, match="nudges"):
        builtin_workflows().build(
            {"name": name, "settings": {"nudges": -1}}, context_kind="code_dialogue"
        )


@pytest.mark.parametrize(
    ("command", "name", "runner"),
    [("hexashell", "hexa_shell", "robot_cells"), ("pyrualean", "pyrua_lean", "pyrualean")],
)
def test_code_method_commands_use_their_own_settings_by_default(
    command, name, runner, monkeypatch, capsys
):
    from robouse_rsi.cli.main import main

    module = importlib.import_module(f"robouse_rsi.runtime.launch.{runner}")
    selected = []

    def preview(args):
        selected.append(args.config)
        return {"completed": True}

    monkeypatch.setattr(module, "run_from_options", preview)
    assert main([command, "--dry-run"]) == 0
    assert selected == [describe(name).settings_path]
    assert json.loads(capsys.readouterr().out)["completed"]


def test_explicit_emerge_factory_can_use_role_orchestration(tmp_path, capsys):
    from robouse_rsi.cli.main import main

    config = prepare_method(METHODS_ROOT / "emerge_policy/settings.yaml").config
    config["method"]["name"] = "robouse_rsi.methods.emerge_policy.workflow:EmergeWorkflow"
    path = tmp_path / "custom-emerge.json"
    path.write_text(json.dumps(config))
    assert main(["agent", "--config", str(path), "--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out)["execution"] == "not_started"


def test_missing_orchestration_hooks_fail_before_services_start(tmp_path, monkeypatch):
    from robouse_rsi.cli.main import main

    config = prepare_method(METHODS_ROOT / "emerge_policy/settings.yaml").config
    config["method"] = {"name": "verified_agent"}
    path = tmp_path / "invalid-method.json"
    path.write_text(json.dumps(config))

    def forbidden(*args, **kwargs):
        pytest.fail("A service was constructed before workflow capability validation")

    monkeypatch.setattr("robouse_rsi.runtime.launch.agent.ServiceRuntime", forbidden)
    with pytest.raises(ValueError, match="requires verification settings"):
        main(["agent", "--config", str(path), "--dry-run"])


@pytest.mark.parametrize("execution", ["actions", "code"])
@pytest.mark.parametrize("verification", [True, False])
def test_configuration_composes_shared_execution_memory_and_verification(
    execution, verification, tmp_path, monkeypatch
):
    """A new recipe runs real components; only the model and physics are fixtures."""
    from test_native_methods_recording import Scene, call, finish

    from robouse_rsi.core.services import BaseAdapter
    from robouse_rsi.integrations.benchmarks.libero_standard import StandardLiberoCodec
    from robouse_rsi.integrations.benchmarks.protocol import BenchmarkSession
    from robouse_rsi.orchestration.assembly.agent import assemble
    from robouse_rsi.runtime.services import ServiceRuntime, builtin_registry

    directory = asset_file("robouse_rsi/methods/example")
    config = prepare_method(directory / "settings.yaml").config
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
    (tmp_path / "settings.yaml").write_text(json.dumps(config))
    config = load_mapping(tmp_path / "settings.yaml")
    scene = Scene()
    monkeypatch.setattr(
        "robouse_rsi.integrations.benchmarks.service.load_benchmark",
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
    assert sorted(p.name for p in directory.glob("*.py")) == ["__init__.py", "assembly.py"]
