"""Prepare a paired LIBERO test using the repository's EmbodiedEVO configuration."""

import argparse
import json
from copy import deepcopy
from pathlib import Path

from robouse_rsi.config.method import prepare_method
from robouse_rsi.context.knowledge.workspace import WorkspaceKnowledge

ROOT = Path(__file__).resolve().parents[2]


def prepare(directory, test_seed):
    if not 1 <= test_seed <= 49:
        raise ValueError(
            "For this pinned task choose a distinct initial state (seed 1–49); exploration uses 0"
        )
    learn = prepare_method(ROOT / "robouse_rsi/methods/embodied_evo/settings.yaml").config
    learn["services"]["environment"]["settings"] = {
        "name": "libero_pro",
        "settings": {
            "suite": "libero_10_swap",
            "task": 0,
            "seed": 0,
            "max_steps": 40,
            "config_root": str(directory / "libero-config"),
        },
    }
    learn["experiment"].update(benchmark="libero_pro", task="swap-0", seed=0)
    test = deepcopy(learn)
    learn_policy = learn["agent"]["policy"]
    del learn_policy["instructions_file"]
    learn_policy["instructions"] = (
        "Explore using short Python cells. Use get_instruction(), get_observation(), "
        "step(action) and the action_contract. Before finishing, write a reusable skill "
        "or lesson with knowledge.write, grounded in what you observed."
    )
    test_policy = test["agent"]["policy"]
    del test_policy["instructions_file"]
    test_policy.update(
        instructions=(
            "Solve the task using short Python cells. Consult the available skills and "
            "lessons with knowledge.read. Use get_instruction(), get_observation() and "
            "step(action) according to the action_contract."
        ),
        allowed_tools=["python.execute", "knowledge.read"],
    )
    test["services"]["environment"]["settings"]["settings"]["seed"] = test_seed
    test["experiment"]["seed"] = test_seed
    empty = directory / "empty-snapshot"
    working = directory / "control-workspace"
    test["code_session"].update(
        phase="test", publication="external", knowledge_root=str(working), frozen_root=str(empty)
    )
    campaign = {
        "method": {"name": "campaign"},
        "knowledge": {"shared": "skills_lessons"},
        "stages": [
            {"name": "control", "executor": "agent", "config": test},
            {
                "name": "explore",
                "executor": "agent",
                "config": learn,
                "knowledge": {"name": "shared", "access": "write"},
            },
            {"name": "freeze", "freeze": "shared"},
            {
                "name": "with-knowledge",
                "executor": "agent",
                "config": test,
                "knowledge": {"name": "shared", "access": "read"},
            },
        ],
    }
    directory.mkdir(parents=True, exist_ok=False)
    WorkspaceKnowledge(working, access="write", frozen_root=empty).freeze()
    (directory / "campaign.json").write_text(json.dumps(campaign, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "directory", type=Path, help="New directory for the config and control snapshot"
    )
    parser.add_argument("--test-seed", type=int, default=1)
    args = parser.parse_args()
    prepare(args.directory.resolve(), args.test_seed)
