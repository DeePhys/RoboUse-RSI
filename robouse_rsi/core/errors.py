"""Errors shared by native controllers and bounded execution workflows."""


class PrimitiveExecutionError(RuntimeError):
    """A primitive could not be carried out.  Carries the stop reason."""

    def __init__(self, message: str, reason: str = "error") -> None:
        super().__init__(message)
        self.reason = reason
