"""Behavioral checks for memory-guided execution and experience publication."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from external_assets import asset_file

from robouse_rsi.context.knowledge.corpus import CorpusAccess, ExperienceCorpus
from robouse_rsi.context.memory.tool_memory import ToolMemory
from robouse_rsi.context.protocols.layered_files import render_document
from robouse_rsi.context.selection.recent import RecentInteractionView
from robouse_rsi.core.decisions import ToolCall, ToolExecutionContext, ToolOutcome, ToolResult
from robouse_rsi.core.types import Action, ActionChunk, EpisodeResult, ExecutionReceipt, Observation
from robouse_rsi.evaluation.detection.grasp_stop import LiftGraspStop
from robouse_rsi.execution.actions.capabilities import PolicyBinding, RobotCapabilities
from robouse_rsi.execution.skills.policy import register_policy_skill
from robouse_rsi.execution.tools.capabilities import CapabilityRegistry
from robouse_rsi.orchestration.workflows.exploration import ExplorationWorkflow


def note(cell, body="Observed contact before lifting", **extra):
    return render_document(
        {
            "id": "contact",
            "scope": "global",
            "kind": "primitive",
            "title": "Contact",
            "applies_when": "A grasp is attempted",
            "confidence": "single-shot",
            "evidence": {"cells": [cell], "attempts": 1},
            **extra,
        },
        body,
    )


def test_memory_permissions_and_symlinks(tmp_path):
    root, output = tmp_path / "memory", tmp_path / "run"
    root.mkdir()
    output.mkdir()
    access = CorpusAccess(ExperienceCorpus(root), output)
    access.write("output/a.txt", "audit")
    assert access.read("output/a.txt")["content"] == "audit"
    for path in ("memory/global/new.md", "output/../secret", str(tmp_path / "secret")):
        with pytest.raises(PermissionError):
            access.write(path, "bad")
    (output / "escape").symlink_to(root, target_is_directory=True)
    with pytest.raises(PermissionError):
        access.write("output/escape/global/a.md", "bad")
    writable = CorpusAccess(access.corpus, output, mode="explore", cell="task_s0")
    writable.write("memory/_internal/inbox/task_s0/new.md", note("task_s0"))
    with pytest.raises(PermissionError):
        writable.read("memory/_internal/inbox/task_s1/new.md")


def test_publish_conflict_and_idempotence(tmp_path):
    corpus = ExperienceCorpus(tmp_path / "memory")
    output = tmp_path / "run"
    output.mkdir()
    for cell, body in (("task_s0", "first"), ("task_s1", "different")):
        access = CorpusAccess(corpus, output, mode="explore", cell=cell)
        access.write(f"memory/_internal/inbox/{cell}/new_contact.md", note(cell, body))
        result = corpus.publish(cell, output, solved=False)
    published = corpus.path("global/contact.md").read_text()
    assert "first" in published and "different" not in published
    assert len(result["conflicts"]) == 1 and result["evidence"]
    snapshot = corpus.snapshot()
    corpus.publish("task_s1", output, solved=False)
    assert corpus.snapshot() == snapshot
    assert corpus.entries()[0].scope.level == "global"


def test_task_recipe_only_published_for_actual_success(tmp_path):
    corpus = ExperienceCorpus(tmp_path / "memory")
    run = tmp_path / "run"
    run.mkdir()
    (run / "task_s0.json").write_text('{"claimed_success":true}')
    (run / "task_s0_recipe.jsonl").write_text('{"action":"pick"}\n')
    assert not corpus.publish("task_s0", run, solved=False)["task"]
    assert corpus.publish("task_s0", run, solved=True)["task"]
    assert not corpus.publish("task_s0", run, solved=True)["task"]
    snapshot = corpus.snapshot()
    corpus.path("task-specific/task_s0.json").write_text("{}")
    with pytest.raises(ValueError, match="snapshot"):
        corpus.verify(snapshot)


def test_invalid_draft_is_retained(tmp_path):
    corpus = ExperienceCorpus(tmp_path / "memory")
    inbox = corpus.path("_internal/inbox/task_s0")
    inbox.mkdir(parents=True)
    (inbox / "bad.md").write_text("no frontmatter")
    result = corpus.publish("task_s0", tmp_path, solved=False)
    assert result["skipped"] and (inbox / "bad.md").exists()


def obs(step, z, grip):
    return Observation("pick up", step, robot_state={"pose": [0, 0, z], "grip": [grip]})


def test_descent_alone_never_counts_as_lift():
    detector = LiftGraspStop({"arm": {"pose": "pose", "gripper": "grip"}})
    assert not detector.update(obs(0, 1.0, 1.0))
    assert not detector.update(obs(1, 0.9, 0.1))
    assert detector.update(obs(2, 0.95, 0.1))


def test_policy_skill_discards_remaining_chunk_at_grasp():
    class World:
        step = 0
        frames = [(1.0, 1.0), (0.9, 0.2), (0.95, 0.2), (0.96, 1.0)]

        def observe(self, env):
            return obs(self.step, *self.frames[self.step])

        def episode_done(self, env):
            return False

        def execute(self, env, chunk):
            self.step += 1
            return ExecutionReceipt(1, 1, "completed", final_step=self.step)

    world = World()
    resets = []
    policy = PolicyBinding(
        lambda observation, instruction: ActionChunk((Action("arm", "move"),) * 3),
        lambda: resets.append(True),
    )
    robot = RobotCapabilities(world, world, policies={"pi05": policy})
    registry = CapabilityRegistry()
    definition = {
        "name": "pick",
        "policy": "pi05",
        "stop": {"arms": {"arm": {"pose": "pose", "gripper": "grip"}}},
    }
    register_policy_skill(registry, robot, definition)
    _, handler = registry.resolve(ToolCall("pick-1", "pick", {"prompt": "pick scissors"}))
    result = handler(
        {"prompt": "pick scissors"},
        ToolExecutionContext("pick-1", world.observe(world), lambda: False, lambda _: None),
    )
    assert world.step == result.executed_steps == 2
    assert result.data["grasp_detected"] and len(resets) == 2


def test_recent_retains_whole_interactions_and_full_store():
    memory = ToolMemory(RecentInteractionView(1))
    for i in range(3):
        memory.append(
            ToolResult(
                ToolCall(str(i), "move", {}),
                ToolOutcome("completed", 1),
                obs(i, 1, 1),
                obs(i + 1, 1, 1),
            )
        )
    context = str(memory.context(obs(3, 1, 1)))
    assert len(memory.units()) == 3 and "move" in context
    assert len(memory.selection.build(memory.units(), 3, memory.episode_id).entries) > 0


def test_outer_flow_uses_environment_verdict():
    events = []

    class Context:
        def cancelled(self):
            return False

        def attempt(self, index):
            events.append(("attempt", index))
            return SimpleNamespace(verdict=EpisodeResult(index == 1, 1, "finished"))

        def reflect(self, attempt):
            events.append(("reflect", attempt.verdict.success))

        def publish(self, attempt):
            events.append(("publish", attempt.verdict.success))

        def finish(self, attempts):
            return attempts

    result = ExplorationWorkflow(attempts=3).run(Context())
    assert len(result) == 2
    assert events == [
        ("attempt", 0),
        ("reflect", False),
        ("publish", False),
        ("attempt", 1),
        ("reflect", True),
        ("publish", True),
    ]


def test_robodojo_live_flag_is_not_success():
    from robouse_rsi.integrations.benchmarks.codecs.robodojo import RoboDojoCodec

    env = SimpleNamespace(
        success=[True],
        end_flag=[False],
        take_action_cnt=[0],
        reward_manager=SimpleNamespace(get_reward=lambda **kw: [0.0]),
    )
    assert not RoboDojoCodec().result(env).success
    env.reward_manager.get_reward = lambda **kw: [1.0]
    assert RoboDojoCodec().result(env).success


def test_reward_predicates_registered_after_each_reset():
    from robouse_rsi.integrations.benchmarks.codecs.robodojo import RoboDojoCodec

    calls = []
    env = SimpleNamespace(
        reset=lambda **kw: calls.append("reset"),
        run_reward=lambda: calls.append("reward"),
        get_score=lambda: calls.append("score"),
    )
    codec = RoboDojoCodec()
    codec.reset(env, seed=[0])
    codec.reset(env, seed=[0])
    assert calls == ["reset", "reward", "score", "reset", "reward", "score"]


def test_rejected_native_action_is_not_counted():
    from robouse_rsi.integrations.benchmarks.codecs.robodojo import RoboDojoCodec

    env = SimpleNamespace(
        take_action_cnt=[0], is_episode_end=lambda: False, take_action=lambda payload: None
    )
    receipt = RoboDojoCodec().execute(env, ActionChunk((Action("arm", "native", {}),)))
    assert receipt.executed == 0


def test_grounded_replay_relocalizes_and_uses_relative_offset():
    import numpy as np

    from robouse_rsi.core.decisions import Capability, DecisionInput
    from robouse_rsi.orchestration.agents.grounded_plan import GroundedPlanAgent
    from robouse_rsi.robotics.perception.mask_anchor import ANCHOR_METHOD, mask_geometry

    plan = {
        "version": 2,
        "task": "pick",
        "anchors": {
            "cup": {
                "query": "cup",
                "method": ANCHOR_METHOD,
                "refine_camera": None,
                "min_score": 0.2,
            }
        },
        "actions": [
            {
                "action": "move_to",
                "arguments": {"arm": "right"},
                "anchor": "cup",
                "offset": [0, 0, 0.1],
            }
        ],
    }
    capabilities = tuple(
        Capability(name, name, {"type": "object"})
        for name in ("segment", "back_project", "move_to")
    )
    agent = GroundedPlanAgent(plan, task="pick")
    observation = Observation("pick", 0)
    feedback, calls = (), []
    for _ in range(8):
        decision = agent.decide(
            DecisionInput(observation, capabilities=capabilities, feedback=feedback)
        )
        if decision.kind == "finish":
            break
        call = decision.calls[0]
        calls.append(call)
        if call.name == "segment":
            data = {"found": True, **mask_geometry(np.ones((2, 2)))}
        elif call.name == "back_project":
            data = {"world_xyz": [1 if len(calls) < 4 else 2, 0, 0]}
        else:
            assert call.arguments["xyz"] == [2, 0, 0.1]
            data = {"reached": True}
        feedback = (
            ToolResult(call, ToolOutcome("completed", data=data), observation, observation),
        )
    assert [c.name for c in calls] == [
        "segment",
        "back_project",
        "segment",
        "back_project",
        "move_to",
    ]
    assert decision.kind == "finish"


def test_grounded_plan_rejects_absolute_waypoints_before_motion():
    from robouse_rsi.core.decisions import Capability
    from robouse_rsi.orchestration.agents.grounded_plan import validate_plan
    from robouse_rsi.robotics.perception.mask_anchor import ANCHOR_METHOD

    plan = {
        "version": 2,
        "task": "pick",
        "anchors": {
            "cup": {
                "query": "cup",
                "method": ANCHOR_METHOD,
                "refine_camera": None,
                "min_score": 0.2,
            }
        },
        "actions": [
            {
                "action": "move_to",
                "arguments": {"xyz": [1, 2, 3]},
                "anchor": "cup",
                "offset": [0, 0, 0.1],
            }
        ],
    }
    tools = tuple(
        Capability(name, name, {"type": "object"})
        for name in ("segment", "back_project", "move_to")
    )
    with pytest.raises(ValueError, match="relative"):
        validate_plan(plan, tools)


def test_strict_schema_roundtrip_optional_nested_tool_arguments():
    import jsonschema

    from robouse_rsi.integrations.providers.strict_schema import decode_strict, strict_schema

    schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "name": {"type": "string", "enum": ["pick"]},
            "arguments": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "prompt": {"type": "string"},
                    "count": {"type": "integer"},
                    "nullable": {"type": ["string", "null"]},
                },
                "required": ["count"],
            },
        },
        "required": ["name", "arguments"],
    }
    wire = strict_schema(schema)
    output = {"name": "pick", "arguments": {"prompt": None, "count": 2, "nullable": None}}
    jsonschema.validate(output, wire)
    decoded = decode_strict(output, schema)
    jsonschema.validate(decoded, schema)
    assert decoded == {"name": "pick", "arguments": {"count": 2, "nullable": None}}
    assert schema["properties"]["arguments"]["required"] == ["count"]


def exploration_fixture(tmp_path, reflect):
    import re

    from robouse_rsi.core.services import AdapterRegistry
    from robouse_rsi.runtime.services.objects import ObjectAdapter

    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "MEMORY.md").write_text("Fresh corpus")
    world = {"step": 0, "attempt": 0}
    reads = []

    def observe(_=None):
        return Observation("pick", world["step"])

    def reset(_):
        world["step"] = 0
        world["attempt"] += 1

    def execute(chunk):
        world["step"] += len(chunk.actions)
        return ExecutionReceipt(
            len(chunk.actions), len(chunk.actions), "completed", final_step=world["step"]
        )

    def generate(payload, **options):
        if "reflection" in options["directory"]:
            assert reflect, "Disabled summarization called the model"
            cell = re.search(r"Current cell: ([^.]+)\.", payload["prompt"]).group(1)
            return {
                "drafts": [{"filename": "contact.md", "content": note(cell)}],
                "summary": "Two steps observed",
            }
        turn = int(Path(options["directory"]).name.split("-")[-1])
        if turn == 1:
            name, args = "read_text_file", {"path": "memory/MEMORY.md"}
        else:
            reads.append(payload["prompt"])
            name, args = "policy.run", {"policy": "vla", "instruction": "pick", "max_steps": 2}
        return {
            "kind": "call",
            "calls": [{"name": name, "arguments": args}],
            "result": None,
            "note": "test",
        }

    registry = AdapterRegistry()
    registry.register("test_model", lambda spec: ObjectAdapter({"generate": generate}))
    registry.register(
        "test_policy",
        lambda spec: ObjectAdapter(
            {"reset": lambda _: None, "predict_actions": lambda _: [{"value": [1]}]}, exclusive=True
        ),
    )
    registry.register(
        "test_env",
        lambda spec: ObjectAdapter(
            {
                "reset": reset,
                "observe": observe,
                "execute": execute,
                "episode_done": lambda _: world["step"] >= 2,
                "result": lambda _: EpisodeResult(world["attempt"] >= 2, world["step"], "finished"),
                "action_schema": lambda _: {},
            },
            exclusive=True,
            read_operations=("observe", "episode_done", "result", "action_schema"),
        ),
    )
    config = {
        "cell": "task_s0",
        "method": {"name": "exploration", "settings": {"attempts": 2, "reflect": reflect}},
        "run": {
            "services": {
                "env": {"adapter": "test_env"},
                "model": {"adapter": "test_model"},
                "policy": {"adapter": "test_policy"},
            },
            "bindings": {
                "environment": {
                    "service": "env",
                    "operations": [
                        "reset",
                        "observe",
                        "execute",
                        "episode_done",
                        "result",
                        "action_schema",
                    ],
                },
                "operator": {"service": "model", "operation": "generate"},
                "vla": {"service": "policy", "operations": ["reset", "predict_actions"]},
            },
            "agent": {
                "role": "operator",
                "policy": {
                    "instructions": "test",
                    "allowed_tools": ["read_text_file", "policy.run"],
                },
            },
            "policies": {"vla": {"role": "vla"}},
            "experience": {"root": str(corpus), "mode": "explore", "cell": "task_s0"},
            "max_decisions": 4,
        },
    }
    return config, registry, corpus, reads, world


class MixedEvidenceLearner:
    def __init__(self, *, services):
        pass

    def extract(self, evidence, *, cell, **options):
        return {
            "drafts": [
                {"filename": "contact.md", "content": note(cell)},
                {"filename": "unobserved.md", "content": note("other_attempt")},
            ],
            "summary": "Two proposed notes",
        }


def test_invalid_custom_learner_batch_writes_no_drafts(tmp_path):
    from robouse_rsi.config.exploration import validate_exploration
    from robouse_rsi.orchestration.campaign.exploration import ExplorationRunner
    from robouse_rsi.runtime.services import ServiceRuntime

    config, registry, corpus, _, _ = exploration_fixture(tmp_path, reflect=True)
    config["distiller"] = {"factory": f"{__name__}:MixedEvidenceLearner"}
    _, definitions, bindings = validate_exploration(config)
    with ServiceRuntime(definitions, bindings, registry) as services:
        runner = ExplorationRunner(config, services, tmp_path / "run")
        with pytest.raises(ValueError, match="observed cell"):
            runner.run()
    assert not list((corpus / "_internal/inbox").rglob("*.md"))


@pytest.mark.parametrize("reflect", [True, False])
def test_full_exploration_reuses_services_and_publishes_only_successful_recipe(tmp_path, reflect):
    from robouse_rsi.config.exploration import validate_exploration
    from robouse_rsi.orchestration.campaign.exploration import ExplorationRunner
    from robouse_rsi.runtime.services import ServiceRuntime

    config, registry, corpus, reads, _ = exploration_fixture(tmp_path, reflect)
    _, definitions, bindings = validate_exploration(config)
    with ServiceRuntime(definitions, bindings, registry) as services:
        result = ExplorationRunner(config, services, tmp_path / "run").run()
    assert result["success"] and len(result["attempts"]) == 2
    assert "Fresh corpus" in reads[0]
    assert ("Contact" in reads[1]) is reflect
    assert not (corpus / "task-specific/task_s0_a0.json").exists()
    assert (corpus / "task-specific/task_s0_a1.json").exists()
    from robouse_rsi.evaluation.records.experiments import events

    saved = events(tmp_path / "run", episode_id="episode_001", category="runtime", resolve=True)
    assert any(r["event"] == "memory.appended" and r["data"]["trace"] for r in saved)
    assert (tmp_path / "run/products/task_s0_a1/task_s0_a1_recipe.jsonl").exists()
    assert not (tmp_path / "run/task_s0_a1").exists()


@pytest.mark.parametrize("summarize", [True, False])
def test_harness_recipe_runs_exploration_freezes_and_reuses_experience(
    tmp_path, monkeypatch, summarize
):
    from robouse_rsi.config.method import PreparedMethod
    from robouse_rsi.methods.harness_vla.campaign import prepare
    from robouse_rsi.orchestration.campaign.runner import CampaignRunner

    config, registry, _, reads, world = exploration_fixture(tmp_path, summarize)
    monkeypatch.setattr("robouse_rsi.runtime.services.builtin_registry", lambda: registry)
    recipe = prepare(
        PreparedMethod("agent", ("agent",), "--config", config["run"]),
        explore_before_execute=True,
        summarize_experience=summarize,
        attempts=2,
        distiller_role="operator",
    )
    campaign = CampaignRunner(recipe.config, tmp_path / "campaign")
    result = campaign.run()
    assert result["status"] == "completed"
    assert result["evaluation"]["successes"] == 1
    assert world["attempt"] == 3
    frozen = tmp_path / "campaign/knowledge/experience/frozen"
    files = list(frozen.rglob("*"))
    assert any(p.suffix == ".jsonl" for p in files)
    assert (frozen / "global/contact.md").exists() is summarize
    # The new trial reads the frozen corpus, not the exploration conversation.
    assert ("Contact" in reads[-1]) is summarize
    campaign.knowledge.verify("experience")


def test_reference_memory_and_projection_golden_values():
    """Expected results were generated from pinned upstream functions, not this port."""
    import json

    import numpy as np

    from robouse_rsi.context.protocols.layered_files import LayeredFileProtocol
    from robouse_rsi.integrations.benchmarks.control.dual_arm_primitives import back_project

    fixture = json.loads((asset_file("tests/fixtures/rpent_reference.json")).read_text())
    for item in fixture["merges"]:
        assert LayeredFileProtocol().merge_evidence(item["old"], item["new"]) == item["expected"]
    for item in fixture["back_project"]:
        camera = {key: np.array(value) for key, value in item["camera"].items()}
        primitives = SimpleNamespace(_last_obs={"vision": {"cam_head": camera}})
        assert back_project(primitives, None, item["row"], item["col"]).data == item["expected"]


def test_evidence_attaches_images_once_and_preserves_camera_references():
    import json

    import numpy as np

    from robouse_rsi.context.assembly.evidence import encode_evidence

    frame = np.zeros((4, 4, 3), dtype=np.uint8)
    observation = {
        "step": 2,
        "instruction": "pick",
        "robot_state": {"z": 1},
        "images": {"left": frame, "right": frame.copy()},
    }
    value, images = encode_evidence({"current": observation, "tool_result": observation})
    assert len(images) == 1
    assert value["current"]["images"] == {
        "left": {"attachment_index": 1},
        "right": {"attachment_index": 1},
    }
    assert value["tool_result"] == value["current"]
    assert len(json.dumps(value)) < 600


def test_host_resource_paths_do_not_depend_on_simulator_working_directory(tmp_path):
    from robouse_rsi.config.agent_paths import resolve_agent_paths

    config = {
        "run": {
            "experience": {"root": "data/memory"},
            "services": {
                "policy": {
                    "adapter": "local_policy",
                    "settings": {
                        "python": ".venvs/pi05/bin/python",
                        "model_settings": {"weights": "data/weights"},
                    },
                }
            },
        }
    }
    resolved = resolve_agent_paths(config, tmp_path)
    assert resolved["run"]["experience"]["root"] == str(tmp_path / "data/memory")
    assert resolved["run"]["services"]["policy"]["settings"]["model_settings"]["weights"] == str(
        tmp_path / "data/weights"
    )
    assert config["run"]["experience"]["root"] == "data/memory"


def test_artifacts_are_lossless_and_deduplicate_camera_pixels(tmp_path):
    import json

    import numpy as np

    from robouse_rsi.runtime.artifacts import ArtifactStore

    store = ArtifactStore(tmp_path)
    frame = np.arange(32 * 32 * 3, dtype=np.uint8).reshape(32, 32, 3)
    value = {"before": frame, "after": frame.copy()}
    store.write("observation.json", value)
    saved = json.loads((tmp_path / "observation.json").read_text())
    assert saved["before"] == saved["after"]
    assert len(list((tmp_path / "arrays").iterdir())) == 1
    assert (tmp_path / "observation.json").stat().st_size < 500
    assert np.array_equal(store.decode(saved)["before"], frame)


def test_launch_preserves_virtualenv_interpreter_symlink(tmp_path):
    from robouse_rsi.config.launch import LaunchConfig

    executable = tmp_path / "venv/bin/python"
    executable.parent.mkdir(parents=True)
    executable.symlink_to("/usr/bin/python3")
    config = tmp_path / "launch.yaml"
    config.write_text("command: summary\npython: venv/bin/python\n")
    assert LaunchConfig.load(config).python == str(executable)


def test_successful_recipe_keeps_its_external_image_resources(tmp_path):
    import json

    import numpy as np

    from robouse_rsi.runtime.artifacts import ArtifactStore

    corpus = ExperienceCorpus(tmp_path / "corpus")
    run = tmp_path / "run"
    run.mkdir()
    cell = "pick_s0"
    store = ArtifactStore(run)
    image = store.encode(np.zeros((32, 32, 3), dtype=np.uint8))
    (run / f"{cell}.json").write_text("{}")
    (run / f"{cell}_recipe.jsonl").write_text(json.dumps({"image": image}) + "\n")
    report = corpus.publish(cell, run, solved=True)
    assert report["task"] is True
    published = corpus.root / "task-specific"
    restored = ArtifactStore(published).decode(image)
    assert restored.shape == (32, 32, 3)
    assert "task-specific/" + image["array_artifact"] in corpus.snapshot()["files"]


def test_invalid_yaml_draft_is_reported_without_deleting_it(tmp_path):
    corpus = ExperienceCorpus(tmp_path / "corpus")
    path = corpus.path("_internal/inbox/cell/broken.md")
    path.parent.mkdir(parents=True)
    path.write_text("---\nevidence: [\n---\nbody")
    report = corpus.publish("cell", tmp_path / "run", solved=False)
    assert len(report["skipped"]) == 1
    assert path.exists()
