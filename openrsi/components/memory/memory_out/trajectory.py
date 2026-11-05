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

"""Full-history and fixed-anchor selection produce provider-independent context views."""

from openrsi.components.memory.definition.unit import (
    ContextView,
    GapView,
    ObservationRef,
    ObservationView,
    SelectedSegment,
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


class AnchoredTrajectoryView:
    """Fixed-anchor output policy with optional latest chunk and explicit GAPs."""

    def __init__(self, count=5, fallback_interval=210, retain_latest=False):
        self.validate_options(count, fallback_interval, retain_latest)
        self.count = count
        self.fallback_interval = fallback_interval
        self.retain_latest = retain_latest
        self._anchors = self.schedule()

    @staticmethod
    def validate_options(count, fallback_interval=210, retain_latest=False):
        if type(count) is not int or count < 1:
            raise ValueError("anchor count must be a positive integer")
        if type(fallback_interval) is not int or fallback_interval < 1:
            raise ValueError("fallback interval must be a positive integer")
        if type(retain_latest) is not bool:
            raise ValueError("retain_latest must be a boolean")
        if retain_latest and count < 2:
            raise ValueError("retain_latest requires at least two retained chunks")

    @staticmethod
    def validate_maximum(maximum):
        if maximum is not None and (type(maximum) is not int or maximum < 1):
            raise ValueError("maximum must be a positive integer or None")

    def schedule(self, maximum=None):
        self.validate_maximum(maximum)
        return tuple(
            sorted(
                set(
                    i * maximum // self.count if maximum is not None else i * self.fallback_interval
                    for i in range(self.count - int(self.retain_latest))
                )
            )
        )

    @property
    def anchors(self):
        return self._anchors

    def configure(self, maximum=None):
        self._anchors = self.schedule(maximum)

    def retains(self, unit):
        return (
            any(
                unit.start < anchor <= unit.end or (anchor == 0 and unit.start == 0)
                for anchor in self._anchors
            )
            if unit.end > unit.start
            else False
        )

    def select(self, records):
        selected = []
        pending = []
        for unit in records:
            if unit.start == unit.end:
                pending.append(unit)
            else:
                selected.append(SelectedSegment(unit, tuple(pending), self.retains(unit)))
                pending.clear()
        return selected

    def stats(self, records):
        selected = self.select(records)
        fixed = [s for s in selected if s.retained]
        latest = selected[-1] if self.retain_latest and selected else None
        retained = [s for s in selected if s.retained or s is latest]
        return {
            "anchor_steps": list(self._anchors),
            "captured_chunks": len(selected),
            "retained_chunks": len(retained),
            "omitted_chunks": len(selected) - len(retained),
            "captured_through_step": selected[-1].unit.end if selected else 0,
            "retained_intervals": [[s.unit.start, s.unit.end] for s in retained],
            "fixed_chunks": len(fixed),
            "latest_interval": [latest.unit.start, latest.unit.end] if latest else None,
            "retain_latest": self.retain_latest,
            "max_retained_chunks": self.count,
        }

    def build(self, records, current_step, episode_id, *, start_step=0):
        if type(current_step) is not int or current_step < 0:
            raise ValueError("current_step must be a nonnegative integer")
        if type(start_step) is not int or not 0 <= start_step <= current_step:
            raise ValueError("invalid memory origin")
        selected = [s for s in self.select(records) if s.unit.end <= current_step]
        if (
            self.retain_latest
            and records
            and current_step > 0
            and (not selected or selected[-1].unit.end != current_step)
        ):
            raise ValueError(
                "retain_latest requires current observation at the latest committed chunk endpoint"
            )
        latest = selected[-1] if self.retain_latest and selected else None
        eligible = [unit for unit in records if unit.end <= current_step]
        initial = (
            eligible[0].observation_before
            if eligible and eligible[0].start == start_step
            else ObservationRef(episode_id, start_step)
        )
        result = [ObservationView(initial)]
        stable_length = 1
        last_shown = initial
        previous_end = start_step
        pending_gap = []

        def omit(start, end, summary=None, unrecorded=False):
            entry = {"action_interval": [start, end]}
            if unrecorded:
                entry["reason"] = "unrecorded_interval"
            else:
                entry["execution"] = summary
            pending_gap.append(entry)

        def flush_gap():
            if pending_gap:
                result.append(
                    GapView(
                        pending_gap[0]["action_interval"][0],
                        pending_gap[-1]["action_interval"][1],
                        tuple(pending_gap),
                    )
                )
                pending_gap.clear()

        def show(reference):
            nonlocal last_shown
            if last_shown != reference:
                result.append(ObservationView(reference))
                last_shown = reference

        def show_unit(unit):
            show(unit.observation_before)
            result.append(UnitView(unit))
            show(unit.observation_after)

        for segment in selected:
            unit = segment.unit
            if previous_end < unit.start:
                omit(previous_end, unit.start, unrecorded=True)
            if segment.retained or segment is latest:
                flush_gap()
                for entry in (*segment.preceding, unit):
                    show_unit(entry)
                if segment.retained:
                    stable_length = len(result)
            else:
                omit(unit.start, unit.end, execution_summary(unit))
            previous_end = unit.end
        if previous_end < current_step:
            omit(previous_end, current_step, unrecorded=True)
        flush_gap()
        # Zero-execution attempts stay in the correction tail, outside anchor selection.
        pending = []
        for unit in records:
            if unit.end > current_step:
                break
            if unit.start == unit.end:
                pending.append(unit)
            else:
                pending.clear()
        for unit in pending:
            show_unit(unit)
        current = (
            eligible[-1].observation_after
            if eligible and eligible[-1].end == current_step
            else ObservationRef(episode_id, current_step)
        )
        show(current)
        return ContextView(tuple(result), stable_length)


class FullTrajectoryView:
    """Keep every observed interaction; never sample or replace history with GAPs."""

    count = None
    fallback_interval = None
    retain_latest = True
    anchors = ()

    def schedule(self, maximum=None):
        AnchoredTrajectoryView.validate_maximum(maximum)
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
