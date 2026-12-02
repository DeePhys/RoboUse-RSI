"""Optional recipe slots, inheritance and the published configuration examples."""

import json

import pytest
from external_assets import asset_file

from robouse_rsi.config.method import load_method, prepare_method
from robouse_rsi.methods.catalog import METHODS_ROOT
from robouse_rsi.runtime.launch.method import run_method
from robouse_rsi.utils.paths import external_assets


def write(path, value):
    path.write_text(json.dumps(value))
    return path


def test_blank_template_loads_but_cannot_start_a_run():
    recipe = load_method(METHODS_ROOT / "template.yaml")
    assert recipe == {"schema_version": 1}
    with pytest.raises(ValueError, match="runnable method"):
        prepare_method(METHODS_ROOT / "template.yaml")


def test_null_sections_allow_the_same_recipe_with_or_without_inheritance(tmp_path):
    recipe = {
        "schema_version": 1,
        "runtime": {
            "kind": "agent",
            "command": ["agent"],
            "config_option": "--config",
            "config_file": str(asset_file("robouse_rsi/methods/example/runtime.yaml")),
        },
        "agent": None,
        "assembly": None,
        "components": dict.fromkeys(
            ("workflow", "memory", "execution", "verification", "learning")
        ),
    }
    standalone = prepare_method(write(tmp_path / "standalone.json", recipe))
    recipe["extends"] = str(METHODS_ROOT / "template.yaml")
    inherited = prepare_method(write(tmp_path / "inherited.json", recipe))
    assert standalone == inherited
    recipe["components"] = None
    assert prepare_method(write(tmp_path / "empty.json", recipe)) == inherited


def test_empty_object_retains_settings_while_null_removes_them(tmp_path):
    parent = write(
        tmp_path / "parent.json",
        {
            "schema_version": 1,
            "components": {
                "workflow": {
                    "factory": "robouse_rsi.orchestration.workflows.window_supervision:WindowSupervisionWorkflow",
                    "settings": {"screening": True, "screen_every": 3},
                }
            },
        },
    )
    empty = load_method(
        write(
            tmp_path / "empty.json",
            {"extends": str(parent), "components": {"workflow": {"settings": {}}}},
        )
    )
    cleared = load_method(
        write(
            tmp_path / "cleared.json",
            {"extends": str(parent), "components": {"workflow": {"settings": None}}},
        )
    )
    from robouse_rsi.orchestration.registry import builtin_workflows

    def workflow(recipe):
        spec = recipe["components"]["workflow"]
        return builtin_workflows().build(
            {"name": spec["factory"], "settings": spec.get("settings", {})},
            context_kind="window_supervision",
        )

    assert workflow(empty).screen_every == 3
    assert workflow(cleared).screen_every == 1


def test_null_does_not_erase_false_empty_lists_or_backend_nullable_values(tmp_path):
    path = write(
        tmp_path / "settings.yaml",
        {
            "schema_version": 1,
            "assembly": None,
            "agent": {"role": None, "kind": None, "policy": None},
            "components": {
                "memory": {
                    "factory": "robouse_rsi.methods.robo_probe.memory:HistorySelection",
                    "experience": None,
                    "knowledge": None,
                    "settings_files": None,
                    "settings": {"keep": None, "skip": [], "retain_latest": False},
                }
            },
        },
    )
    from robouse_rsi.context.selection.factory import build_index_selector

    spec = load_method(path)["components"]["memory"]
    assert spec["settings"] == {"keep": None, "skip": [], "retain_latest": False}
    selector = build_index_selector(spec)
    assert selector.select_indices([{}, {}, {}]) == [0, 1, 2]
    assert selector.retain_latest is False


def test_null_inline_settings_keep_values_loaded_from_file(tmp_path):
    write(tmp_path / "budget.json", {"max_decisions": 3})
    recipe = load_method(
        write(
            tmp_path / "recipe.json",
            {
                "schema_version": 1,
                "components": {"execution": {"settings_files": ["budget.json"], "settings": None}},
            },
        )
    )
    assert recipe["components"]["execution"]["settings"] == {"max_decisions": 3}


@pytest.mark.parametrize("extra", [{"typo": None}, {"components": {"memroy": None}}])
def test_null_cannot_hide_an_unknown_field(tmp_path, extra):
    with pytest.raises(ValueError, match="Unknown method"):
        load_method(write(tmp_path / "bad.json", {"schema_version": 1, **extra}))


def test_null_component_does_not_silently_disable_runtime_defaults(tmp_path):
    parent = write(
        tmp_path / "runtime.json",
        {
            "memory": {"strategy": "recent", "count": 4},
        },
    )
    recipe = write(
        tmp_path / "settings.yaml",
        {
            "schema_version": 1,
            "runtime": {
                "kind": "agent",
                "command": ["agent"],
                "config_option": "--config",
                "config_file": str(parent),
            },
            "components": {"memory": None},
        },
    )
    assert prepare_method(recipe).config["memory"] == {"strategy": "recent", "count": 4}


@pytest.mark.parametrize(
    "path",
    sorted((external_assets() / "robouse_rsi/methods/examples").glob("*.yaml")),
    ids=lambda p: getattr(p, "stem", "external"),
)
def test_documented_examples_validate_without_running_services(path):
    def forbidden(args):
        pytest.fail(f"Example dry-run dispatched a real run: {args}")

    result = run_method(path, forbidden, dry_run=True)
    assert result["execution"] == "not_started"


def test_examples_reach_the_intended_runtime_mechanisms():
    def config(name):
        return prepare_method(asset_file(f"robouse_rsi/methods/examples/{name}.yaml")).config

    from robouse_rsi.context.selection.factory import build_index_selector

    indices = build_index_selector(config("context_indices")["memory_selector"])
    assert indices.select_indices([{}] * 9) == [0, 6, 8]
    anchors = config("context_anchors")["options"]
    assert anchors["shots"] == 1 and anchors["memory_capacity"] == 6
    assert json.loads(anchors["memory_selector"])["settings"]["count"] == 6
    recent = config("context_recent")
    assert "verification" not in recent and "assembly" not in recent
    assert recent["memory"]["selector"]["settings"]["count"] == 3
    policy = config("orchestration_prompt")["agent"]["policy"]
    assert "instructions_file" not in policy and policy["instructions"]
    learning = config("learning_exploration")
    assert [stage["name"] for stage in learning["stages"]] == ["explore", "freeze", "execute"]
    readonly = config("context_readonly_knowledge")
    assert readonly["code_session"]["phase"] == "test"
    assert "knowledge_root" not in readonly["code_session"]
    assert readonly["knowledge"]["access"] == "read"
    assert readonly["agent"]["policy"]["allowed_tools"] == ["python.execute", "knowledge.read"]
