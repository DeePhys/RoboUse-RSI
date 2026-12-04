import json
from copy import deepcopy
from importlib import import_module
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest
from external_assets import asset_file

from robouse_rsi.config.orchestration.campaign import load_campaign, validate_campaign
from robouse_rsi.orchestration.campaign.runner import CampaignRunner, run_campaign


def example():
    return load_campaign(asset_file("robouse_rsi/config/embodied_evo.campaign.yaml"))


class FixtureExecutor:
    """Deterministic executor fixture, not a simulator or model evaluation."""

    def __init__(self):
        self.calls = []

    def validate(self, config):
        pass

    def run(self, config, directory, *, reset, cancel):
        from robouse_rsi.context.knowledge.workspace import WorkspaceKnowledge

        directory.mkdir(parents=True)
        spec = config["code_session"]
        knowledge = WorkspaceKnowledge(
            spec["knowledge_root"],
            access="write" if spec["phase"] == "playground" else "read",
            frozen_root=spec["frozen_root"],
        )
        self.calls.append((deepcopy(config), knowledge.files()))
        if spec["phase"] == "playground":
            knowledge.write(f"lessons/scene-{len(self.calls)}.md", "Evidence from fixture")
        else:
            with pytest.raises(PermissionError):
                knowledge.write("skills/illegal.py", "pass")
        return {"success": len(self.calls) > 1}


def test_cross_scene_knowledge_and_fresh_test(tmp_path):
    executor = FixtureExecutor()
    runner = CampaignRunner(example(), tmp_path / "campaign", executors={"agent": executor})
    result = runner.run()
    assert result["status"] == "completed"
    assert len(result["trials"]) == 3
    assert [len(files) for _, files in executor.calls] == [0, 1, 2]
    assert executor.calls[0][0]["services"]["environment"]["settings"]["settings"]["task"] == 0
    assert executor.calls[1][0]["services"]["environment"]["settings"]["settings"]["task"] == 1
    assert executor.calls[-1][0]["code_session"]["phase"] == "test"
    assert result["evaluation"] == {
        "trials": 1,
        "scored": 1,
        "unscored": 0,
        "successes": 1,
        "success_rate": 1.0,
    }
    assert len(result["publications"][0]["sources"]) == 2
    assert all(
        "knowledge.freeze" not in c["agent"]["policy"]["allowed_tools"] for c, _ in executor.calls
    )
    with pytest.raises(FileExistsError):
        runner.run()


def test_campaign_redacts_credentials_in_saved_config_and_results(tmp_path):
    sentinel = "synthetic-campaign-marker"

    class Executor(FixtureExecutor):
        def run(self, config, directory, *, reset, cancel):
            assert config["OPENAI_API_KEY"] == sentinel
            directory.mkdir(parents=True)
            return {"success": True, "client_secret": sentinel, "input_tokens": 17}

    stage = {"name": "sample", "executor": "agent", "config": {"OPENAI_API_KEY": sentinel}}
    CampaignRunner({"stages": [stage]}, tmp_path, executors={"agent": Executor()}).run()
    for path in (
        tmp_path / "campaign-config.json",
        tmp_path / "campaign.json",
        tmp_path / "trials/sample-001/trial-result.json",
    ):
        content = path.read_text()
        assert "[REDACTED]" in content and sentinel not in content
    trial = json.loads((tmp_path / "trials/sample-001/trial-result.json").read_text())
    assert trial["result"]["input_tokens"] == 17


def test_dry_run_writes_nothing(tmp_path):
    result = run_campaign(example(), tmp_path / "absent", dry_run=True)
    assert result["execution"] == "not_started"
    assert not (tmp_path / "absent").exists()


@pytest.mark.parametrize(
    "kind",
    ["read_before_freeze", "write_after_freeze", "duplicate", "bad_name", "negative_attempts"],
)
def test_invalid_campaign_rejected(kind):
    cfg = example()
    if kind == "read_before_freeze":
        cfg["stages"][0]["knowledge"]["access"] = "read"
    elif kind == "write_after_freeze":
        cfg["stages"][-1]["knowledge"]["access"] = "write"
    elif kind == "duplicate":
        cfg["stages"][1]["name"] = cfg["stages"][0]["name"]
    elif kind == "bad_name":
        cfg["stages"][0]["name"] = "../outside"
    else:
        cfg["stages"][0]["attempts"] = -1
    with pytest.raises(ValueError):
        validate_campaign(cfg)


def test_empty_knowledge_is_not_transfer_success(tmp_path):
    class Empty(FixtureExecutor):
        def run(self, *a, **k):
            return {"success": True}

    output = tmp_path / "run"
    with pytest.raises(ValueError, match="No Skills"):
        CampaignRunner(example(), output, executors={"agent": Empty()}).run()
    assert json.loads((output / "campaign.json").read_text())["status"] == "error"


def test_cancel_stops_before_freeze_or_next_scene(tmp_path):
    cancel = Event()

    class Cancel(FixtureExecutor):
        def run(self, *a, **k):
            value = super().run(*a, **k)
            cancel.set()
            return value

    result = CampaignRunner(
        example(), tmp_path / "run", executors={"agent": Cancel()}, cancel=cancel
    ).run()
    assert result["status"] == "cancelled"
    assert len(result["trials"]) == 1 and not result["publications"]


def test_test_mutation_is_detected(tmp_path):
    class Tamper(FixtureExecutor):
        def run(self, config, *a, **k):
            result = super().run(config, *a, **k)
            if config["code_session"]["phase"] == "test":
                path = Path(config["code_session"]["frozen_root"]) / "knowledge.json"
                bundle = json.loads(path.read_text())
                bundle["files"]["lessons/fake.md"] = "fake"
                path.write_text(json.dumps(bundle))
            return result

    with pytest.raises(ValueError, match="hash mismatch"):
        CampaignRunner(example(), tmp_path / "run", executors={"agent": Tamper()}).run()


def test_experience_protocol_preserves_published_files_only(tmp_path):
    from robouse_rsi.context.knowledge.publication import CampaignKnowledge

    store = CampaignKnowledge(tmp_path, {"memory": "experience_corpus"})
    root = store.root("memory") / "working"
    (root / "_internal").mkdir(parents=True)
    (root / "MEMORY.md").write_text("Published evidence")
    (root / "global").mkdir()
    (root / "global" / "contact.md").write_text("Observed contact")
    (root / "_internal" / "draft.md").write_text("Not published")
    snapshot = store.freeze("memory")
    assert list(snapshot["files"]) == ["MEMORY.md", "global/contact.md"]
    assert not (store.root("memory") / "frozen" / "_internal").exists()
    store.verify("memory")
    config = {"experience": {"root": "old", "mode": "explore"}}
    store.bind(config, "agent", {"name": "memory", "access": "read"}, tmp_path / "trial")
    assert config["experience"]["mode"] == "evaluate"
    assert config["experience"]["snapshot"]["sha256"] == snapshot["sha256"]


def test_campaign_uses_actual_agent_runtime_and_dialogue_recorder(tmp_path, monkeypatch):
    from robouse_rsi.core.recording import record_evidence
    from robouse_rsi.core.services import BaseAdapter
    from robouse_rsi.core.types import EpisodeResult, Observation
    from robouse_rsi.integrations.registry import AdapterRegistry
    from robouse_rsi.runtime.services.objects import ObjectAdapter

    seen, closed = [], []

    class Model(BaseAdapter):
        operations = frozenset({"generate"})

        def __init__(self):
            self.turn = 0

        def call(self, operation, payload, options, context):
            self.turn += 1
            seen.append(payload["prompt"])
            if self.turn == 1:
                if "knowledge.write" in str(payload["schema"]):
                    call = {
                        "name": "knowledge.write",
                        "arguments": {"path": "lessons/observed.md", "content": "fixture evidence"},
                    }
                else:
                    call = {"name": "knowledge.read", "arguments": {}}
                result = {"kind": "call", "calls": [call], "result": None, "note": ""}
            else:
                result = {
                    "kind": "finish",
                    "calls": [],
                    "result": {"message": "fixture"},
                    "note": "",
                }
            record_evidence("llm", "request.submitted", **payload)
            record_evidence(
                "llm",
                "response.received",
                body={"raw_text": json.dumps(result)},
                usage={"input_tokens": 5, "output_tokens": 3},
            )
            return result

        def close(self):
            closed.append(self)

    registry = AdapterRegistry()
    registry.register("fixture_model", lambda spec: Model())
    registry.register(
        "fixture_env",
        lambda spec: ObjectAdapter(
            {
                "reset": lambda _: None,
                "observe": lambda _: Observation("fixture", 0),
                "execute": lambda _: None,
                "episode_done": lambda _: False,
                "action_schema": lambda _: {},
                "result": lambda _: EpisodeResult(False, 0, "fixture"),
            }
        ),
    )

    import_module(
        "robouse_rsi.runtime.launch.agent"
    )  # Load normal registry before the test override.

    monkeypatch.setattr("robouse_rsi.runtime.services.builtin_registry", lambda: registry)
    cfg = example()
    for stage in cfg["stages"]:
        if "config" in stage:
            stage["config"]["services"]["model"] = {"adapter": "fixture_model"}
            stage["config"]["services"]["environment"] = {"adapter": "fixture_env"}
            stage["config"]["recording"] = {"dataset_root": str(tmp_path / "datasets")}
    result = CampaignRunner(cfg, tmp_path / "campaign").run()
    assert result["evaluation"]["successes"] == 0  # A model finish is not task success.
    assert len(closed) == 3
    assert "fixture evidence" in seen[-1]  # Fresh Test model read the frozen lesson.
    records = list((tmp_path / "campaign" / "trials").glob("*/episodes/episode_000/llm/*.json"))
    assert len(records) == 6
    assert all(json.loads(path.read_text())["usage"]["input_tokens"] == 5 for path in records)
    from robouse_rsi.evaluation.records.live import LiveExperiments

    discovered = LiveExperiments(tmp_path / "campaign").discover()
    assert len(discovered["runs"]) == 3 and not discovered["errors"]


def test_exploration_cells_are_unique_across_stages(tmp_path):
    from robouse_rsi.context.knowledge.publication import CampaignKnowledge

    store = CampaignKnowledge(tmp_path / "knowledge", {"memory": "experience_corpus"})
    cells = []
    for name in ("scene-a-001", "scene-b-001"):
        config = {"cell": "old", "run": {"experience": {"root": "old", "cell": "old"}}}
        store.bind(config, "exploration", {"name": "memory", "access": "write"}, tmp_path / name)
        cells.append(config["cell"])
        assert config["cell"] == config["run"]["experience"]["cell"]
    assert cells == ["scene_a_001", "scene_b_001"]


def test_registered_trial_executor_loads_only_selected_plugin(tmp_path, monkeypatch):
    executor = FixtureExecutor()
    loaded = []

    def entries(*, group, name):
        loaded.append((group, name))
        return [SimpleNamespace(load=lambda: lambda: executor)]

    monkeypatch.setattr("robouse_rsi.orchestration.campaign.runner.entry_points", entries)
    cfg = {"stages": [{"name": "external", "executor": "external", "config": {}}]}
    runner = CampaignRunner(cfg, tmp_path / "run")
    assert runner.executor(cfg["stages"][0]) is executor
    assert loaded == [("robouse_rsi.trial_executors", "external")]


def test_index_alone_is_not_transferable_experience(tmp_path):
    from robouse_rsi.context.knowledge.publication import CampaignKnowledge

    store = CampaignKnowledge(tmp_path, {"memory": "experience_corpus"})
    root = store.root("memory") / "working"
    root.mkdir(parents=True)
    (root / "MEMORY.md").write_text("Empty index")
    with pytest.raises(ValueError, match="No experience"):
        store.freeze("memory")
