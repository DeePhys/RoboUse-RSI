"""Public, redacted error categories shared by service clients and runners."""


def safe_error_code(exc):
    """Retain useful classification, never provider bodies or credentials."""
    explicit = getattr(exc, "error_code", None)
    if isinstance(explicit, str) and explicit:
        normalized = explicit.strip().lower()
        aliases = {
            "response.failed": "provider_failed",
            "response_failed": "provider_failed",
            "response.incomplete": "provider_incomplete",
            "response_incomplete": "provider_incomplete",
            "server_error": "provider_server_error",
            "service_unavailable": "provider_server_error",
            "overloaded": "provider_server_error",
            "rate_limit_exceeded": "rate_limit",
            "too_many_requests": "rate_limit",
            "timed_out": "timeout",
        }
        allowed = {
            "content_policy_violation",
            "invalid_encrypted_content",
            "invalid_comparison_response_id",
            "insufficient_quota",
            "rate_limit",
            "provider_server_error",
            "timeout",
            "policy_server_restarted",
            "action_rejected",
            "provider_incomplete",
            "provider_failed",
            "provider_stream_truncated",
            "connection_error",
            "policy_rpc_error",
        }
        normalized = aliases.get(normalized, normalized)
        if normalized in allowed:
            return normalized
    value = str(exc).lower()
    for code, markers in (
        ("content_policy_violation", ("content_policy_violation", "image violation")),
        ("invalid_encrypted_content", ("invalid_encrypted_content",)),
        ("invalid_comparison_response_id", ("comparison_response_id", "string_above_max_length")),
        ("insufficient_quota", ("insufficient_quota", "billing_hard_limit")),
        ("rate_limit", ("rate_limit", "429", "too many requests")),
        (
            "provider_server_error",
            (
                "provider_server_error",
                "server_error",
                "service_unavailable",
                "temporarily_unavailable",
                "provider_capacity",
                "overloaded",
            ),
        ),
        ("timeout", ("timeout", "timed out")),
        ("policy_server_restarted", ("policy server restarted",)),
        (
            "action_rejected",
            ("action correction limit", "translation l2=", "rotation l2=", "ik continuity"),
        ),
        (
            "provider_incomplete",
            ("provider_incomplete", "response.incomplete", "response_incomplete"),
        ),
        ("provider_failed", ("provider_failed", "response.failed", "response_failed")),
        (
            "provider_stream_truncated",
            (
                "provider_stream_truncated",
                "sse ended without response.completed",
                "sse done without response.completed",
            ),
        ),
        ("connection_error", ("connection", "disconnect", "broken pipe")),
    ):
        if any(marker in value for marker in markers):
            return code
    return "policy_rpc_error"
