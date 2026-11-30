"""Persist plan state and route predicted evidence through recorded services."""

from dataclasses import asdict
from pathlib import Path

from robouse_rsi.execution.tools.planning import register_planning
from robouse_rsi.orchestration.agents.planning import PlanningAgent
from robouse_rsi.orchestration.planning.state import PlanStack
from robouse_rsi.utils.io.json import atomic_json


def attach_planning(agent, tools, settings, services, directory):
    path = Path(directory) / "method-state" / "plan.json"

    def persist(state):
        atomic_json(path, state)
        if services.recorder is not None:
            services.recorder.event("runtime", "plan.updated", data=state)

    plans = PlanStack(max_depth=settings.get("max_depth", 16), persist=persist)
    persist(plans.snapshot())
    options = {}
    if "imagination" in settings:
        spec = settings["imagination"]
        predictor = services.role(spec["predictor_role"])
        scorer = services.role(spec["scorer_role"])
        options = {
            "imagine": lambda observation, candidate: predictor.call(
                {"observation": asdict(observation), "candidate": candidate},
                operation=spec["predictor_operation"],
            ),
            "score": lambda observation, candidate, prediction: scorer.call(
                {
                    "observation": asdict(observation),
                    "candidate": candidate,
                    "prediction": prediction,
                },
                operation=spec["scorer_operation"],
            ),
            "max_candidates": spec["max_candidates"],
        }
    register_planning(tools, plans, **options)
    return PlanningAgent(agent, plans)
