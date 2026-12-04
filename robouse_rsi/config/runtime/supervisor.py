"""Dependency-free configuration for the runtime supervisor.

Machine-specific runtime paths remain environment variables in ``environment/env.sh``.
Reading Settings never executes that file, imports a simulator, or creates files.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from robouse_rsi.config.runtime.cli_defaults import engine_model
from robouse_rsi.utils.paths import PROJECT_ROOT

SUPPORTED_FAMILIES = ("pi05", "cosmos", "robotwin")
REPO_ROOT = PROJECT_ROOT


@dataclass(frozen=True)
class Settings:
    repo_root: Path = REPO_ROOT
    family: str = "pi05"
    engine: str = "qwen"
    model: str = "qwen38"
    lanes: int = 1
    sim_gpus: int = 1
    arm: str = "both"
    episodes: str = "smoke"
    experiment_name: str | None = None
    one_shot: bool = False
    environment: Mapping[str, str] = field(default_factory=dict, repr=False)

    def validate(self) -> None:
        if self.family not in SUPPORTED_FAMILIES:
            raise ValueError(f"family must be one of {', '.join(SUPPORTED_FAMILIES)}")
        for name in ("lanes", "sim_gpus"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{name} must be a positive integer")
        if self.arm not in ("both", "treat", "ctrl"):
            raise ValueError("arm must be both, treat or ctrl")
        if self.engine not in ("qwen", "api", "codex", "claude"):
            raise ValueError("engine must be qwen, api, codex or claude")
        if not self.episodes:
            raise ValueError("episodes must not be empty")
        if self.experiment_name is not None:
            from robouse_rsi.config.evaluation.experiment import validate_experiment

            validate_experiment({"name": self.experiment_name})

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None, **overrides: object) -> Settings:
        env = dict(os.environ if environ is None else environ)
        engine = env.get("ENGINE", "qwen")
        if env.get("CTRL_ONLY") == "1":
            arm = "ctrl"
        elif env.get("SKIP_CONTROL") == "1":
            arm = "treat"
        else:
            arm = "both"
        values: dict[str, object] = {
            "repo_root": Path(env.get("JUDGE_REPO_ROOT", str(REPO_ROOT))).expanduser(),
            "family": env.get("FAMILY_OVERRIDE", "pi05"),
            "engine": engine,
            "model": env.get(
                "MODEL",
                engine_model(engine)
                if engine in {"qwen", "api", "codex", "claude"}
                else engine_model("qwen"),
            ),
            "lanes": int(env.get("LANES", "1")),
            "sim_gpus": int(env.get("NGPU", "1")),
            "arm": arm,
            "episodes": env.get("EPISODES", "smoke"),
            "experiment_name": env.get("ROBOUSE_RSI_EXPERIMENT_NAME"),
            "one_shot": int(env.get("FEWSHOT", "0")) > 0,
            "environment": env,
        }
        values.update(overrides)
        settings = cls(**values)
        settings.validate()
        return settings

    def run_args(self, *, dry_run: bool = False) -> list[str]:
        self.validate()
        args = [
            "run",
            self.family,
            self.episodes,
            "--lanes",
            str(self.lanes),
            "--sim-gpus",
            str(self.sim_gpus),
            "--arm",
            self.arm,
        ]
        if self.experiment_name:
            args.extend(("--experiment-name", self.experiment_name))
        if self.one_shot:
            args.append("--one-shot")
        if dry_run:
            args.append("--dry-run")
        return args

    def subprocess_env(self) -> dict[str, str]:
        self.validate()
        env = {
            **os.environ,
            **self.environment,
            "ENGINE": self.engine,
            "MODEL": self.model,
            "JUDGE_REPO_ROOT": str(self.repo_root),
        }
        root = Path(self.repo_root).resolve()
        env["PYTHONPATH"] = os.pathsep.join(filter(None, (str(root), env.get("PYTHONPATH"))))
        return env

    @property
    def runs_dir(self) -> Path:
        return Path(self.repo_root) / "runs"

    @property
    def prompts_dir(self) -> Path:
        return Path(self.repo_root) / "robouse_rsi" / "orchestration" / "supervision" / "prompts"
