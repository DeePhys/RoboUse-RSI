"""Explicit task/recovery stack. Storage is supplied by the owning runtime."""

from copy import deepcopy


class PlanStack:
    def __init__(self, *, max_depth=16, persist=None):
        if type(max_depth) is not int or not 1 <= max_depth <= 100:
            raise ValueError("max_depth must be in [1, 100]")
        self.max_depth = max_depth
        self.persist = persist or (lambda value: None)
        self.nodes, self.active = [], []

    def snapshot(self):
        return deepcopy({"version": 1, "nodes": self.nodes, "active": self.active})

    def push(self, goal, *, kind="task"):
        if not isinstance(goal, str) or not goal.strip() or len(goal) > 8000:
            raise ValueError("A plan goal must contain 1..8000 characters")
        if kind not in ("task", "recovery") or len(self.active) >= self.max_depth:
            raise ValueError("Invalid branch kind or plan depth exhausted")
        if kind == "recovery" and not self.active:
            raise ValueError("Recovery needs a suspended parent task")
        node = {
            "id": len(self.nodes) + 1,
            "parent": self.active[-1] if self.active else None,
            "goal": goal,
            "kind": kind,
            "status": "active",
            "evidence": "",
        }
        self.nodes.append(node)
        self.active.append(node["id"])
        self.persist(self.snapshot())
        return self.snapshot()

    def resolve(self, status, evidence):
        if not self.active or status not in ("completed", "failed", "abandoned"):
            raise ValueError("Resolve the active plan with an explicit terminal status")
        if not isinstance(evidence, str) or not evidence.strip() or len(evidence) > 16000:
            raise ValueError("Resolving a plan requires evidence")
        node = self.nodes[self.active.pop() - 1]
        node.update(status=status, evidence=evidence)
        self.persist(self.snapshot())
        return self.snapshot()

    @classmethod
    def from_snapshot(cls, state, **options):
        """Restore planning data only; restoring a simulator is a separate operation."""
        result = cls(**options)
        if (
            not isinstance(state, dict)
            or set(state) != {"version", "nodes", "active"}
            or state["version"] != 1
        ):
            raise ValueError("Invalid plan snapshot")
        nodes, active = state["nodes"], state["active"]
        if (
            not isinstance(nodes, list)
            or not isinstance(active, list)
            or len(active) > result.max_depth
        ):
            raise ValueError("Invalid plan nodes or active stack")
        for index, node in enumerate(nodes, 1):
            if not isinstance(node, dict) or set(node) != {
                "id",
                "parent",
                "goal",
                "kind",
                "status",
                "evidence",
            }:
                raise ValueError("Invalid plan node")
            parent = node["parent"]
            if (
                type(node["id"]) is not int
                or node["id"] != index
                or (parent is not None and (type(parent) is not int or not 1 <= parent < index))
            ):
                raise ValueError("Invalid plan lineage")
            if node["kind"] not in ("task", "recovery") or node["status"] not in (
                "active",
                "completed",
                "failed",
                "abandoned",
            ):
                raise ValueError("Invalid plan status")
            if (
                not isinstance(node["goal"], str)
                or not 0 < len(node["goal"].strip()) <= 8000
                or not isinstance(node["evidence"], str)
                or len(node["evidence"]) > 16000
            ):
                raise ValueError("Invalid plan text")
            if node["status"] != "active" and not node["evidence"].strip():
                raise ValueError("Resolved plan needs evidence")
            if node["kind"] == "recovery" and parent is None:
                raise ValueError("Recovery needs a parent")
        parent = None
        for identifier in active:
            if (
                type(identifier) is not int
                or not 1 <= identifier <= len(nodes)
                or nodes[identifier - 1]["parent"] != parent
                or nodes[identifier - 1]["status"] != "active"
            ):
                raise ValueError("Invalid active plan lineage")
            parent = identifier
        if set(active) != {n["id"] for n in nodes if n["status"] == "active"}:
            raise ValueError("Active plans must match the stack")
        result.nodes, result.active = deepcopy(nodes), list(active)
        return result
