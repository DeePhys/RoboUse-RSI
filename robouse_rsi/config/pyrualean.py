"""Public PyRUA-Lean code-policy preset."""

from dataclasses import dataclass, field

from robouse_rsi.config.code_policy import CodePolicyConfig


@dataclass(frozen=True)
class PyRUALeanConfig(CodePolicyConfig):
    prompt_file: str | None = None
    services: dict = field(default_factory=dict)
    bindings: dict = field(default_factory=dict)
    policy: dict | None = None

    @property
    def primitives(self):
        return "full" if self.policy is not None else "no-vla"

    def __post_init__(self):
        super().__post_init__()
        if self.prompt_file is not None:
            from robouse_rsi.config.prompt_sources import read_prompt

            read_prompt(self.prompt_file)
        from robouse_rsi.config.services import parse_services

        _, roles = parse_services(self.services, self.bindings)
        if self.policy is None:
            if self.services or self.bindings:
                raise ValueError("Policy services require a policy binding")
            return
        if not isinstance(self.policy, dict) or set(self.policy) - {
            "role",
            "observation_format",
            "max_chunks",
            "max_steps",
        }:
            raise ValueError("Invalid code-policy VLA settings")
        binding = roles.get(self.policy.get("role"))
        if binding is None or not {"reset", "predict_actions"} <= set(binding.operations):
            raise ValueError("Policy role must support reset and predict_actions")
        if self.policy.get("observation_format", "robodojo") != "robodojo":
            raise ValueError("This native host requires RoboDojo policy observations")
        for key, default in (("max_chunks", 8), ("max_steps", 400)):
            if type(self.policy.get(key, default)) is not int or self.policy.get(key, default) < 1:
                raise ValueError(f"policy.{key} must be positive")
