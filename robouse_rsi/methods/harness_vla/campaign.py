"""Configure HarnessVLA exploration, knowledge freezing and evaluation stages."""

from copy import deepcopy

from robouse_rsi.config.method import PreparedMethod


def prepare(
    run,
    *,
    explore_before_execute=False,
    summarize_experience=False,
    attempts=3,
    distiller_role="distiller",
    distiller=None,
):
    if run.kind != "agent":
        raise ValueError("HarnessVLA learning needs the agent execution interface")
    if any(type(value) is not bool for value in (explore_before_execute, summarize_experience)):
        raise ValueError("Exploration and summarization switches must be boolean")
    if type(attempts) is not int or attempts < 1:
        raise ValueError("Exploration attempts must be positive")
    if not explore_before_execute and not summarize_experience:
        return run
    trial = deepcopy(run.config)
    if "experience" not in trial:
        raise ValueError("HarnessVLA exploration needs an experience corpus")
    trial["experience"].update(mode="explore", cell="harness")
    trial["experience"].pop("snapshot", None)
    if summarize_experience:
        bindings = trial["bindings"]
        if distiller is None and distiller_role not in bindings:
            raise ValueError("Bind a generation role for experience summarization")
    exploration = {
        "run": trial,
        "cell": "harness",
        "method": {
            "name": "exploration",
            "settings": {
                "attempts": attempts if explore_before_execute else 1,
                "stop_on_success": True,
                "reflect": summarize_experience,
                "publish": True,
            },
        },
        "distiller": deepcopy(distiller) if distiller is not None else {"role": distiller_role},
    }
    stages = [
        {
            "name": "explore" if explore_before_execute else "execute_and_update",
            "executor": "exploration",
            "config": exploration,
            "knowledge": {"name": "experience", "access": "write"},
        }
    ]
    if explore_before_execute:
        evaluation = deepcopy(run.config)
        evaluation["experience"]["mode"] = "evaluate"
        stages.extend(
            [
                {"name": "freeze", "freeze": "experience"},
                {
                    "name": "execute",
                    "executor": "agent",
                    "config": evaluation,
                    "knowledge": {"name": "experience", "access": "read"},
                },
            ]
        )
    config = {
        "method": {"name": "campaign"},
        "knowledge": {"experience": "experience_corpus"},
        "stages": stages,
    }
    if "experiment" in run.config:
        config["experiment"] = deepcopy(run.config["experiment"])
    return PreparedMethod("campaign", ("campaign",), "--config", config)
