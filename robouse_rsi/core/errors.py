class PrimitiveExecutionError(RuntimeError):
    """A primitive stopped before completion. The runner records its reason."""

    def __init__(self, message: str, reason: str = "error") -> None:
        super().__init__(message)
        self.reason = reason


# Adapted from HexaShell e0190ddb757955131578e9f9071f4ee8e7113f7a (Apache-2.0).
# See LICENSE and THIRD_PARTY_NOTICES.md#hexashell.
class Refused(ValueError):
    """A robot tool rejected invalid arguments or an infeasible request."""


# Adapted from RoboProbe (Apache-2.0).
class CapabilityFailure(Exception):
    """The model exhausted its budget, gave up, or failed to produce a usable tool call."""


class InfrastructureFailure(Exception):
    """A provider request failed due to credentials, configuration, or exhausted retries.

    Benchmark hosts propagate this error so the runner can handle retries.
    """

    def __init__(
        self,
        message: str,
        *,
        retryable: bool = False,
        retry_after_s: float | None = None,
        status: int | None = None,
        key_unusable: bool = False,
    ) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.retry_after_s = retry_after_s
        self.status = status
        # A rejected credential requires another key before retrying.
        self.key_unusable = key_unusable
