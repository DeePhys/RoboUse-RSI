"""Shared copy arrays implementation."""

from collections.abc import Mapping

import numpy as np


def copy_arrays(observation: Mapping[str, np.ndarray]) -> dict[str, np.ndarray]:
    return {key: np.array(value, copy=True) for key, value in observation.items()}
