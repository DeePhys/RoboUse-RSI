"""Named responsibilities compile to real calls, typed extensions and shared effects."""

from copy import deepcopy
from types import SimpleNamespace

import jsonschema
import pytest
import yaml
from external_assets import asset_file
from test_agent_capabilities import Script, World, build
from test_layered_exploration import note

from robouse_rsi.config.method import prepare_method
from robouse_rsi.context.selection.model import ModelHistoryContextBuilder
from robouse_rsi.core.decisions import Decision, ToolCall
from robouse_rsi.execution.actions.capabilities import RobotCapabilities
from robouse_rsi.learning.assembly import build_learner
from robouse_rsi.learning.distillation.validation import validate_drafts
from robouse_rsi.methods.catalog import METHODS_ROOT
from robouse_rsi.orchestration.assembly.agent import bind_workflow, build_agent, build_context
from robouse_rsi.orchestration.assembly.delegation import register_delegates
from robouse_rsi.orchestration.workflows.verified_agent import VerifiedAgentWorkflow
from robouse_rsi.runtime.runners.agent import AgentRunner


class Service:
    def __init__(self, outputs):
        self.outputs = iter(outputs)
        self.requests = []

    def call(self, payload, **options):
        self.requests.append(payload)
        return next(self.outputs)


class Services:
    def __init__(self, **clients):
        self.clients = clients

    def role(self, name, **options):
        return self.clients[name]


def write(path, values):
    path.write_text(yaml.safe_dump(values, sort_keys=False))
    return path


def child(tmp_path, method, **values):
    return write(
        tmp_path / "settings.yaml",
        {
            "schema_version": 3,
            "extends": str(
                asset_file("robouse_rsi/methods/example/settings.yaml")
                if method == "example"
                else METHODS_ROOT / method / "settings.yaml"
            ),
            **values,
        },
    )


def test_joint_roboicl_policy_is_one_definition_with_two_responsibilities():
    run = prepare_method(METHODS_ROOT / "robo_icl/settings.yaml")
    plan = run.composition
    assert plan["roles"]["orchestration"] == plan["roles"]["execution"] == ["policy"]
    assert plan["components"]["policy"]["protocol"] == "action_chunk"
    assert "agent" not in run.config
    assert run.config["options"]["policy_factory"].endswith("robo_icl.policy:ICLAgent")


def test_multiple_roles_do_not_duplicate_a_model_decision(tmp_path):
    path = child(
        tmp_path,
        "example",
        components={
            "loop": {"workflow": {"name": "sequential"}},
            "verifier": None,
        },
        roles={"execution": ["controller", "executor"], "evaluation": None},
    )
    run = prepare_method(path)
    client = Service(
        [
            {
                "kind": "call",
                "calls": [{"name": "robot.execute_chunk", "arguments": {"count": 1}}],
                "result": None,
                "note": "move",
            },
            {"kind": "finish", "calls": [], "result": {"message": "done"}, "note": "done"},
        ]
    )
    world = World()
    _, tools = build(world, Script([]))
    config = deepcopy(run.config)
    config["agent"]["policy"]["allowed_tools"] = ["robot.execute_chunk"]
    agent = build_agent(config, Services(operator=client), tools)
    runner = AgentRunner(agent=agent, tools=tools, observe=world.get_obs)
    result = runner.run()
    assert run.composition["components"]["controller"]["roles"] == ["orchestration", "execution"]
    assert result.decisions == len(client.requests) == 2
    assert result.tool_calls == world.step == 1


def test_code_agent_runs_without_a_model_service():
    world = World()
    _, tools = build(world, Script([]))
    config = {
        "agent": {
            "factory": "robouse_rsi.orchestration.agents.scripted:ScriptedAgent",
            "settings": {"steps": [{"tool": "robot.execute_chunk", "arguments": {"count": 2}}]},
            "policy": {"allowed_tools": ["robot.execute_chunk"]},
        }
    }
    agent = build_agent(config, Services(), tools)
    runner = AgentRunner(agent=agent, tools=tools, observe=world.get_obs)
    result = runner.run()
    assert result.decisions == 2 and result.tool_calls == 1 and world.step == 2
    assert "unevaluated" in result.result["message"]


def test_model_context_selects_existing_history_without_changing_storage():
    world = World()
    script = Script(
        [
            Decision("call", (ToolCall(f"move{i}", "robot.execute_chunk", {"count": 1}),))
            for i in range(3)
        ]
        + [Decision("finish", result={})]
    )
    runner, tools = build(world, script)
    runner.run()
    before = tuple(runner.memory.units())
    history = runner.memory.context(world.get_obs())
    client = Service([{"indices": [0, len(history) - 1]}])
    context = build_context(
        {
            "context_builder": {
                "factory": "robouse_rsi.context.selection.model:ModelHistoryContextBuilder",
                "settings": {"role": "memory", "maximum": 2},
            }
        },
        Services(memory=client),
        runner.memory,
    )
    request = context.build(
        observation=world.get_obs(), capabilities=tools.specifications(), feedback=(), trigger={}
    )
    assert request.history == (history[0], history[-1])
    assert tuple(runner.memory.units()) == before
    assert len(client.requests) == 1


@pytest.mark.parametrize("selection", [[3], [0, 0], [1, 0]])
def test_model_context_rejects_fabricated_duplicate_or_reordered_indices(selection):
    memory = SimpleNamespace(context=lambda _: ({"id": 0}, {"id": 1}))
    context = ModelHistoryContextBuilder(
        memory=memory,
        services=Services(memory=Service([{"indices": selection}])),
        role="memory",
        maximum=2,
    )
    with pytest.raises((ValueError, jsonschema.ValidationError)):
        context.build(observation=World().get_obs(), capabilities=(), feedback=(), trigger={})


def test_program_evaluator_uses_existing_verified_workflow_without_model_calls(tmp_path):
    world = World()
    _, tools = build(world, Script([]))
    config = {
        "agent": {"policy": {"instructions": "", "allowed_tools": ["robot.execute_chunk"]}},
        "verification": {
            "max_recoveries": 0,
            "evaluator": {
                "factory": "robouse_rsi.evaluation.verification.feedback:FeedbackVerifier",
            },
        },
    }
    workflow = VerifiedAgentWorkflow()
    script = Script([Decision("call", (ToolCall("move", "robot.execute_chunk", {"count": 1}),))])
    agent, tools = bind_workflow(
        config, script, tools, RobotCapabilities(world, world), workflow, Services(), tmp_path
    )
    runner = AgentRunner(agent=agent, tools=tools, observe=world.get_obs, workflow=workflow)
    assert runner.run().status == "finish"
    assert workflow.verifications[0]["verdict"] == "unknown"
    assert world.step == 1


class RuleLearner:
    def __init__(self, *, services):
        self.services = services

    def extract(self, evidence, *, cell, images=(), **options):
        return {
            "drafts": [
                {"filename": "contact.md", "content": note(cell, body=evidence["observed"])}
            ],
            "summary": "Preserved observed contact.",
        }


def test_code_and_model_learners_share_the_publication_contract():
    evidence = {"observed": "Contact was observed before lifting."}
    code = build_learner({"factory": f"{__name__}:RuleLearner"}, Services(), default_role=None)
    expected = code.extract(evidence, cell="attempt0")
    client = Service([expected])
    model = build_learner({"role": "learning"}, Services(learning=client), default_role=None)
    assert validate_drafts(model.extract(evidence, cell="attempt0"), cell="attempt0") == expected
    assert validate_drafts(expected, cell="attempt0") == expected
    with pytest.raises(ValueError, match="observed cell"):
        validate_drafts(expected, cell="unobserved_attempt")


@pytest.mark.parametrize("implementation", ["code", "model"])
def test_delegation_runs_local_feedback_loop_and_returns_auditable_effects(implementation):
    world = World()
    _, tools = build(world, Script([]))
    responses = [
        {
            "kind": "call",
            "calls": [{"name": "robot.execute_chunk", "arguments": {"count": 2}}],
            "result": None,
            "note": "move",
        },
        {"kind": "finish", "calls": [], "result": {"message": "done"}, "note": "done"},
    ]
    service = Service(responses)
    agent = {
        "role": "worker",
        "instructions": "Complete the delegated task.",
        "allowed_tools": ["robot.execute_chunk"],
    }
    if implementation == "code":
        agent = {
            "factory": "robouse_rsi.orchestration.agents.scripted:ScriptedAgent",
            "settings": {"steps": [{"tool": "robot.execute_chunk", "arguments": {"count": 2}}]},
            "allowed_tools": ["robot.execute_chunk"],
        }
    config = {
        "delegates": [{"name": "worker.run", "description": "Delegate one task", "agent": agent}]
    }
    register_delegates(config, Services(worker=service), tools, RobotCapabilities(world, world))
    parent = Script(
        [
            Decision("call", (ToolCall("delegate", "worker.run", {"task": "Move twice"}),)),
            Decision("finish", result={}),
        ]
    )
    runner = AgentRunner(agent=parent, tools=tools, observe=world.get_obs)
    result = runner.run()
    assert result.tool_calls == 1 and world.step == 2
    receipt = parent.inputs[-1].feedback[0]
    assert receipt.outcome.executed_steps == 2
    assert receipt.outcome.data["decisions"] == 2
    trace = runner.memory.trace("delegate")
    assert len(trace) == 1
    assert trace[0]["observation_before"] and trace[0]["observation_after"]
    assert [(entry["start"], entry["end"]) for entry in trace[0]["trace"]] == [(0, 1), (1, 2)]
    assert len(service.requests) == (2 if implementation == "model" else 0)


@pytest.mark.parametrize(
    "override,message",
    [
        ({"roles": {"context": "missing"}}, "existing components"),
        ({"roles": {"context": ["history", "history"]}}, "exactly once"),
        ({"roles": {"execution": "history"}}, "cannot provide roles"),
        ({"components": {"policy": {"implementation": "magic"}}}, "implementation"),
        ({"components": {"policy": {"protocol": "events"}}}, "window supervision"),
    ],
)
def test_invalid_role_and_protocol_bindings_fail_before_runtime(tmp_path, override, message):
    with pytest.raises(ValueError, match=message):
        prepare_method(child(tmp_path, "robo_icl", **override))


def test_overlapping_components_cannot_silently_override_each_other(tmp_path):
    with pytest.raises(ValueError, match="both configure"):
        prepare_method(
            child(
                tmp_path,
                "robo_icl",
                components={
                    "other": {
                        "implementation": "code",
                        "protocol": "direct",
                        "execution": {"shots": 0},
                    },
                },
                roles={"execution": ["policy", "other"]},
            )
        )


def test_named_component_override_changes_the_actual_icl_policy_options(tmp_path):
    config = prepare_method(
        child(
            tmp_path,
            "robo_icl",
            components={
                "policy": {"execution": {"shots": 0}},
                "history": {"memory": {"count": 6}},
            },
        )
    ).config
    assert config["options"]["shots"] == 0
    assert '"count": 6' in config["options"]["memory_selector"]


def test_delegation_preserves_executed_evidence_if_the_next_decision_fails():
    world = World()
    _, tools = build(world, Script([]))
    client = Service(
        [
            {
                "kind": "call",
                "calls": [{"name": "robot.execute_chunk", "arguments": {"count": 2}}],
                "result": None,
                "note": "move",
            },
        ]
    )
    register_delegates(
        {
            "delegates": [
                {
                    "name": "worker.run",
                    "description": "Execute a task",
                    "agent": {
                        "role": "worker",
                        "instructions": "Use current evidence.",
                        "allowed_tools": ["robot.execute_chunk"],
                    },
                }
            ]
        },
        Services(worker=client),
        tools,
        RobotCapabilities(world, world),
    )
    parent = Script(
        [
            Decision("call", (ToolCall("delegate", "worker.run", {"task": "Move"}),)),
            Decision("finish", result={}),
        ]
    )
    runner = AgentRunner(agent=parent, tools=tools, observe=world.get_obs)
    runner.run()
    receipt = parent.inputs[-1].feedback[0].outcome
    assert receipt.status == "error" and receipt.executed_steps == world.step == 2
    assert len(runner.memory.trace("delegate")) == 1


def test_delegates_keep_separate_permissions_and_fresh_agents_after_a_rejection():
    from robouse_rsi.core.decisions import ToolExecutionContext

    world = World()
    _, tools = build(world, Script([]))
    definition = {
        "description": "Move once",
        "max_depth": 1,
        "agent": {
            "factory": "robouse_rsi.orchestration.agents.scripted:ScriptedAgent",
            "settings": {"steps": [{"tool": "robot.execute_chunk", "arguments": {"count": 1}}]},
            "allowed_tools": ["robot.execute_chunk"],
        },
    }
    register_delegates(
        {
            "delegates": [
                {**definition, "name": "inspect", "effect": "read"},
                {**definition, "name": "move", "effect": "motion"},
            ]
        },
        Services(),
        tools,
        RobotCapabilities(world, world),
    )

    def invoke(name, call_id):
        arguments = {"task": "Move once"}
        _, handler = tools.resolve(ToolCall(call_id, name, arguments))
        return handler(
            arguments, ToolExecutionContext(call_id, world.get_obs(), lambda: False, lambda _: None)
        )

    with pytest.raises(ValueError, match="read-only delegate"):
        invoke("inspect", "first")
    assert world.step == 0
    assert invoke("move", "second").executed_steps == 1
    assert invoke("move", "third").executed_steps == 1
    assert world.step == 2


def test_delegation_checks_cancellation_before_running_the_child():
    from robouse_rsi.core.decisions import ToolExecutionContext

    world = World()
    _, tools = build(world, Script([]))
    register_delegates(
        {
            "delegates": [
                {
                    "name": "worker.run",
                    "description": "Execute a task",
                    "agent": {
                        "factory": "robouse_rsi.orchestration.agents.scripted:ScriptedAgent",
                        "settings": {
                            "steps": [{"tool": "robot.execute_chunk", "arguments": {"count": 2}}]
                        },
                        "allowed_tools": ["robot.execute_chunk"],
                    },
                }
            ]
        },
        Services(),
        tools,
        RobotCapabilities(world, world),
    )
    _, handler = tools.resolve(ToolCall("delegate", "worker.run", {"task": "Move"}))
    result = handler(
        {"task": "Move"},
        ToolExecutionContext("delegate", world.get_obs(), lambda: True, lambda _: None),
    )
    assert result.status == "cancelled" and result.executed_steps == world.step == 0
    assert result.data["decisions"] == 0


def test_invalid_evaluator_output_cannot_drive_recovery():
    from robouse_rsi.core.decisions import DecisionInput, ToolOutcome, ToolResult

    world = World()
    _, tools = build(world, Script([]))
    workflow = VerifiedAgentWorkflow()
    workflow.configure_verification(SimpleNamespace(verify=lambda *a, **kw: {"verdict": "success"}))
    feedback = ToolResult(
        ToolCall("move", "robot.execute_chunk"),
        ToolOutcome("completed"),
        world.get_obs(),
        world.get_obs(),
    )
    request = DecisionInput(
        world.get_obs(), capabilities=tools.specifications(), feedback=(feedback,)
    )
    with pytest.raises(ValueError, match="assessment"):
        workflow.prepare_decision(request, {})
    assert workflow.verifications == []


@pytest.mark.parametrize(
    "name",
    [
        "orchestration_code_agent",
        "context_model_selection",
        "evaluation_code_verifier",
        "orchestration_delegation",
    ],
)
def test_extension_examples_validate_before_starting_services(name):
    from robouse_rsi.runtime.launch.method import run_method

    result = run_method(asset_file(f"robouse_rsi/methods/examples/{name}.yaml"), None, dry_run=True)
    assert result["execution"] == "not_started"
    assert result["composition"]["roles"]


def test_alias_sections_cannot_configure_the_same_runtime_context_builder(tmp_path):
    factory = "robouse_rsi.context.selection.model:ModelHistoryContextBuilder"
    with pytest.raises(ValueError, match="both configure"):
        prepare_method(
            child(
                tmp_path,
                "example",
                components={
                    "context_manager": {
                        "implementation": "model",
                        "protocol": "direct",
                        "context": {"factory": factory, "role": "operator"},
                    },
                    "executor": {"execution": {"context_builder": {"factory": factory}}},
                },
                roles={"context": ["history", "context_manager"]},
            )
        )
