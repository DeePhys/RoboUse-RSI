"""RoboICL episode adapter, preserving the upstream policy and rollout loop."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from agent.llm_client import provider_profile
from config.settings import ROOT, RunConfig
from memory.compressor import history_contract
from memory.store import reference_directory


class RoboICLPolicy:
    """An episode-level integration, not an RPent Toolkit implementation.

    The owned runner keeps reset/update_obs/get_action, rejection handling and
    finalize in one upstream process boundary. No upstream imports enter the
    OpenRSI process (both projects have top-level packages such as utils).
    """

    def __init__(self, config: RunConfig):
        self.config = config
        lock = json.loads((ROOT / "third_party/roboicl.lock.json").read_text())
        self.expected_commit = lock["commit"]

    def validate_source(self) -> str:
        root = self.config.source_root
        if not (root / "roboicl/run.py").is_file():
            raise FileNotFoundError(
                "Initialize third_party/RoboICL: git submodule update --init --recursive"
            )
        commit = subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", "HEAD"], text=True
        ).strip()
        if commit != self.expected_commit:
            raise ValueError(
                f"RoboICL revision {commit} differs from pinned {self.expected_commit}"
            )
        dirty = subprocess.check_output(
            [
                "git",
                "-C",
                str(root),
                "status",
                "--porcelain",
                "--untracked-files=all",
                "--ignore-submodules=all",
            ],
            text=True,
        ).strip()
        if dirty:
            raise ValueError("RoboICL source has local changes; use a clean pinned checkout")
        return commit

    def profile(self) -> dict:
        name = "one_shot_j12_b12.json" if self.config.shots else "zero_shot_b25.json"
        path = self.config.source_root / "configs/protocols" / name
        profile = json.loads(path.read_text())
        profile["model"] = self.config.model
        endpoint = self.config.endpoint or os.environ.get("ASTRA_ENDPOINT")
        return provider_profile(profile, endpoint)

    def describe(self) -> dict:
        self.validate_source()
        task_file = self.config.source_root / "configs/tasks" / f"{self.config.task}.json"
        if not task_file.is_file():
            raise ValueError(f"Unknown RoboICL task: {self.config.task}")
        profile = self.profile()
        reference = reference_directory(self.config, profile)
        return {
            "method": "roboicl",
            "source_commit": self.expected_commit,
            "config": self.config.to_dict(),
            "profile": profile,
            "reference": str(reference) if reference else None,
            "history": history_contract(profile),
            "integration": "upstream_episode_runner",
        }

    def command(self, profile_path: Path, results_root: Path, mode: str = "run") -> list[str]:
        if mode not in ("run", "check", "capture"):
            raise ValueError(f"Unknown run mode: {mode}")
        c = self.config
        command = [
            str(c.policy_python),
            "-u",
            str(c.source_root / "roboicl/run.py"),
            c.task,
            "--shots",
            str(c.shots),
            "--seed",
            str(c.seed),
            "--layout",
            str(c.layout),
            "--variant",
            c.variant,
            "--gpu",
            str(c.gpu),
            "--model",
            c.model,
            "--reasoning-effort",
            c.reasoning_effort,
            "--profile",
            str(profile_path),
            "--data-root",
            str(c.data_root),
            "--results-root",
            str(results_root),
            "--sim-python",
            str(c.sim_python),
            "--policy-python",
            str(c.policy_python),
        ]
        if c.conda_exe:
            command += ["--conda-exe", str(c.conda_exe)]
        if mode == "check":
            command.append("--dry-run")
        elif mode == "capture":
            command.append("--capture-only")
        return command
