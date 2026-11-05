"""Public PyRUA-Lean code-policy preset."""

from dataclasses import dataclass

from openrsi.config.code_policy import CodePolicyConfig


@dataclass(frozen=True)
class PyRUALeanConfig(CodePolicyConfig):
    pass
