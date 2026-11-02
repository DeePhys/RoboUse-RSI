"""Domain-independent finite scalar, vector and integer validation."""

import math
from collections.abc import Iterable
from numbers import Real


def finite_number(value: Real, name: str = "value") -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"{name} must be a finite number")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{name} must be a finite number")
    return result


def vector3(values: Iterable[float]) -> list[float]:
    try:
        result = [finite_number(value, "coordinate") for value in values]
    except TypeError:
        raise ValueError("expected three finite coordinates") from None
    if len(result) != 3:
        raise ValueError("expected three finite coordinates")
    return result


def nonnegative_int(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a nonnegative integer")
    return value


def positive_int(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value
