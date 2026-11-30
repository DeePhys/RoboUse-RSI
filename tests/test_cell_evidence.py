"""Audit calls without changing PyRUA's selective model feedback."""

from robouse_rsi.core.recording import recording_scope
from robouse_rsi.execution.code.dialogue.toolkit import ArmToolkit
from robouse_rsi.execution.code.primitives.robot import RobotBase


def test_audit_does_not_leak_unprinted_results_or_rollback_actions(tmp_path):
    class Backend:
        steps = 0

        def env_steps(self):
            return self.steps

        def solved(self):
            return False

        def execute_tool(self, name, args):
            self.steps += 1
            return {"reached": True, "internal_result": "not explicitly printed"}

    class Robot(RobotBase):
        def move(self):
            return self._stateful("move", {}, lambda value: value)

    class Sink:
        rows = []

        def event(self, category, event, **values):
            self.rows.append((event, values["data"]))

    backend, sink = Backend(), Sink()
    toolkit = ArmToolkit(
        Robot(backend), arm="cells", workspace=tmp_path, feedback="pure", images="on-demand"
    )
    with recording_scope(sink):
        first = toolkit.execute_tool(
            "python", {"code": "token = 41\nresult = robo.move()\nunknown\nrobo.move()"}
        )
        second = toolkit.execute_tool(
            "python", {"code": "if result['reached']:\n    print(token + 1)"}
        )
    assert backend.steps == 1
    assert "NameError" in first.result["exception"]
    assert second.result["stdout"] == "42\n"
    for response in (first, second):
        assert "primitive_calls" not in response.result
        assert "state" not in response.result and response.images == []
        assert "internal_result" not in str(response.result)
    assert [row[1]["cell"] for row in sink.rows] == [1, 2]
    assert len(sink.rows[0][1]["calls"]) == 1
    assert sink.rows[0][1]["calls"][0]["tool"] == "move"
    assert sink.rows[0][1]["step_after"] == 1
    assert sink.rows[1][1]["calls"] == []
