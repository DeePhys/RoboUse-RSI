"""Composition changes callers and context without duplicating execution or storage."""

import importlib
import json
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from robouse_rsi.context.assembly.builder import MemoryContext
from robouse_rsi.context.knowledge.workspace import WorkspaceKnowledge
from robouse_rsi.core.decisions import Decision, ToolCall, ToolExecutionContext
from robouse_rsi.core.types import Observation
from robouse_rsi.execution.tools.access import ToolView
from robouse_rsi.execution.tools.capabilities import CapabilityRegistry
from robouse_rsi.execution.tools.knowledge import register_knowledge_tools


def invoke(tools, name, arguments=None):
    call = ToolCall(name, name, arguments or {})
    _, handler = tools.resolve(call)
    context = ToolExecutionContext(name, Observation("fixture", 0), lambda: False, lambda e: None)
    return handler(call.arguments, context)


def test_knowledge_is_shared_by_callers_and_frozen_without_code_session(tmp_path):
    knowledge = WorkspaceKnowledge(
        tmp_path / "working", access="write", frozen_root=tmp_path / "frozen"
    )
    tools = CapabilityRegistry()
    register_knowledge_tools(tools, knowledge)
    writer = ToolView(tools, ("knowledge.read", "knowledge.write", "knowledge.freeze"))
    reader = ToolView(tools, ("knowledge.read",))
    invoke(writer, "knowledge.write", {"path": "lessons/grasp.md", "content": "Check contact."})
    assert invoke(reader, "knowledge.read").data["files"] == {"lessons/grasp.md": "Check contact."}
    with pytest.raises(PermissionError):
        invoke(reader, "knowledge.write", {"path": "lessons/grasp.md", "content": "unauthorized"})
    invoke(writer, "knowledge.freeze")
    frozen = WorkspaceKnowledge(tmp_path / "test", access="read", frozen_root=tmp_path / "frozen")
    test_tools = CapabilityRegistry()
    register_knowledge_tools(test_tools, frozen)
    assert [s.name for s in test_tools.specifications()] == ["knowledge.read"]
    invoke(writer, "knowledge.write", {"path": "lessons/grasp.md", "content": "new revision"})
    assert (
        invoke(test_tools, "knowledge.read").data["files"]["lessons/grasp.md"] == "Check contact."
    )


def test_code_session_uses_an_injected_store_without_owning_tool_registration(tmp_path):
    from test_native_methods import Robot, context

    from robouse_rsi.execution.code.session import PersistentCodeSession

    knowledge = WorkspaceKnowledge(
        tmp_path / "working", access="write", frozen_root=tmp_path / "frozen"
    )
    tools = CapabilityRegistry()
    register_knowledge_tools(tools, knowledge, publication="external")
    session = PersistentCodeSession(Robot(), tmp_path / "programs", knowledge=knowledge)
    try:
        session.register(tools, include_knowledge=False)
        invoke(tools, "knowledge.write", {"path": "skills/test.py", "content": "x = 1"})
        assert session.knowledge is knowledge
        result = session.execute({"code": "value = 42\nprint(value)"}, context(session.robot))
        assert result.status == "completed" and "42" in result.data["stdout"]
        assert "knowledge.freeze" not in {s.name for s in tools.specifications()}
    finally:
        session.close()


def test_context_can_hide_history_without_losing_executed_evidence():
    from test_agent_capabilities import Script, World, build

    class CurrentOnly(MemoryContext):
        def build(self, **values):
            return replace(super().build(**values), history=(), trigger={"strategy": "current"})

    script = Script(
        [
            Decision("call", (ToolCall("first", "robot.execute_chunk", {"count": 1}),)),
            Decision("call", (ToolCall("second", "robot.execute_chunk", {"count": 1}),)),
            Decision("finish", result={"message": "done"}),
        ]
    )
    world = World()
    runner, _ = build(world, script)
    runner.context_builder = CurrentOnly(runner.memory)
    assert runner.run().tool_calls == 2
    assert world.step == 2 and len(runner.memory.units()) == 2
    assert all(
        not request.history and request.trigger["strategy"] == "current"
        for request in script.inputs
    )
    assert script.inputs[-1].feedback[0].call.id == "second"


@pytest.mark.parametrize("with_code", [False, True])
def test_copied_python_recipe_runs_with_local_prompt_and_context(tmp_path, monkeypatch, with_code):
    from shutil import copytree

    from external_assets import asset_file

    import robouse_rsi.methods
    from robouse_rsi.config.agent import validate_config
    from robouse_rsi.config.method import prepare_method
    from robouse_rsi.orchestration.assembly.agent import assemble

    directory = tmp_path / "assembly_fixture"
    copytree(asset_file("robouse_rsi/methods/example"), directory)
    settings = directory / "settings.yaml"
    settings.write_text(
        settings.read_text().replace(
            "robouse_rsi.orchestration.assembly.agent:build_components",
            "robouse_rsi.methods.assembly_fixture.assembly:build",
        )
    )
    monkeypatch.setattr(
        robouse_rsi.methods, "__path__", [str(tmp_path), *robouse_rsi.methods.__path__]
    )
    importlib.invalidate_caches()
    source = directory / "assembly.py"
    source.write_text(
        source.read_text().replace(
            "context = build_context(config, services, memory)", "context = CurrentOnly(memory)"
        )
        + """

from dataclasses import replace
from robouse_rsi.context.assembly.builder import MemoryContext

class CurrentOnly(MemoryContext):
    def build(self, **values):
        return replace(super().build(**values), history=(), trigger={"custom": "fixture"})
"""
    )
    requests = []

    def call(payload=None, *, operation, **options):
        if operation == "observe":
            return Observation("fixture", 0)
        if operation == "episode_done":
            return False
        if operation == "generate":
            requests.append(payload)
            if len(requests) == 1:
                return {
                    "kind": "call",
                    "calls": [
                        {
                            "name": "knowledge.write",
                            "arguments": {
                                "path": "lessons/example.md",
                                "content": "Shared capability.",
                            },
                        }
                    ],
                    "result": None,
                    "note": "",
                }
            return {"kind": "finish", "calls": [], "result": {"message": "done"}, "note": ""}
        raise AssertionError(operation)

    services = SimpleNamespace(
        recorder=None, role=lambda *a, **k: SimpleNamespace(call=call, session=None)
    )
    try:
        config = prepare_method(directory / "settings.yaml").config
        config.pop("planning")
        config.pop("verification")
        config["method"] = {"name": "agent"}
        config["knowledge"] = {
            "root": str(tmp_path / "knowledge"),
            "frozen_root": str(tmp_path / "frozen"),
            "access": "write",
        }
        if with_code:
            config["code_session"] = {"phase": "playground"}
        (directory / "prompts/controller.md").write_text("Custom fixture instructions")
        config["agent"]["policy"]["allowed_tools"] = ["knowledge.write"]
        validate_config(config)
        _, runner = assemble(config, services, tmp_path / "run")
        result = runner.run()
        assert result.status == "finish" and result.tool_calls == 1
        assert len(runner.memory.units()) == 1
        assert [s.name for s in runner.tools.specifications()] == ["knowledge.write"]
        assert all(p["prompt"].startswith("Custom fixture instructions") for p in requests)
        trigger = json.loads(requests[-1]["prompt"].splitlines()[-1])["trigger"]
        assert trigger["custom"] == "fixture"
        assert ("code_session_budget" in trigger) is with_code
        assert (tmp_path / "knowledge/lessons/example.md").read_text() == "Shared capability."
        assert (
            runner.context_builder.__class__.__module__
            == "robouse_rsi.methods.assembly_fixture.assembly"
        )
        if with_code:
            assert runner.agent.session.closed
            assert runner.agent.session.knowledge.root == tmp_path / "knowledge"
    finally:
        for name in list(sys.modules):
            if name.startswith("robouse_rsi.methods.assembly_fixture"):
                sys.modules.pop(name)


def test_workflow_and_verifiers_do_not_import_assembly_or_agent_implementations():
    import ast

    paths = [
        Path("robouse_rsi/orchestration/workflows/agent.py"),
        *Path("robouse_rsi/evaluation/verification").glob("*.py"),
    ]
    for path in paths:
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom):
                module = node.module or ""
                assert not module.startswith("robouse_rsi.orchestration.assembly"), path
                assert not module.startswith("robouse_rsi.orchestration.agents"), path
