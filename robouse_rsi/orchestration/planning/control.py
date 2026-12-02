"""Plan checks and recovery hooks shared by tool-based workflows.

Specialists block until they return. They supply evidence, never repair actions;
the main Agent chooses subsequent tools from the active task/recovery branch.
"""

from robouse_rsi.core.decisions import ToolOutcome


class PlanController:
    def __init__(self, settings):
        self.settings = settings
        self.max_recoveries = settings["recovery"]["max_attempts"]
        self.failures = 0

    def reset(self):
        self.state.reset()
        self.failures = self.monitored_steps = 0

    def configure_orchestration(
        self, state, verify, observe, *, monitor_every_steps=1, monitor_tolerance_rad=0.01
    ):
        self.state, self.verify, self.observe = state, verify, observe
        self.monitor_every_steps = monitor_every_steps
        self.monitored_steps = 0
        self.blocked = False
        self.goal = None
        self.monitor_tolerance_rad = monitor_tolerance_rad

    def check(self, stage, observation, **values):
        feedback = values.pop("feedback", {}) or {}
        values["feedback"] = {
            **feedback,
            "runtime_receipts": {
                "mode": self.state.mode,
                "selected_tool_details_read": self.proposed["tool"] in self.state.loaded,
                "selected_tool": self.proposed["tool"],
                "plan_revision": self.state.revision,
                "cumulative_control_step": observation.step,
                "control_step_limit": observation.episode_step_limit,
                "current_facts": self.state.facts,
                "prior_verified_steps": [
                    {"id": s["id"], "target_change": s["target_change"], "evidence": s["evidence"]}
                    for s in self.state.steps
                    if s["status"] == "completed"
                ],
            },
        }
        result = self.verify(stage, observation, self.goal, **values)
        self.state.checked(stage, result, step=observation.step, goal=self.goal)
        return result

    def fail(self, result):
        self.failures += 1
        if self.settings["recovery"]["strategy"] == "branch":
            self.state.push_recovery(result["reason"])
        if self.failures >= self.settings["recovery"]["replan_after"]:
            self.state.switch("planning")
        self.blocked = True

    def before_tool(self, name, arguments, context):
        self.goal, self.blocked = self.state.active(), False
        if self.goal and self.goal["kind"] == "recovery":
            self.goal["suspended_task"] = next(
                (s for s in self.state.steps if s["status"] == "active"), None
            )
        self.before_observation = context.observation
        self.proposed = {"tool": name, "arguments": arguments}
        if not self.state.can_execute(name):
            return ToolOutcome(
                "interrupted",
                data={"reason": "Plan/read tool details before entering execution mode"},
            )
        if not self.settings["checks"]["before_action"]:
            return None
        result = self.check(
            "pre", context.observation, proposed={"tool": name, "arguments": arguments}
        )
        if result["verdict"] != "passed":
            self.fail(result)
            return ToolOutcome("interrupted", data={"precondition": result})

    def after_step(self, before, after, action=None):
        self.monitored_steps += 1
        if self.monitored_steps % self.monitor_every_steps:
            return True
        result = self.check(
            "during",
            after,
            before=before,
            proposed={
                **self.proposed,
                "executed_action": dict(action.parameters) if action else None,
            },
            feedback={
                "executed_steps": after.step - before.step,
                "command_tracking_tolerance_rad": self.monitor_tolerance_rad,
            },
        )
        if result["verdict"] != "passed":
            self.fail(result)
            return False
        return True

    def after_tool(self, outcome):
        if self.blocked:
            return outcome
        if outcome.data.get("monitor_error"):
            self.fail({"reason": outcome.data["monitor_error"]})
            return outcome
        result = self.check(
            "post",
            self.observe(),
            feedback={
                "status": outcome.status,
                "executed_steps": outcome.executed_steps,
                "data": outcome.data,
            },
            before=self.before_observation,
        )
        if result["verdict"] == "passed" and outcome.executed_steps > 0:
            self.failures = 0
            self.state.resolve("completed", result["reason"])
        else:
            self.fail(result)
        return outcome
