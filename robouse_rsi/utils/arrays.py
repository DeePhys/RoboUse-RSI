import hashlib
import json
from collections.abc import Mapping

import numpy as np


def copy_arrays(observation: Mapping[str, np.ndarray]) -> dict[str, np.ndarray]:
    return {key: np.array(value, copy=True) for key, value in observation.items()}


def array_sha256(array: np.ndarray) -> str:
    """Hash the dtype, JSON shape and C-order bytes used in RoboCasa snapshot records."""
    value = np.ascontiguousarray(array)
    digest = hashlib.sha256()
    digest.update(str(value.dtype).encode("ascii"))
    digest.update(b"\0")
    digest.update(json.dumps(value.shape).encode("ascii"))
    digest.update(b"\0")
    digest.update(value.tobytes())
    return digest.hexdigest()
