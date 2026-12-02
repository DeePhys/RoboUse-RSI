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

"""RoboICL anchor selection; override schedule() to choose different anchor steps."""

from robouse_rsi.context.memory.episode import InteractionMemory
from robouse_rsi.context.memory.trajectory import TrajectoryMemory
from robouse_rsi.context.selection.sparse import SparseTrajectoryView


class AnchoredTrajectoryView(SparseTrajectoryView):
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
                {
                    i * maximum // self.count if maximum is not None else i * self.fallback_interval
                    for i in range(self.count - int(self.retain_latest))
                }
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


class AnchoredTrajectoryMemory(TrajectoryMemory):
    """Select fixed anchors and optionally the latest chunk, rendering omissions as GAPs."""

    def __init__(
        self,
        count=5,
        fallback_interval=210,
        retain_latest=False,
        *,
        input_protocol=None,
        output_protocol=None,
    ):
        super().__init__(
            selection=AnchoredTrajectoryView(count, fallback_interval, retain_latest),
            input_protocol=input_protocol,
            output_protocol=output_protocol,
        )


class AnchoredInteractionMemory(InteractionMemory):
    """ICL memory with fixed-anchor sampling and explicit GAPs."""

    def __init__(
        self,
        capacity: int,
        maximum: int | None = None,
        *,
        benchmark_protocol=None,
        context_protocol=None,
    ) -> None:
        super().__init__(
            maximum,
            selection=AnchoredTrajectoryView(capacity, retain_latest=True),
            benchmark_protocol=benchmark_protocol,
            context_protocol=context_protocol,
        )
