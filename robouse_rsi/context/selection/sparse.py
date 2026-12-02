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

"""Render a sparse trajectory view with explicit gaps and paired observations.

Subclasses select complete segments. Rendering never deletes source units.
"""

from robouse_rsi.context.memory.definition.unit import (
    ContextView,
    GapView,
    ObservationRef,
    ObservationView,
    SelectedSegment,
    UnitView,
)
from robouse_rsi.context.selection.trajectory import execution_summary


class SparseTrajectoryView:
    count = None
    fallback_interval = None
    retain_latest = True
    anchors = ()

    def schedule(self, maximum=None):
        return self.anchors

    def configure(self, maximum=None):
        """Fixed selectors need no episode budget; scheduled selectors override this hook."""

    def retains(self, unit):
        return True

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
            "anchor_steps": list(self.anchors),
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
