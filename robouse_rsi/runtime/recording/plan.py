"""Inspectable episode-local plans, facts and verification history."""

import json

from robouse_rsi.utils.io.json import atomic_json
from robouse_rsi.utils.serialization import plain


class PlanRecorder:
    def __init__(self, root, services, event_name):
        self.root, self.services, self.event_name = root, services, event_name

    def __call__(self, state):
        root, services = self.root, self.services
        root.mkdir(parents=True, exist_ok=True)
        state = plain(state)
        atomic_json(root / "state.json", state)
        atomic_json(root / "view.json", {k: v for k, v in state.items() if k != "history"})
        lines = ["# PLAN", f"Mode: {state['mode']}", f"Revision: {state['revision']}"]
        for step in state["steps"]:
            lines += [
                f"\n## {step['id']} [{step['status']}] {step['target_change']}",
                "Objects: " + ", ".join(step["objects"]),
                "Preconditions: " + "; ".join(step["preconditions"]),
                "Completion criteria: " + "; ".join(step["criteria"]),
                "Evidence: " + str(step["evidence"]),
            ]
        lines += ["\n## Recovery stack", json.dumps(state["recovery_stack"], ensure_ascii=False)]
        (root / "PLAN.md").write_text("\n".join(lines), encoding="utf-8")
        (root / "MEMORY.md").write_text(
            "# Current scene facts\n" + json.dumps(state["facts"], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        (root / "HISTORY.md").write_text(
            "# Episode history\n"
            + "\n".join(json.dumps(e, ensure_ascii=False) for e in state["history"]),
            encoding="utf-8",
        )
        if services.recorder is not None:
            services.recorder.event("runtime", self.event_name, data=state)
