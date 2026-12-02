"""Episode-local verified plan, recovery stack and current scene facts.

Adaptation of the coordination design in EMERGE-Policy d6d0a2e (Apache-2.0).
No task recipes or learned facts are provided. Persistence belongs to runtime.
"""

from copy import deepcopy


class VerifiedPlan:
    def __init__(
        self,
        *,
        persist=lambda state: None,
        compact_after=None,
        history_tail=2,
        require_tool_read=True,
        max_steps=32,
        max_depth=8,
    ):
        self.require_tool_read = require_tool_read
        self.max_steps, self.max_depth = max_steps, max_depth
        self.persist = persist
        self.compact_after, self.history_tail = compact_after, history_tail
        self.steps, self.recovery, self.facts, self.history = [], [], {}, []
        self.mode, self.loaded = "planning", {}
        self.revision = self.archived = 0
        self.last_check = None

    def snapshot(self):
        return deepcopy(
            {
                "version": 1,
                "mode": self.mode,
                "revision": self.revision,
                "steps": self.steps,
                "recovery_stack": self.recovery,
                "facts": self.facts,
                "loaded_tools": list(self.loaded),
                "last_check": self.last_check,
                "history": self.history,
            }
        )

    def view(self):
        return {k: v for k, v in self.snapshot().items() if k != "history"}

    def reset(self):
        self.steps, self.recovery, self.facts, self.history = [], [], {}, []
        self.mode, self.loaded = "planning", {}
        self.revision = self.archived = 0
        self.last_check = None
        self.save("episode.initialized")

    def save(self, event, **values):
        self.history.append({"event": event, **deepcopy(values)})
        self.persist(self.snapshot())

    def active(self):
        if self.recovery:
            return deepcopy(self.recovery[-1])
        return next((deepcopy(s) for s in self.steps if s["status"] == "active"), None)

    def plan(self, steps, *, revise=False):
        if self.steps and not revise:
            raise ValueError("Use plan.revise to change an existing plan")
        if not isinstance(steps, list) or not 1 <= len(steps) <= self.max_steps:
            raise ValueError(f"Provide 1..{self.max_steps} explicit steps")
        for step in steps:
            if set(step) != {"objects", "target_change", "criteria", "preconditions"}:
                raise ValueError(
                    "Each step needs objects, target_change, criteria and preconditions"
                )
            if not isinstance(step["target_change"], str) or not step["target_change"].strip():
                raise ValueError("A step requires a target change")
            for key in ("objects", "criteria", "preconditions"):
                if not isinstance(step[key], list) or not all(
                    isinstance(s, str) and s.strip() for s in step[key]
                ):
                    raise ValueError("Step fields must contain nonempty strings")
            if not step["criteria"]:
                raise ValueError("A step requires observable completion criteria")
        completed = [deepcopy(s) for s in self.steps if s["status"] == "completed"]
        self.revision += 1
        self.steps = completed + [
            {
                **deepcopy(s),
                "id": f"r{self.revision}-s{i + 1}",
                "kind": "task",
                "status": "active" if i == 0 else "pending",
                "evidence": None,
            }
            for i, s in enumerate(steps)
        ]
        self.recovery = []
        self.mode = "planning"
        self.last_check = None
        self.save("plan.revised" if revise else "plan.created")

    def load_tool(self, name, detail):
        self.loaded[name] = deepcopy(detail)
        self.save("tool.documentation.read", tool=name)

    def switch(self, mode):
        if mode not in ("planning", "execution"):
            raise ValueError("Unknown plan mode")
        if mode == "execution" and (
            self.active() is None or (self.require_tool_read and not self.loaded)
        ):
            raise ValueError("Execution requires an active plan and selected tool documentation")
        self.mode = mode
        self.save("mode.changed", mode=mode)

    def can_execute(self, name):
        return (
            self.mode == "execution"
            and self.active() is not None
            and (not self.require_tool_read or name in self.loaded)
        )

    def push_recovery(self, reason):
        parent = self.active()
        if parent is None or len(self.recovery) >= self.max_depth:
            raise ValueError("Recovery requires an active parent and bounded depth")
        self.recovery.append(
            {
                "id": f"recovery-{len(self.history) + 1}",
                "parent": parent["id"],
                "kind": "recovery",
                "status": "active",
                "objects": parent["objects"],
                "preconditions": [],
                "target_change": "Diagnose and remedy: " + reason,
                "criteria": ["Observed cause is remedied; parent goal can resume"],
                "diagnosis": reason,
            }
        )
        self.save("recovery.pushed", parent=parent["id"], diagnosis=reason)

    def checked(self, stage, result, *, step, goal):
        self.last_check = {
            "stage": stage,
            "result": deepcopy(result),
            "step": step,
            "goal_id": goal["id"] if goal else None,
        }
        self.save("verification." + stage, check=self.last_check)

    def resolve(self, status, evidence):
        goal = self.active()
        if goal is None or status not in ("completed", "failed", "abandoned"):
            raise ValueError("Resolve an active goal")
        check = self.last_check or {}
        if status == "completed" and not (
            check.get("stage") == "post"
            and check.get("goal_id") == goal["id"]
            and check.get("result", {}).get("verdict") == "passed"
        ):
            raise ValueError("Completion requires a passed post-action verification for this goal")
        if not evidence:
            raise ValueError("Resolution requires observed evidence")
        if self.recovery:
            resolved = self.recovery.pop()
            self.save("recovery.popped", goal=resolved["id"], status=status, evidence=evidence)
        else:
            current = next(s for s in self.steps if s["id"] == goal["id"])
            current.update(status=status, evidence=evidence)
            if status == "completed":
                pending = next((s for s in self.steps if s["status"] == "pending"), None)
                if pending:
                    pending["status"] = "active"
            self.save("step.resolved", goal=goal["id"], status=status, evidence=evidence)

    def fact(self, key, value, evidence, source_step):
        if (
            not isinstance(key, str)
            or not key.strip()
            or not isinstance(evidence, str)
            or not evidence.strip()
        ):
            raise ValueError("A fact requires a key and observed evidence")
        if type(source_step) is not int or source_step < 0:
            raise ValueError("A fact requires a real nonnegative observation step")
        old = self.facts.get(key)
        if old and source_step < old["source_step"]:
            raise ValueError("A stale observation cannot overwrite a newer scene fact")
        if old:
            self.history.append({"event": "fact.superseded", "key": key, "previous": deepcopy(old)})
        self.facts[key] = {
            "value": deepcopy(value),
            "evidence": evidence,
            "source_step": source_step,
        }
        self.save("fact.updated", key=key, source_step=source_step)
