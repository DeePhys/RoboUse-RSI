# Adapted from RoboProbe (Apache-2.0); see licenses/RoboProbe-Apache-2.0.txt.
"""Display metadata for historical RoboProbe policy conditions."""

from __future__ import annotations

LEVEL_LABELS: dict[str, str] = {
    "Pi_05": "L1 Pi_05",
    "G05": "L1 G05",
    "Xiaomi": "L1 Xiaomi",
    "Pi_05_Agent_L2_RPent": "L2 RPent-unknown",
    "RoboDojo_Agent_L3_RPent": "L3 RPent-unknown",
    "Pi_05_Agent_L2_RPent@unknown": "L2 RPent-unknown",
    "RoboDojo_Agent_L3_RPent@unknown": "L3 RPent-unknown",
    # Bare Inspect names are a safety net only: every Inspect run resolves to a
    # planner, an untagged run id meaning the one that ran before there was a
    # choice. Nothing here should reach the matrix unsuffixed.
    "RoboDojo_Agent_L3_Inspect": "L3 Inspect-joint-astra",
    "RoboDojo_Agent_L3_Inspect_EEF": "L3 Inspect-eef-astra",
    **{
        "Pi_05_Agent_L2_RPent@qwen": "L2 RPent-qwen",
        "Pi_05_Agent_L2_RPent@astra": "L2 RPent-astra",
        "RoboDojo_Agent_L3_RPent@qwen": "L3 RPent-qwen",
        "RoboDojo_Agent_L3_RPent@astra": "L3 RPent-astra",
        "RoboDojo_Agent_L3_Inspect@astra": "L3 Inspect-joint-astra",
        "RoboDojo_Agent_L3_Inspect@gpt55": "L3 Inspect-joint-gpt55",
        "RoboDojo_Agent_L3_Inspect@kimi": "L3 Inspect-joint-kimi",
        "RoboDojo_Agent_L3_Inspect_EEF@astra": "L3 Inspect-eef-astra",
        "RoboDojo_Agent_L3_Inspect_EEF@gpt55": "L3 Inspect-eef-gpt55",
        "RoboDojo_Agent_L3_Inspect_EEF@kimi": "L3 Inspect-eef-kimi",
    },
}

# Sort systems in the matrix header: L1 baselines first, unknown adapters last.
_LEVEL_RANK: dict[str, int] = {
    "Pi_05": 10,
    "G05": 11,
    "Xiaomi": 12,
    "Pi_05_Agent_L2_RPent": 23,
    "Pi_05_Agent_L2_RPent@qwen": 21,
    "Pi_05_Agent_L2_RPent@astra": 22,
    "Pi_05_Agent_L2_RPent@unknown": 23,
    "RoboDojo_Agent_L3_RPent": 42,
    "RoboDojo_Agent_L3_RPent@qwen": 40,
    "RoboDojo_Agent_L3_RPent@astra": 41,
    "RoboDojo_Agent_L3_RPent@unknown": 42,
    "RoboDojo_Agent_L3_Inspect@astra": 43,
    "RoboDojo_Agent_L3_Inspect@astra-icl": 44,
    "RoboDojo_Agent_L3_Inspect@gpt55": 45,
    "RoboDojo_Agent_L3_Inspect@gpt55-icl": 46,
    "RoboDojo_Agent_L3_Inspect@kimi": 47,
    "RoboDojo_Agent_L3_Inspect@kimi-icl": 48,
    "RoboDojo_Agent_L3_Inspect": 48,
    "RoboDojo_Agent_L3_Inspect_EEF@astra": 49,
    "RoboDojo_Agent_L3_Inspect_EEF@astra-icl": 50,
    "RoboDojo_Agent_L3_Inspect_EEF@gpt55": 51,
    "RoboDojo_Agent_L3_Inspect_EEF@gpt55-icl": 52,
    "RoboDojo_Agent_L3_Inspect_EEF@kimi": 53,
    "RoboDojo_Agent_L3_Inspect_EEF@kimi-icl": 54,
    "RoboDojo_Agent_L3_Inspect_EEF": 54,
}


def _icl_split(policy_name: str) -> tuple[str, str] | None:
    """``(base_condition, icl_tail)`` when this column is an ICL variant.

    ``RoboDojo_Agent_L3_Inspect_EEF@astra-icl-text-balanced10-v1`` splits into
    base ``…@astra`` and tail ``icl-text-balanced10-v1``.
    """
    adapter, sep, rest = policy_name.partition("@")
    if not sep:
        return None
    index = rest.find("-icl")
    if index < 0:
        return None
    planner = rest[:index]
    icl_tail = rest[index + 1 :]  # drop the hyphen before ``icl``
    if not planner or not icl_tail.startswith("icl"):
        return None
    return f"{adapter}@{planner}", icl_tail


def level_label(policy_name: str) -> str:
    """System display name for a column, falling back to the directory name."""
    if policy_name in LEVEL_LABELS:
        return LEVEL_LABELS[policy_name]
    split = _icl_split(policy_name)
    if split is not None:
        base, icl_tail = split
        labeled = LEVEL_LABELS.get(base)
        if labeled:
            return f"{labeled}-{icl_tail}"
    return policy_name


def level_sort_key(policy_name: str) -> tuple[int, str]:
    if policy_name in _LEVEL_RANK:
        return (_LEVEL_RANK[policy_name], policy_name)
    split = _icl_split(policy_name)
    if split is not None:
        base, _ = split
        return (_LEVEL_RANK.get(base, 998) + 1, policy_name)
    return (_LEVEL_RANK.get(policy_name, 999), policy_name)


def viewer_kind(policy_name: str) -> str:
    """Trace format associated with a historical policy name."""
    directory = policy_name.partition("@")[0]
    return "inspect" if directory.startswith("RoboDojo_Agent_L3_Inspect") else "rpent"
