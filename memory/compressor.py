"""Report the selected upstream history policy without reimplementing it.

RoboICL's LiveTrajectoryMemory owns anchored interaction history, including
actual action receipts and the latest observation. This module is descriptive;
it never trims model messages or changes the policy's memory semantics.
"""


def history_contract(profile: dict) -> dict:
    settings = profile["harness_overrides"]
    return {
        "implementation": "roboicl.policy.trajectory_memory.LiveTrajectoryMemory",
        "live_anchor_count": settings["live_anchor_count"],
        "live_retain_latest": settings.get("live_retain_latest", False),
        "train_chunk_count": profile["train_chunk_count"],
    }
