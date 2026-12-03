import json
from types import SimpleNamespace

import pytest
from external_assets import asset_file

from robouse_rsi.config.orchestration.agent import validate_config
from robouse_rsi.context.knowledge.workspace import WorkspaceKnowledge
from robouse_rsi.core.decisions import (
    Capability,
    DecisionInput,
    ToolCall,
    ToolExecutionContext,
    ToolOutcome,
    ToolResult,
)
from robouse_rsi.core.types import Observation
from robouse_rsi.evaluation.verification.subgoal import SubgoalVerifier
from robouse_rsi.execution.code.session import PersistentCodeSession
from robouse_rsi.orchestration.agents.model_agent import ModelAgent
from robouse_rsi.orchestration.agents.policies import DecisionPolicy
from robouse_rsi.orchestration.registry import builtin_workflows
from robouse_rsi.orchestration.workflows.verified_agent import VerifiedAgentWorkflow


class Service:
    def __init__(self, result):
        self.result = result
        self.requests = []

    def call(self, payload, **options):
        self.requests.append(payload)
        return self.result


class Robot:
    def __init__(self):
        self.step = 0

    def observe(self):
        return Observation("smoke", self.step, robot_state={"x": self.step})

    def done(self):
        return False

    def _execute(self, chunk, context):
        self.step += len(chunk.actions)
        return ToolOutcome("completed", len(chunk.actions))


def context(robot):
    return ToolExecutionContext("test", robot.observe(), lambda: False, lambda e: None)


def session(tmp_path, **settings):
    return PersistentCodeSession(
        Robot(),
        tmp_path / "programs",
        knowledge_access="write",
        allow_reset=True,
        knowledge_root=str(tmp_path / "knowledge"),
        frozen_root=str(tmp_path / "frozen"),
        **settings,
    )


def test_emerge_verification_and_recovery():
    planner = Service({"kind": "finish", "calls": [], "result": {"message": "done"}, "note": ""})
    verifier = Service({"verdict": "failed", "reason": "still displaced"})
    policy = DecisionPolicy("coordinate", ("move",))
    agent = ModelAgent(planner, policy)
    workflow = VerifiedAgentWorkflow()
    workflow.configure_verification(SubgoalVerifier(verifier, policy), max_recoveries=1)
    before, after = Observation("move", 0), Observation("move", 1)
    receipt = ToolResult(ToolCall("x", "move", {}), ToolOutcome("completed", 1), before, after)
    request = DecisionInput(
        after,
        capabilities=(Capability("move", "", {"type": "object"}, "motion"),),
        feedback=(receipt,),
    )
    agent.decide(workflow.prepare_decision(request, {}))
    assert "still displaced" in planner.requests[0]["prompt"]
    assert len(verifier.requests) == 1
    assert "budget exhausted" in workflow.prepare_decision(request, {}).result["message"]
    assert len(planner.requests) == 1


def test_no_verification_for_read():
    planner = Service({"kind": "finish", "calls": [], "result": {"message": "done"}, "note": ""})
    verifier = Service(None)
    policy = DecisionPolicy("coordinate")
    workflow = VerifiedAgentWorkflow()
    workflow.configure_verification(SubgoalVerifier(verifier, policy))
    ModelAgent(planner, policy).decide(
        workflow.prepare_decision(DecisionInput(Observation("smoke", 0)), {})
    )
    assert not verifier.requests


def test_code_persistence_feedback_failure_close(tmp_path):
    code_session = session(tmp_path)
    try:
        initial = code_session.execute(
            {"code": "value = 41\nprint(get_instruction())"}, context(code_session.robot)
        )
        assert initial.status == "completed" and "smoke" in initial.data["stdout"]
        continued = code_session.execute(
            {"code": "value += 1\nstep({'value':[0]})\nprint(value, get_observation()['step'])"},
            context(code_session.robot),
        )
        assert continued.executed_steps == 1 and "42 1" in continued.data["stdout"]
        failure = code_session.execute(
            {"code": "raise ValueError('preserved')"}, context(code_session.robot)
        )
        assert failure.status == "error" and "preserved" in failure.data["stderr"]
        assert len(list((tmp_path / "programs").glob("*.py"))) == 3
    finally:
        code_session.close()
    assert code_session.kernel.proc is None


def test_code_timeout_cannot_restart(tmp_path):
    code_session = session(tmp_path, timeout=0.2)
    result = code_session.execute({"code": "while True: pass"}, context(code_session.robot))
    assert result.status == "error" and any(
        kind in result.data["stderr"] for kind in ("CellTimeout", "Interrupted")
    )
    assert code_session.kernel.proc is None
    with pytest.raises(RuntimeError, match="closed"):
        code_session.execute({"code": "print(1)"}, context(code_session.robot))


def test_freeze_only_knowledge_fresh_test_and_reset_denied(tmp_path):
    training_session = session(tmp_path)
    training_session.knowledge.write("skills/controller.py", "def act(): return 3")
    training_session.knowledge.write("lessons/grasp.md", "verify contact")
    (tmp_path / "knowledge" / "private.txt").write_text("never transfer")
    snapshot = training_session.knowledge.freeze()
    assert snapshot["files"] == ["lessons/grasp.md", "skills/controller.py"]
    test = PersistentCodeSession(
        Robot(),
        tmp_path / "test",
        knowledge_access="read",
        knowledge_root=str(tmp_path / "fresh"),
        frozen_root=str(tmp_path / "frozen"),
    )
    try:
        assert len(test.knowledge.files()) == 2
        with pytest.raises(PermissionError):
            test.knowledge.write("skills/bad.py", "x=1")
        result = test.execute({"code": "reset()"}, context(test.robot))
        assert "forbidden" in result.data["stderr"] and test.robot.step == 0
        result = test.execute({"code": "print(value)"}, context(test.robot))
        assert "NameError" in result.data["stderr"]
    finally:
        test.close()
    bundle = tmp_path / "frozen" / "knowledge.json"
    bundle.write_text(bundle.read_text().replace("verify contact", "tampered"))
    with pytest.raises(ValueError, match="hash"):
        WorkspaceKnowledge(tmp_path / "fresh", access="read", frozen_root=tmp_path / "frozen")


@pytest.mark.parametrize("name", ["emerge", "embodied_evo"])
def test_configuration_assembly_and_preview(name, tmp_path, capsys):
    from robouse_rsi.orchestration.assembly.agent import assemble
    from robouse_rsi.runtime.launch.agent import run_from_options
    from robouse_rsi.runtime.services import ServiceRuntime, builtin_registry

    path = asset_file(f"robouse_rsi/config/{name}.example.json")
    config = json.loads(path.read_text())
    definitions, bindings = validate_config(config)
    method = builtin_workflows().build(config["method"], context_kind="agent")
    assert method.context_kind == "agent"
    # Dry run must not load a simulator or invoke a model.
    run_from_options(SimpleNamespace(config=path, output=tmp_path / "unused", dry_run=True))
    assert "not_started" in capsys.readouterr().out
    with ServiceRuntime(definitions, bindings, builtin_registry()) as services:
        _, runner = assemble(config, services, tmp_path)
        assert runner.workflow.context_kind == "agent"
        if name == "embodied_evo":
            assert "python.execute" in [c.name for c in runner.tools.specifications()]
            runner.agent.session.close()


def test_step_budget_and_primitive_signature(tmp_path):
    code_session = session(tmp_path, max_steps=1, max_executions=2)
    try:
        result = code_session.execute(
            {"code": "step({'value':[0]})\nstep({'value':[0]})"}, context(code_session.robot)
        )
        assert result.status == "error" and result.executed_steps == 1
        assert "budget" in result.data["stderr"] and code_session.robot.step == 1
        result = code_session.execute({"code": "get_observation(1)"}, context(code_session.robot))
        assert result.status == "error" and "TypeError" in result.data["stderr"]
        with pytest.raises(RuntimeError, match="budget"):
            code_session.execute({"code": "print(1)"}, context(code_session.robot))
    finally:
        code_session.close()


def test_agent_failure_closes_persistent_worker(tmp_path):
    from robouse_rsi.execution.code.session import SessionAgent
    from robouse_rsi.execution.tools.capabilities import CapabilityRegistry
    from robouse_rsi.runtime.runners.agent import AgentRunner

    code_session = session(tmp_path)
    code_session.execute({"code": "value=1"}, context(code_session.robot))

    class FailedAgent:
        def decide(self, request, **options):
            raise RuntimeError("model unavailable")

    runner = AgentRunner(
        agent=SessionAgent(FailedAgent(), code_session),
        tools=CapabilityRegistry(),
        observe=code_session.robot.observe,
    )
    with pytest.raises(RuntimeError, match="model unavailable"):
        runner.run()
    assert code_session.closed and code_session.kernel.proc is None


def test_cancellation_closes_worker(tmp_path):
    code_session = session(tmp_path)
    cancelled = ToolExecutionContext(
        "cancel", code_session.robot.observe(), lambda: True, lambda e: None
    )
    result = code_session.execute({"code": "while True: pass"}, cancelled)
    assert result.status == "error" and "cancelled" in result.data["stderr"]
    assert code_session.closed and code_session.kernel.proc is None


@pytest.mark.parametrize("name", ["../escape.py", "submission/code.py", "/tmp/skills/a.py"])
def test_knowledge_rejects_nontransferable_paths(name, tmp_path):
    store = WorkspaceKnowledge(
        tmp_path / "working", access="write", frozen_root=tmp_path / "frozen"
    )
    with pytest.raises(ValueError):
        store.write(name, "x=1")


def test_emerge_builtin_skills_are_loaded():
    from robouse_rsi.context.knowledge.documents import SkillsLoader
    from robouse_rsi.methods.emerge_policy.workflow import EMERGE_PROMPTS

    loader = SkillsLoader(None, EMERGE_PROMPTS)
    text = loader.load_skills_for_context([s["name"] for s in loader.list_skills()])
    assert "Operational Skills" in text
    assert "Evaluation Skills" in text


def test_native_numerical_snippets_and_import_boundary(tmp_path):
    code_session = session(tmp_path)
    try:
        result = code_session.execute(
            {
                "code": "import numpy as np\nimport math\nprint(np.linalg.norm(np.array([3.,4.])), math.sqrt(9))"
            },
            context(code_session.robot),
        )
        assert result.status == "completed" and "5.0 3.0" in result.data["stdout"]
        result = code_session.execute({"code": "import os"}, context(code_session.robot))
        assert result.status == "error" and "not available in cells" in result.data["stderr"]
        result = code_session.execute(
            {"code": "open('/etc/hostname').read()"}, context(code_session.robot)
        )
        assert result.status == "error" and "PermissionError" in result.data["stderr"]
    finally:
        code_session.close()


def test_skill_overrides_are_explicit_and_requirements_filter(tmp_path):
    from robouse_rsi.context.knowledge.documents import SkillsLoader
    from robouse_rsi.methods.emerge_policy.workflow import EMERGE_PROMPTS

    path = tmp_path / "skills/planning/SKILL.md"
    path.parent.mkdir(parents=True)
    path.write_text("---\nalways: false\n---\nexplicit replacement")
    loader = SkillsLoader(tmp_path, EMERGE_PROMPTS)
    assert "explicit replacement" in loader.load_skill("planning")
    assert "planning" not in loader.get_always_skills()
    assert len([s for s in loader.list_skills() if s["name"] == "planning"]) == 1
    assert "explicit replacement" not in SkillsLoader(None, EMERGE_PROMPTS).load_skill("planning")
    missing = tmp_path / "skills/missing/SKILL.md"
    missing.parent.mkdir()
    missing.write_text(
        '---\nmetadata: {"robouse_rsi":{"requires":{"bins":["robouse-rsi-does-not-exist"]}}}\n---\nnot loaded'
    )
    assert "missing" not in [s["name"] for s in loader.list_skills()]
    with pytest.raises(ValueError):
        loader.load_skill("../secret")


def test_freeze_cannot_overwrite_or_alias_source(tmp_path):
    store = WorkspaceKnowledge(
        tmp_path / "working", access="write", frozen_root=tmp_path / "frozen"
    )
    store.write("skills/a.py", "value=7")
    store.freeze()
    store.write("skills/a.py", "value=9")
    with pytest.raises(FileExistsError):
        store.freeze()
    test = WorkspaceKnowledge(tmp_path / "new", access="read", frozen_root=tmp_path / "frozen")
    files = test.files()
    files["skills/a.py"] = "changed"
    assert test.files()["skills/a.py"] == "value=7"
    with pytest.raises(ValueError, match="separate"):
        WorkspaceKnowledge(
            tmp_path / "working", access="write", frozen_root=tmp_path / "working/skills/frozen"
        )


def test_method_rejects_missing_verifier_and_test_write(tmp_path):
    config = json.loads(asset_file("robouse_rsi/config/emerge.example.json").read_text())
    config["bindings"].pop("verifier")
    with pytest.raises(ValueError, match="Unbound"):
        validate_config(config)
    config = json.loads(asset_file("robouse_rsi/config/embodied_evo.test.example.json").read_text())
    config["agent"]["policy"]["allowed_tools"].append("knowledge.write")
    with pytest.raises(ValueError, match="not configured"):
        validate_config(config)


@pytest.mark.parametrize("initial_terminal", [False, True])
def test_code_stops_normally_at_environment_terminal(tmp_path, initial_terminal):
    code_session = session(tmp_path, max_steps=1)
    code_session.robot.done = lambda: initial_terminal or code_session.robot.step >= 1
    try:
        result = code_session.execute(
            {"code": "for _ in range(10):\n    step({'value':[0]})\nprint('unreachable')"},
            context(code_session.robot),
        )
        assert result.status == "interrupted" and result.data["ok"]
        assert result.data["reason"] == "environment_terminal"
        assert not result.data["stderr"] and "unreachable" not in result.data["stdout"]
        assert result.executed_steps == code_session.robot.step == (0 if initial_terminal else 1)
        assert code_session.closed and code_session.kernel.proc is None
    finally:
        code_session.close()


def test_controller_interruption_is_not_mistaken_for_terminal(tmp_path):
    code_session = session(tmp_path)
    code_session.robot._execute = lambda chunk, context: ToolOutcome("interrupted", 0)
    try:
        result = code_session.execute({"code": "step({'value':[0]})"}, context(code_session.robot))
        assert result.status == "error" and result.executed_steps == 0
        assert "Native step interrupted" in result.data["stderr"]
        assert "reason" not in result.data
    finally:
        code_session.close()
