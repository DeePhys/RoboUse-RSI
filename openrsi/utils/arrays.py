"""Shared copy arrays implementation."""

import numpy as np
from typing import Mapping


def copy_arrays(observation: Mapping[str, np.ndarray]) -> dict[str, np.ndarray]:
    return {key: np.array(value, copy=True) for key, value in observation.items()}
