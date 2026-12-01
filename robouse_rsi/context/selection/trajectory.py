# MIT License
#
# Copyright (c) 2026 RoboICL Authors
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

# Adapted from RoboICL 17b379a6deea33f71bd31e05bd60d1daf627acfb.

"""Plain complete-history selection over canonical memory units."""

from robouse_rsi.context.memory.definition.unit import (
    ContextView,
    ObservationRef,
    ObservationView,
    UnitView,
)


def execution_summary(unit):
    execution = unit.execution
    if execution.reported_fields is None:
        return None
    values = {
        "executed_steps": execution.executed_steps,
        "predicted_steps": execution.predicted_steps,
        "discarded_prediction_steps": execution.discarded_steps,
        "execution_note": execution.intent,
        "controller_interrupted": execution.interrupted,
        **execution.attributes,
    }
    return {key: values[key] for key in execution.reported_fields}


class FullTrajectoryView:
    """Keep every observed interaction; never sample or replace history with GAPs."""

    count = None
    fallback_interval = None
    retain_latest = True
    anchors = ()

    def schedule(self, maximum=None):
        if maximum is not None and (type(maximum) is not int or maximum < 1):
            raise ValueError("maximum must be a positive integer or None")
        return ()

    def configure(self, maximum=None):
        self.schedule(maximum)

    def retains(self, unit):
        return True

    def stats(self, records):
        executed = [unit for unit in records if unit.end > unit.start]
        return {
            "anchor_steps": [],
            "captured_chunks": len(executed),
            "retained_chunks": len(executed),
            "omitted_chunks": 0,
            "captured_through_step": executed[-1].end if executed else 0,
            "retained_intervals": [[unit.start, unit.end] for unit in executed],
            "fixed_chunks": len(executed),
            "latest_interval": [executed[-1].start, executed[-1].end] if executed else None,
            "retain_latest": True,
            "max_retained_chunks": None,
        }

    def build(self, records, current_step, episode_id, *, start_step=0):
        if type(current_step) is not int or current_step < 0:
            raise ValueError("current_step must be a nonnegative integer")
        eligible = [unit for unit in records if unit.end <= current_step]
        initial = (
            eligible[0].observation_before
            if eligible and eligible[0].start == start_step
            else ObservationRef(episode_id, start_step)
        )
        result = [ObservationView(initial)]
        if type(start_step) is not int or not 0 <= start_step <= current_step:
            raise ValueError("invalid memory origin")
        previous = start_step
        for unit in records:
            if unit.end > current_step:
                break
            if unit.start != previous:
                raise ValueError(
                    "full history requires all executed intervals; missing history cannot be hidden"
                )
            if result[-1] != ObservationView(unit.observation_before):
                result.append(ObservationView(unit.observation_before))
            result.append(UnitView(unit))
            if unit.observation_after != unit.observation_before:
                result.append(ObservationView(unit.observation_after))
            previous = unit.end
        if previous != current_step:
            raise ValueError("full history requires feedback through the current observation")
        return ContextView(tuple(result), len(result))
