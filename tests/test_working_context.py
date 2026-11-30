"""One controller edits working context without rewriting observed evidence."""

import json
from types import SimpleNamespace

import pytest
from external_assets import asset_file
from test_agent_capabilities import Script, World, build

from robouse_rsi.config.agent import validate_config
from robouse_rsi.config.method import prepare_method
from robouse_rsi.core.decisions import Decision, ToolCall, ToolExecutionContext
from robouse_rsi.execution.tools.context import register_context_tools
from robouse_rsi.memory.context.working import WorkingContext
from robouse_rsi.methods.catalog import METHODS_ROOT
from robouse_rsi.orchestration.assembly.agent import assemble
from robouse_rsi.runtime.launch.method import run_method


def recorded_context():
    world = World()
    runner, tools = build(
        world,
        Script(
            [
                Decision("call", (ToolCall("move", "robot.execute_chunk", {"count": 2}),)),
                Decision("finish", result={}),
            ]
        ),
    )
    runner.run()
    context = WorkingContext(memory=runner.memory, max_chars=1000)
    register_context_tools(tools, context)
    return world, runner.memory, tools, context


def request(world, tools, context):
    return context.build(
        observation=world.get_obs(),
        capabilities=tools.specifications(),
        feedback=(),
        trigger={"task": "pinned"},
    )


def test_rewrite_changes_the_next_input_but_keeps_recoverable_evidence():
    world, memory, tools, context = recorded_context()
    original = memory.read(0, 1, include_trace=True)
    state = context.read()
    context.replace(
        "Hold position; inspect the grasp next.",
        episode_id=state["episode_id"],
        expected_revision=0,
        through=1,
    )
    value = request(world, tools, context)
    assert len(value.history) == 1
    assert value.history[0]["content"] == "Hold position; inspect the grasp next."
    assert value.observation.step == 2 and value.observation.instruction == "pick scissors"
    assert value.trigger == {"task": "pinned"}
    _, handler = tools.resolve(
        ToolCall("recall", "memory.read", {"start": 0, "limit": 1, "include_trace": True})
    )
    outcome = handler(
        {"start": 0, "limit": 1, "include_trace": True},
        ToolExecutionContext("recall", world.get_obs(), lambda: False, lambda _: None),
    )
    recovered = outcome.data["records"]
    assert recovered == original
    assert recovered[0]["unit"].id == "move"
    assert len(recovered[0]["trace"]) == 2
    assert (recovered[0]["observation_before"].step, recovered[0]["observation_after"].step) == (
        0,
        2,
    )
    # A caller cannot mutate the stored evidence through a returned object.
    recovered[0]["observation_after"].robot_state["position"] = 99
    assert memory.read(0, 1)[0]["observation_after"].robot_state["position"] == 2


@pytest.mark.parametrize(
    "change",
    [
        {"expected_revision": 2},
        {"expected_revision": True},
        {"through": 2},
        {"through": -1},
        {"through": True},
        {"content": "x" * 1001},
        {"content": []},
        {"episode_id": "another-episode"},
    ],
)
def test_invalid_edit_is_atomic(change):
    _, memory, _, context = recorded_context()
    before = context.read()
    arguments = {
        "content": "replacement",
        "episode_id": before["episode_id"],
        "expected_revision": 0,
        "through": 1,
        **change,
    }
    with pytest.raises(ValueError):
        context.replace(**arguments)
    assert context.read() == before and len(memory.units()) == 1


def test_context_resets_with_memory_and_rejects_a_previous_episode_edit():
    world, memory, tools, context = recorded_context()
    old = context.read()
    context.replace("old scene", episode_id=old["episode_id"], expected_revision=0, through=1)
    memory.reset()
    current = request(world, tools, context).history[0]
    assert current["content"] == "" and current["through"] == current["revision"] == 0
    with pytest.raises(ValueError, match="episode"):
        context.replace("stale", episode_id=old["episode_id"], expected_revision=0, through=0)


def test_context_tools_do_not_reinsert_large_documents_into_pending_history():
    world, memory, tools, context = recorded_context()
    state = context.read()
    script = Script(
        [
            Decision(
                "call",
                (
                    ToolCall(
                        "edit",
                        "context.replace",
                        {
                            "content": "unique-note",
                            "episode_id": state["episode_id"],
                            "expected_revision": 0,
                            "through": 1,
                        },
                    ),
                ),
            ),
            Decision("call", (ToolCall("read", "context.read", {}),)),
            Decision("finish", result={}),
        ]
    )
    from robouse_rsi.orchestration.agents.runner import AgentRunner

    runner = AgentRunner(
        agent=script, tools=tools, memory=memory, context_builder=context, observe=world.get_obs
    )
    runner.run()
    history = script.inputs[-1].history
    assert [entry["kind"] for entry in history] == [
        "working_context",
        "context_operation",
        "context_operation",
    ]
    assert str(history).count("unique-note") == 1
    assert len(memory.units()) == 3
    revision = memory.trace("edit")[0]
    assert revision["kind"] == "context.revised"
    assert revision["previous"]["content"] == ""
    assert revision["updated"]["content"] == "unique-note"
    assert script.inputs[-1].feedback[0].call.name == "context.read"


@pytest.mark.parametrize(
    "assembly", [None, {"factory": "robouse_rsi.orchestration.assembly.agent:build_components"}]
)
def test_same_model_manages_context_and_writes_knowledge_without_a_second_agent(tmp_path, assembly):
    config = prepare_method(
        asset_file("robouse_rsi/methods/examples/context_agent_managed.yaml")
    ).config
    config["knowledge"].update(root=str(tmp_path / "working"), frozen_root=str(tmp_path / "frozen"))
    config.pop("planning", None)
    if assembly is not None:
        config["assembly"] = assembly
    validate_config(config)
    requests = []

    def call(payload=None, *, operation, **options):
        if operation == "observe":
            from robouse_rsi.core.types import Observation

            return Observation("Inspect the scene", 0)
        if operation == "episode_done":
            return False
        if operation != "generate":
            raise AssertionError(operation)
        evidence = json.loads(payload["prompt"].splitlines()[-1])
        requests.append(evidence)
        state = evidence["history"][0]
        if len(requests) == 1:
            name, args = (
                "context.replace",
                {
                    "content": "Inspection pending; no successful grasp has been observed.",
                    "episode_id": state["episode_id"],
                    "expected_revision": state["revision"],
                    "through": state["available"],
                },
            )
        elif len(requests) == 2:
            assert state["revision"] == 1 and "Inspection pending" in state["content"]
            name, args = (
                "knowledge.write",
                {
                    "path": "lessons/check.md",
                    "content": "Verify grasp from sensors before claiming success.",
                },
            )
        else:
            return {
                "kind": "finish",
                "calls": [],
                "result": {"message": "Not evaluated"},
                "note": "",
            }
        return {
            "kind": "call",
            "calls": [{"name": name, "arguments": args}],
            "result": None,
            "note": "",
        }

    bound_roles = []

    def role(name, **options):
        bound_roles.append(name)
        return SimpleNamespace(call=call, session=None)

    services = SimpleNamespace(role=role, recorder=None)
    _, runner = assemble(config, services, tmp_path / "run")
    result = runner.run()
    assert result.decisions == len(requests) == 3
    assert result.tool_calls == 2
    assert set(bound_roles) == {"environment", "operator"}
    assert (tmp_path / "working/lessons/check.md").read_text().startswith("Verify grasp")
    assert len(runner.memory.units()) == 2


def test_editable_context_configuration_rejects_hidden_selection_and_native_ownership():
    config = prepare_method(
        asset_file("robouse_rsi/methods/examples/context_agent_managed.yaml")
    ).config
    config["memory"] = {"strategy": "recent", "count": 2}
    # Use the actual selector form produced by the recipe compiler.
    recent = prepare_method(asset_file("robouse_rsi/methods/examples/context_recent.yaml")).config[
        "memory"
    ]
    config["memory"] = recent
    with pytest.raises(ValueError, match="full archive"):
        validate_config(config)
    config = prepare_method(
        asset_file("robouse_rsi/methods/examples/context_agent_managed.yaml")
    ).config
    config["agent"]["kind"] = "native_tools"
    with pytest.raises(ValueError, match="Native sessions own context"):
        validate_config(config)


def test_editable_context_example_dry_run_never_starts_a_service():
    result = run_method(
        asset_file("robouse_rsi/methods/examples/context_agent_managed.yaml"), None, dry_run=True
    )
    roles = result["composition"]["roles"]
    assert "controller" in roles["context"] and "controller" in roles["orchestration"]
    assert roles["learning"] == ["controller"]


def test_unacknowledged_records_stay_visible_and_new_feedback_is_pinned():
    world, memory, tools, context = recorded_context()
    context.replace(
        "A note, not a complete summary.",
        episode_id=memory.episode_id,
        expected_revision=0,
        through=0,
    )
    value = request(world, tools, context)
    assert value.history[1]["unit"].id == "move"
    context.replace("", episode_id=memory.episode_id, expected_revision=1, through=1)
    assert len(request(world, tools, context).history) == 1
    # Prefix acknowledgement never goes backwards; old evidence is recalled via read.
    with pytest.raises(ValueError, match="nondecreasing"):
        context.replace("backwards", episode_id=memory.episode_id, expected_revision=2, through=0)


def test_context_revision_and_selected_input_are_saved_in_existing_records(tmp_path):
    from robouse_rsi.evaluation.records.experiments import events
    from robouse_rsi.orchestration.agents.runner import AgentRunner
    from robouse_rsi.runtime.recording import ExperimentRecorder

    world, memory, tools, context = recorded_context()
    script = Script(
        [
            Decision(
                "call",
                (
                    ToolCall(
                        "edit",
                        "context.replace",
                        {
                            "content": "Check before lifting",
                            "episode_id": memory.episode_id,
                            "expected_revision": 0,
                            "through": 1,
                        },
                    ),
                ),
            ),
            Decision("finish", result={}),
        ]
    )
    recorder = ExperimentRecorder(tmp_path / "run", {"recording": {"primary": "interactions"}})
    episode = recorder.episode()
    try:
        result = AgentRunner(
            agent=script,
            tools=tools,
            memory=memory,
            context_builder=context,
            observe=world.get_obs,
            recorder=episode,
        ).run()
        episode.finish(result.status)
        recorder.finish(result.status)
        rows = list(events(recorder.root, category="runtime", resolve=True))
        saved = [row["data"] for row in rows if row["event"] == "memory.appended"]
        assert saved[0]["trace"][0]["updated"]["content"] == "Check before lifting"
        selected = [row["data"]["selection"] for row in rows if row["event"] == "memory.selected"]
        assert selected[0][0]["revision"] == 0
        assert selected[-1][0]["content"] == "Check before lifting"
    finally:
        recorder.close()


def test_editable_context_rejects_a_second_workflow_history_owner():
    config = prepare_method(METHODS_ROOT / "emerge_policy/settings.yaml").config
    config["context_builder"] = {"factory": "robouse_rsi.memory.context.working:WorkingContext"}
    with pytest.raises(ValueError, match="omit workflow control.context"):
        validate_config(config)
