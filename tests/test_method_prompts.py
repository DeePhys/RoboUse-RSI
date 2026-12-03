import importlib
import json
from types import SimpleNamespace

import pytest
from external_assets import asset_file

from robouse_rsi.config.execution.policies.action_dialogue import DialogueConfig
from robouse_rsi.config.method import load_method, prepare_method
from robouse_rsi.config.prompt_sources import render_prompt
from robouse_rsi.methods.catalog import METHODS_ROOT, create
from robouse_rsi.runtime.launch.method import run_method


def test_relative_documents_keep_their_declaring_directory_through_inheritance(tmp_path):
    parent = tmp_path / "parent"
    parent.mkdir()
    (parent / "controller.md").write_text("Parent guidance")
    (parent / "settings.yaml").write_text(
        json.dumps(
            {
                "extends": str(asset_file("robouse_rsi/methods/example/settings.yaml")),
                "agent": {"policy": {"instructions_file": "controller.md"}},
            }
        )
    )
    child = tmp_path / "child.json"
    child.write_text(json.dumps({"extends": "parent/settings.yaml"}))
    prepared = prepare_method(child)
    assert prepared.config["agent"]["policy"]["instructions_file"] == str(parent / "controller.md")
    result = run_method(child, lambda _: pytest.fail("dry run dispatched"), dry_run=True)
    assert result


def test_component_document_paths_resolve_before_inline_override(tmp_path):
    fragments = tmp_path / "fragments"
    fragments.mkdir()
    (fragments / "controller.md").write_text("Fragment guidance")
    (fragments / "execution.json").write_text(json.dumps({"prompt_file": "controller.md"}))
    settings = tmp_path / "settings.yaml"
    settings.write_text(
        json.dumps(
            {
                "extends": str(METHODS_ROOT / "pyrua_lean/settings.yaml"),
                "components": {"execution": {"settings_files": ["fragments/execution.json"]}},
            }
        )
    )
    assert prepare_method(settings).config["prompt_file"] == str(fragments / "controller.md")
    (tmp_path / "custom.md").write_text("Local guidance")
    recipe = json.loads(settings.read_text())
    recipe["components"]["execution"]["settings"] = {"prompt_file": "custom.md"}
    settings.write_text(json.dumps(recipe))
    assert prepare_method(settings).config["prompt_file"] == str(tmp_path / "custom.md")


def test_template_preserves_code_and_does_not_recursively_expand_observations(tmp_path):
    source = tmp_path / "controller.md"
    source.write_text('Use {"targets": {"left": 1}}. Observation: {{ observation }}')
    assert render_prompt(str(source), {"observation": "{{missing}}"}).endswith("{{missing}}")
    with pytest.raises(ValueError, match="observation"):
        render_prompt(str(source))


@pytest.mark.parametrize("name", ["robo_icl", "robo_probe"])
def test_bad_prompt_path_fails_before_method_dispatch(name, tmp_path):
    settings = tmp_path / "settings.yaml"
    role = "controller" if name == "robo_icl" else "joint"
    settings.write_text(
        json.dumps(
            {
                "extends": str(METHODS_ROOT / name / "settings.yaml"),
                "components": {"execution": {"settings": {"prompt_files": {role: "missing.md"}}}},
            }
        )
    )
    with pytest.raises(FileNotFoundError, match="missing.md"):
        run_method(settings, lambda _: pytest.fail("invalid method dispatched"), dry_run=True)


def test_icl_prompt_config_reaches_policy_through_worker_environment(tmp_path, monkeypatch):
    from robouse_rsi.methods.robo_icl.policy import ICLAgent
    from robouse_rsi.runtime.launch.icl import _policy_environment

    source = tmp_path / "controller.md"
    source.write_text("Custom ICL guidance.\n{{robot}}\n{{execution}}")
    method = tmp_path / "method.json"
    method.write_text(
        json.dumps(
            {
                "extends": str(METHODS_ROOT / "robo_icl/settings.yaml"),
                "components": {
                    "execution": {"settings": {"prompt_files": {"controller": "controller.md"}}}
                },
            }
        )
    )
    options = prepare_method(method).config["options"]
    args = SimpleNamespace(
        model="test", prompt_files=options["prompt_files"], provider="responses", gpu=0, shots=0
    )
    # Inspect the same environment supplied to the actual policy subprocess.
    env = _policy_environment(
        args,
        profile={},
        data_root=tmp_path,
        results_root=tmp_path,
        run_id="test",
        output=tmp_path,
        effort="high",
        reference=None,
    )
    monkeypatch.setenv("ROBOUSE_RSI_POLICY_PROMPT_FILES", env["ROBOUSE_RSI_POLICY_PROMPT_FILES"])
    monkeypatch.setenv("ASTRA_LOG_DIR", str(tmp_path / "logs"))
    for name in ("ASTRA_HARNESS_CONFIG", "ASTRA_DEMO_MANIFEST", "ROBOUSE_RSI_MEMORY_SELECTOR"):
        monkeypatch.delenv(name, raising=False)
    agent = ICLAgent({"provider": "injected"})
    assert agent.prompt.startswith("Custom ICL guidance.")
    assert "14 numbers" in agent.prompt and "translation norm <= 0.02m" in agent.prompt


def test_copied_probe_uses_local_markdown_in_model_request(tmp_path, monkeypatch):
    from roboprobe_fixtures import _move, _observation, _policy

    import robouse_rsi.methods

    directory = create("custom_probe", source="robo_probe", root=tmp_path)
    monkeypatch.setattr(
        robouse_rsi.methods, "__path__", [str(tmp_path), *robouse_rsi.methods.__path__]
    )
    importlib.invalidate_caches()
    (directory / "prompts/joint.md").write_text("Use custom cautious control.")
    sources = prepare_method(directory / "settings.yaml").config["prompt_files"]
    seen = []
    policy = _policy(
        [_move()], env={"ROBOUSE_RSI_POLICY_PROMPT_FILES": json.dumps(sources)}, seen=seen
    )
    policy.act(_observation())
    assert seen[0]["messages"][0]["content"].startswith("Use custom cautious control.")
    assert "dual ARX X5" in seen[0]["messages"][0]["content"]
    assert seen[0]["tools"][0]["function"]["name"] == "move_joints"


@pytest.mark.parametrize("primitives", ["full", "no-vla"])
def test_pyrualean_template_preserves_generated_contract_and_selected_api(primitives):
    from robouse_rsi.execution.code.presentation.policy import TaskCard
    from robouse_rsi.execution.code.presentation.prompt import build_prompt

    card = TaskCard(
        suite="test",
        task="pick",
        seed=0,
        task_language="Pick the cube",
        object_names=[],
        robot="robodojo_xpl_rgb",
    )
    options = {"budget_s": 120, "max_programs": None, "primitives": primitives}
    before = build_prompt("cells", card, **options)
    after = build_prompt(
        "cells", card, prompt_file="robouse_rsi/methods/pyrua_lean/prompts/controller.md", **options
    )
    assert after == before
    assert "Pick the cube" in after and "persistent Python session" in after


def test_icl_null_source_keeps_default_but_unknown_names_are_rejected():
    from robouse_rsi.methods.robo_icl.prompts.render import control_prompt

    config = DialogueConfig()
    assert control_prompt(config, {"controller": None}) == control_prompt(config)
    with pytest.raises(ValueError, match="prompt_files"):
        control_prompt(config, {"controllre": "anything.md"})


def test_reference_prompt_entries_are_visible_in_recipes():
    for name in (
        "robo_icl",
        "robo_probe",
        "pyrua_lean",
        "hexa_shell",
        "harness_vla",
        "spotter",
        "emerge_policy",
        "embodied_evo",
    ):
        recipe = load_method(METHODS_ROOT / name / "settings.yaml")
        assert "/prompts/" in json.dumps(recipe)
        assert (METHODS_ROOT / name / "prompts").is_dir()


def test_prompt_path_resolution_leaves_tool_parameter_schemas_intact(tmp_path):
    from robouse_rsi.config.documents import resolve_document_paths

    schema = {"type": "object", "properties": {"instructions_file": {"type": "string"}}}
    value = {"tools": {"open_document": {"parameters": schema}}}
    assert resolve_document_paths(value, base=tmp_path) == value


@pytest.mark.parametrize(
    "source",
    [
        "orchestration/supervision/prompts/BRIEF_RT.md",
        "execution/code/cells/prompts/01_rules.md",
        "methods/emerge_policy/prompts/verified_policy.md",
        "orchestration/agents/prompts/libero_hybrid_evaluation.md",
    ],
)
def test_packaged_prompt_paths_resolve_outside_checkout(tmp_path, monkeypatch, source):
    from robouse_rsi.config.documents import resolve_document_paths
    from robouse_rsi.config.prompt_sources import read_prompt
    from robouse_rsi.utils.paths import PACKAGE_ROOT

    monkeypatch.chdir(tmp_path)
    current = f"robouse_rsi/{source}"
    assert resolve_document_paths({"prompt_file": current}, base=tmp_path)["prompt_file"] == current
    assert read_prompt(current) == (PACKAGE_ROOT / source).read_text()
