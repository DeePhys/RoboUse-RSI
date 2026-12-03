import json
from pathlib import Path
from tempfile import TemporaryDirectory

from robouse_rsi.config.method import prepare_method
from robouse_rsi.utils.plugins import load_factory


def validate_prepared(prepared, path):
    from robouse_rsi.orchestration.registry import builtin_workflows

    config = prepared.config
    if prepared.kind == "agent":
        from robouse_rsi.config.orchestration.agent import validate_config
        from robouse_rsi.orchestration.assembly.agent import validate_workflow_capabilities

        validate_config(config)
        workflow = builtin_workflows().build(config.get("method"), context_kind="agent")
        validate_workflow_capabilities(config, workflow)
    elif prepared.kind == "campaign":
        from robouse_rsi.orchestration.campaign.runner import CampaignRunner

        CampaignRunner(config, path.parent / "validation-only")
    elif prepared.kind == "native_policy":
        from robouse_rsi.config.execution.policies.pyrualean import PyRUALeanConfig
        from robouse_rsi.config.execution.policies.robot_cells import RobotCellsConfig

        loader = PyRUALeanConfig if prepared.command[0] == "pyrualean" else RobotCellsConfig
        loader.load(path)
        builtin_workflows().build(config.get("method"), context_kind="native_policy")
    elif prepared.kind == "window_supervision":
        from robouse_rsi.config.context import review_templates
        from robouse_rsi.config.runtime.services import parse_services
        from robouse_rsi.orchestration.supervision.assembly import validate_extensions

        review_templates(config.get("supervision", {}).get("prompt_files"))
        validate_extensions(config.get("supervision", {}))
        parse_services(config["services"], config["bindings"])
        builtin_workflows().build(config.get("method"), context_kind="window_supervision")
    elif prepared.kind == "motion":
        from robouse_rsi.config.evaluation.roboprobe_batch import load_manifest
        from robouse_rsi.config.prompt_sources import validate_prompt_files

        load_manifest(path)
        if config.get("prompt_files") is not None:
            validate_prompt_files(config["prompt_files"])
        factories = config.get("policy_factories", {})
        if not isinstance(factories, dict) or set(factories) - {"eef", "joint"}:
            raise ValueError("policy_factories supports eef and joint")
        for factory in factories.values():
            load_factory(factory)
    elif prepared.kind == "icl":
        from robouse_rsi.config.documents import load_mapping
        from robouse_rsi.config.prompt_sources import validate_prompt_files
        from robouse_rsi.config.runtime.launch import LaunchConfig

        launch = LaunchConfig.load(path)
        if launch.options.get("task-overrides-file") is not None:
            load_mapping(launch.options["task-overrides-file"])
        if "prompt-files" in launch.options:
            validate_prompt_files(json.loads(launch.options["prompt-files"]))
        if "policy-factory" in launch.options:
            load_factory(launch.options["policy-factory"])


def run_method(path, dispatch, *, dry_run=False, output=None):
    prepared = prepare_method(path)
    with TemporaryDirectory(prefix="robouse-rsi-method-") as directory:
        config_path = Path(directory) / "runtime.json"
        config_path.write_text(json.dumps(prepared.config, indent=2) + "\n")
        validate_prepared(prepared, config_path)
        if output is not None and prepared.kind not in {"agent", "campaign"}:
            raise ValueError("Set this backend's output location in its runtime configuration")
        if dry_run:
            return {
                "execution": "not_started",
                "kind": prepared.kind,
                "command": list(prepared.command),
                "config": prepared.config,
                "output": str(output) if output is not None else None,
                "composition": prepared.composition,
            }
        args = [*prepared.command, prepared.config_option, str(config_path)]
        if output is not None:
            args += ["--output", str(output)]
        return dispatch(args)
