"""RoboCasa physics state snapshots, independent of evaluation orchestration."""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass
from typing import Any

import numpy as np


@dataclass(frozen=True)
class SimulatorSnapshot:
    model_xml: str
    flattened_state: np.ndarray
    numpy_random_state: Any
    python_random_state: Any
    state_sha256: str


def _array_sha256(value: np.ndarray) -> str:
    array = np.ascontiguousarray(value)
    digest = hashlib.sha256()
    digest.update(str(array.dtype).encode("ascii"))
    digest.update(b"\0")
    digest.update(json.dumps(array.shape).encode("ascii"))
    digest.update(b"\0")
    digest.update(array.tobytes())
    return digest.hexdigest()


def _capture_simulator_snapshot(env: Any) -> SimulatorSnapshot:
    try:
        model_xml = str(env.sim.model.get_xml())
        flattened = np.asarray(env.sim.get_state().flatten(), dtype=np.float64).copy()
    except (AttributeError, TypeError, ValueError) as exc:
        raise RuntimeError("cannot snapshot RoboCasa simulator state") from exc
    return SimulatorSnapshot(
        model_xml=model_xml,
        flattened_state=flattened,
        numpy_random_state=np.random.get_state(),
        python_random_state=random.getstate(),
        state_sha256=_array_sha256(flattened),
    )
