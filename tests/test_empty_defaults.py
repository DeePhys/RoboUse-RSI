"""Default runs consume interfaces, not bundled demonstrations or task solutions."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from robouse_rsi.config.hexashell import HexaShellConfig
from robouse_rsi.config.shell_profiles import task_prompt


def test_generic_shell_ignores_installed_task_pack_and_runs_commands(tmp_path, monkeypatch):
    from robouse_rsi.execution.tools.shell_protocol import base_commands
    from robouse_rsi.execution.tools.shell_registry import Registry
    from robouse_rsi.integrations.providers.codex_shell import prepare_workspace

    monkeypatch.setenv("ROBOUSE_RSI_TASK_PACK_ROOT", str(tmp_path / "not-downloaded"))
    config = HexaShellConfig()
    registry = Registry(config.source_root, "general_pickup")
    assert registry.descriptors == base_commands()
    assert registry.source["external_prior"] is False
    prepare_workspace(tmp_path / "work", config.source_root)
    assert not (tmp_path / "work/frame.png").exists()
    api = SimpleNamespace(over=False, step=0, commands_used=0, sim_time_left=lambda: 10)
    api.stop = lambda reason: setattr(api, "over", True)
    result, code = registry.execute(api, ["robo", "done"])
    assert code == 0 and api.over and api.step == 0
    assert result["episode_over"]


def test_historical_text_requires_explicit_opt_in(tmp_path):
    (tmp_path / "recipes").mkdir()
    (tmp_path / "tasks/pick").mkdir(parents=True)
    (tmp_path / "recipes/pick.md").write_text("SENTINEL_SAVED_SOLUTION")
    (tmp_path / "tasks/pick/notes.md").write_text("SENTINEL_PAST_EXPERIENCE")
    for root in (None, tmp_path):
        prompt = task_prompt(root, "pick", "Pick the current target.")
        assert "SENTINEL" not in prompt and "Pick the current target." in prompt
    explicit = task_prompt(tmp_path, "pick", "Pick it.", use_reference_notes=True)
    assert "SENTINEL_SAVED_SOLUTION" in explicit and "SENTINEL_PAST_EXPERIENCE" in explicit
    with pytest.raises(ValueError, match="source_root"):
        HexaShellConfig(use_reference_notes=True)


def test_empty_bank_reads_without_creating_seed_memories(tmp_path, monkeypatch):
    from robouse_rsi.cli.memory_commands import select
    from robouse_rsi.context.memory.ingestion.experience import load_experiences

    root = tmp_path / "bank"
    monkeypatch.setenv("MEMORY_BANK", str(root))
    assert select(["--instruction", "pick a mug"]) == 0
    assert load_experiences(root) == () and not root.exists()


def test_supervision_preflight_accepts_empty_default_but_checks_explicit_bank(tmp_path):
    from robouse_rsi.config.runtime import Settings
    from robouse_rsi.runtime.validation.supervision import REQUIRED_FILES, preflight

    for name in (*REQUIRED_FILES, "robouse_rsi/config/prompts/BRIEF_RT.md"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    for family in ("pi05", "robotwin"):
        result = preflight(Settings(repo_root=tmp_path, family=family), {"SCREEN": "0"})
        assert result["ok"] and result["checks"][-1]["lessons"] == 0
    assert not (tmp_path / "data").exists()  # read-only checks do not initialize storage
    result = preflight(
        Settings(repo_root=tmp_path), {"SCREEN": "0", "MEMORY_BANK": str(tmp_path / "typo")}
    )
    assert not result["ok"]


def test_distributed_data_contains_no_memory_bank_or_score_records():
    root = Path(__file__).parents[1] / "robouse_rsi"
    assert not (root / "memory/banks").exists()
    references = root / "config/references/roboprobe"
    assert {p.name for p in references.glob("*.json")} == {"smoke.json"}
    assert not json.loads((references / "smoke.json").read_text())["official_subset"]


def test_new_corpus_initialization_cannot_override_a_pinned_snapshot():
    from robouse_rsi.config.experience import validate_experience

    validate_experience({"root": "data/memory/new", "initialize_empty": True})
    with pytest.raises(ValueError, match="pinned"):
        validate_experience({"root": "data/memory/new", "initialize_empty": True, "snapshot": {}})
