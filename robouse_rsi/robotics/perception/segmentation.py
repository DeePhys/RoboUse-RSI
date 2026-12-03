"""Multi-candidate segmentation results and provider errors (HexaShell Apache-2.0)."""

from dataclasses import dataclass

import numpy as np


class Sam3Error(RuntimeError):
    """The service refused or failed a request."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class Sam3Unavailable(Sam3Error):
    """The service cannot be reached (not running, or not answering)."""


@dataclass(eq=False)
class Segment:
    mask: np.ndarray  # bool, H x W
    score: float
    box: tuple[int, int, int, int]  # x0, y0, x1, y1, inclusive pixels
    area: int = 0  # pixels in the mask

    @property
    def center(self) -> tuple[float, float]:
        """Mean (x, y) of the mask's pixels."""
        ys, xs = np.nonzero(self.mask)
        return float(xs.mean()), float(ys.mean())
