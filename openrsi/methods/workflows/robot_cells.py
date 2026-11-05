"""Persistent code, tool feedback and bounded image history; no service ownership.

Adapted from HexaShell e0190dd (Apache-2.0), see licenses/HexaShell-NOTICE.txt.
"""

import json
import time

from openrsi.components.tools.robot_cell_schema import NUDGE


class RobotCellsWorkflow:
    context_kind = "robot_cells"

    def run(self, context):
        nudges = context.config.nudges
        for turn in range(1, context.config.max_turns + 1):
            if context.over:
                return "completed"
            if time.monotonic() >= context.deadline:
                return "call_budget"
            context.trim()
            reply = context.ask()
            context.turns = turn
            calls = []
            for i, raw in enumerate(reply.calls):
                f = raw.get("function") or {}
                args = f.get("arguments", {})
                calls.append(
                    {
                        "id": raw.get("id") or f"call_{turn}_{i}",
                        "type": "function",
                        "function": {
                            "name": str(f.get("name") or ""),
                            "arguments": args if isinstance(args, str) else json.dumps(args),
                        },
                    }
                )
            context.remember(reply, calls)
            if not calls:
                if not nudges:
                    raise RuntimeError("Model exhausted its no-tool-call allowance")
                nudges -= 1
                context.conversation.user(NUDGE)
                continue
            context.begin_tools()
            for call in calls:
                result = self.answer(context, call)
                context.feedback(call, result)
            context.end_tools()
            if context.finished:
                return "completed"
        return "completed" if context.over else "call_budget"

    def answer(self, context, call):
        if context.finished or context.over:
            return "Not run: the episode has ended."
        name = call["function"]["name"]
        try:
            args = json.loads(call["function"]["arguments"])
            if not isinstance(args, dict):
                raise ValueError("arguments must be an object")
        except (ValueError, TypeError) as exc:
            return f"Invalid tool arguments: {exc}"
        if name == "python":
            code = args.get("code")
            if not isinstance(code, str) or not code.strip():
                return "python requires nonempty code."
            return context.execute_cell(code)
        if name == "finish":
            if args.get("status") not in ("no_budget", "stuck", "keep_partial") or not isinstance(
                args.get("summary"), str
            ):
                return "finish requires a valid status and summary."
            context.finished = args
            return "Episode ended; the benchmark judges the actual scene."
        return f"Unknown tool {name!r}; use python or finish."
