"""Select an explicit provider without copying or logging credentials.

The actual multimodal client stays in RoboICL. OpenRSI does not add another
planner around its observation/action dialogue.
"""

from copy import deepcopy
from urllib.parse import urlsplit


def provider_profile(profile: dict, endpoint: str | None) -> dict:
    result = deepcopy(profile)
    # Upstream published profiles name a third-party relay. Provider choice is
    # local configuration, not an implicit consequence of selecting one-shot.
    result.pop("endpoint", None)
    if endpoint is not None:
        parsed = urlsplit(endpoint)
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.netloc
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or not parsed.path.rstrip("/").endswith("/responses")
        ):
            raise ValueError(
                "endpoint must be a Responses URL without credentials or query parameters"
            )
        result["endpoint"] = endpoint
    return result
