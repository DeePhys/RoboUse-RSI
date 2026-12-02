"""Explicit intervention strategy settings, independent of model and benchmark."""

from dataclasses import dataclass
from pathlib import Path

from robouse_rsi.config.documents import load_mapping


@dataclass(frozen=True)
class PlanRules:
    require_repair_before_policy: bool = False
    require_policy_before_close: bool = False
    require_lift_after_close: bool = False
    reject_repeated_plans: bool = False
    rewrite_plans: bool = False

    def __post_init__(self):
        if any(type(value) is not bool for value in vars(self).values()):
            raise ValueError("Plan rule switches must be booleans")

    @classmethod
    def profile(cls, name="generic"):
        profiles = load_mapping(Path(__file__).parent / "defaults/intervention.json")["profiles"]
        if name not in profiles:
            raise ValueError(f"Unknown intervention profile: {name}")
        return cls(**profiles[name])

    @classmethod
    def from_environment(cls, environment):
        # Resolve at the runtime boundary; explicit files take precedence over named profiles.
        if environment.get("ROBOUSE_RSI_INTERVENTION_CONFIG"):
            return cls(**load_mapping(environment["ROBOUSE_RSI_INTERVENTION_CONFIG"]))
        profile = environment.get("ROBOUSE_RSI_INTERVENTION_PROFILE", "generic")
        return cls.profile(profile)


def rules_for(owner):
    return getattr(owner, "plan_rules", PlanRules())
