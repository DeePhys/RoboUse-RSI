"""Capture per-control-step public observations at the benchmark boundary."""

from copy import deepcopy

from robouse_rsi.core.recording import current_sink


def control_frequency(environment, observation=None):
    if isinstance(observation, dict):
        value = observation.get("additional_info", {}).get("frequency")
        if value is not None:
            return value
    for name in ("control_freq", "control_frequency", "frequency"):
        value = getattr(environment, name, None)
        if type(value) in (int, float) and value > 0:
            return value
    return None  # Dataset finalization must not invent a frequency.


def capture(codec, environment):
    if current_sink() is None:
        return None
    before = deepcopy(codec.observe(environment))
    native = codec.native_observation(environment)
    return before, control_frequency(environment, native)


def record_transition(codec, environment, captured, action):
    sink = current_sink()
    if captured is None or sink is None:
        return
    before, fps = captured
    after = codec.observe(environment)
    if after.step != before.step + 1:
        raise ValueError("Robot training records require exactly one executed control step")
    sink.event(
        "benchmark",
        "robot.transition",
        data={
            "observation": before,
            "action": action,
            "next_observation": after,
            "fps": fps,
            "action_schema": codec.action_schema(environment),
            "source": "benchmark_control_step",
        },
    )
