# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by RoboUse-RSI.
"""RoboICL recipe: expert context, anchored live memory and action constraints."""

import json
import os
from copy import deepcopy

from robouse_rsi.config.icl import load_config
from robouse_rsi.context.assembly.cache import anchored_breakpoints
from robouse_rsi.context.assembly.image_budget import assert_image_budget, reference_image_count
from robouse_rsi.context.memory.trajectory import TrajectoryMemory
from robouse_rsi.execution.policies.action_dialogue import ActionDialogue
from robouse_rsi.integrations.benchmarks.observations.action_dialogue import RoboDojoObservations
from robouse_rsi.integrations.benchmarks.references.robodojo.dialogue import (
    build_reference_context,
    load_reference,
    restore_reference_checks,
)
from robouse_rsi.methods.robo_icl.memory import AnchoredTrajectoryMemory
from robouse_rsi.methods.robo_icl.prompt_rendering import control_prompt
from robouse_rsi.robotics.representations.conversion import convert_action_tensor, validate_actions
from robouse_rsi.utils.serialization import plain


class ICLAgent(ActionDialogue):
    def __init__(self, cfg):
        self.memory_selector = cfg.get("memory_selector")
        if self.memory_selector is None and os.environ.get("ROBOUSE_RSI_MEMORY_SELECTOR"):
            self.memory_selector = json.loads(os.environ["ROBOUSE_RSI_MEMORY_SELECTOR"])
        self.memory_strategy = cfg.get("memory_strategy", "full")
        if self.memory_strategy not in ("full", "anchored"):
            raise ValueError("memory_strategy must be full or anchored")
        self.dialogue_config = load_config(os.environ.get("ASTRA_HARNESS_CONFIG"))
        self.demo = None
        self.reference_path = os.environ.get("ASTRA_DEMO_MANIFEST")
        super().__init__(cfg, self.dialogue_config, RoboDojoObservations())
        self.demo, self.train_reference_checks = load_reference(
            self.reference_path, self.dialogue_config
        )
        self.mark_observation_end = bool(self.dialogue_config.live_anchor_count)
        c = self.dialogue_config
        self.image_budget_plan = None
        if c.live_anchor_count and c.max_context_images is not None:
            train_images = reference_image_count(
                self.demo,
                cameras=c.demo_cameras,
                frame0_cameras=c.demo_frame0_cameras,
                image_layout=c.image_layout,
                include_result_observations=c.train_result_observations,
            )
            self.image_budget_plan = assert_image_budget(
                train_images,
                c.live_anchor_count,
                c.feedback_cameras,
                c.image_layout,
                max_images=c.max_context_images,
                retain_latest=c.live_retain_latest,
            )
            self._log(
                "image_budget.jsonl", {"phase": "manifest_admission", **self.image_budget_plan}
            )
        sources = cfg.get("prompt_files")
        if sources is None and os.environ.get("ROBOUSE_RSI_POLICY_PROMPT_FILES"):
            sources = json.loads(os.environ["ROBOUSE_RSI_POLICY_PROMPT_FILES"])
        self.prompt = control_prompt(c, sources)
        self.base_prompt = self.prompt
        # Keep serialization/config immutable throughout a conversation.
        self.frozen_tools = self._tools()

    def reset(self):
        super().reset()
        self.head_calibration_context = None
        self.train_reference_checks = restore_reference_checks(self.demo, self.reference_path)

    def create_memory(self):
        c = self.dialogue_config
        memory = (
            AnchoredTrajectoryMemory(
                c.live_anchor_count, c.live_anchor_interval, retain_latest=c.live_retain_latest
            )
            if self.memory_strategy == "anchored"
            else TrajectoryMemory()
        )
        if self.memory_selector is not None:
            from robouse_rsi.config.memory_selection import build_trajectory_selector

            memory = TrajectoryMemory(
                selection=build_trajectory_selector({"selector": self.memory_selector})
            )
        return memory

    def _accept_metadata(self, meta):
        if meta.get("head_calibration_context") is not None:
            if self.head_calibration_context is not None or self.archive:
                raise ValueError("Head calibration can only initialize an empty episode")
            self.head_calibration_context = plain(meta["head_calibration_context"])
            self._log("head_calibration_context.jsonl", self.head_calibration_context)
            # A portable bundle may already carry a verified source audit.
            if getattr(self, "demo", None) and self.train_reference_checks is None:
                from robouse_rsi.integrations.benchmarks.references.robodojo.reference_checks import (
                    verify_training_manifest,
                )

                self.train_reference_checks = verify_training_manifest(self.demo)
                self._log("train_reference_checks.jsonl", self.train_reference_checks)

    def _tools(self):
        c = self.dialogue_config
        return [
            {
                "type": "function",
                "name": "act",
                "strict": True,
                "description": (
                    "Submit predicted action tensor [T,14]. Receive actual executed range and current RGB views."
                    if c.feedback_frames == 1
                    else "Submit predicted action tensor [T,14]. Receive actual executed range and RGB samples."
                ),
                "parameters": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "actions": {
                            "type": "array",
                            "minItems": c.predict_horizon if c.fixed_predict_horizon else 1,
                            "maxItems": c.predict_horizon,
                            "items": {
                                "type": "array",
                                "minItems": 14,
                                "maxItems": 14,
                                "items": {"type": "number"},
                            },
                        },
                        "execution_note": {"type": "string", "maxLength": 400},
                    },
                    "required": ["actions", "execution_note"],
                },
            }
        ]

    def prepare_context(self):
        prompt, messages, self.train_reference_checks = build_reference_context(
            reference=self.demo,
            checks=self.train_reference_checks,
            base_prompt=self.base_prompt,
            config=self.dialogue_config,
            observation=self.archive[self.step],
            step=self.step,
            head_calibration=self.head_calibration_context,
            convert_tensor=self._convert_tensor,
        )
        c = self.dialogue_config
        if self.live_memory and c.max_context_images is not None:
            fixed_images = sum(
                part.get("type") == "input_image"
                for item in messages
                for part in item.get("content", [])
            )
            self.image_budget_plan = assert_image_budget(
                fixed_images,
                c.live_anchor_count,
                c.feedback_cameras,
                c.image_layout,
                max_images=c.max_context_images,
                retain_latest=c.live_retain_latest,
            )
            self._log("image_budget.jsonl", {"phase": "assembled_prefix", **self.image_budget_plan})
        return prompt, messages

    def _request_inputs(self):
        self.cache_boundaries = []
        if self.live_memory:

            def observation(step):
                return {
                    "role": "user",
                    "content": self._observations([step], self.dialogue_config.feedback_cameras),
                }

            live, stable_live_length = self.live_memory.render_with_frontier(
                observation(0),
                self.step,
                observation,
                tail=self.messages[self.live_history_tail_start :],
            )
            inputs = deepcopy(self.messages[: self.fixed_prefix_length]) + live
            boundaries = []
            if (
                self.dialogue_config.rolling_history_cache
                and self.dialogue_config.cache_mode == "implicit"
            ):
                boundaries = anchored_breakpoints(
                    inputs, self.fixed_prefix_length, stable_live_length
                )
            self.cache_boundaries = boundaries
            self._log(
                "cache_breakpoints.jsonl",
                {
                    "turn": self.turns + 1,
                    "mode": "anchored_chunks",
                    "history_boundaries": boundaries,
                    "fixed_prefix_length": self.fixed_prefix_length,
                    "note": "Explicit text boundaries end at the latest fixed anchor. Growing merged gaps and the rolling latest chunk remain unmarked until an anchor freezes them. Eligibility only; hits require provider usage.",
                },
            )
            self._log(
                "context_window.jsonl",
                {
                    "turn": self.turns + 1,
                    "mode": "anchored_chunks",
                    **self.live_memory.stats,
                    "anchors_local_only": list(self.live_memory.anchors),
                    "fixed_train_prefix_unchanged": True,
                    "local_archive_unchanged": True,
                },
            )
            return inputs
        return super()._request_inputs()

    def _observed_state_safety_hold(self, reason):
        """Return one bounded, local no-motion step or ``None`` without a bound.

        The action is reconstructed exclusively from the latest whitelisted
        proprioception. In particular, gripper targets are copied verbatim; no
        default/open/closed value is guessed. One accepted hold creates a new
        observation. The two nested correction paths and transport retry count
        therefore have a finite product with the episode's native step limit.
        """
        entry = self.archive[self.step]
        maximum = entry.get("max_episode_steps")
        if type(maximum) is not int or not 0 <= self.step < maximum:
            return None
        state = entry["state"]
        try:
            raw = [
                {
                    "mode": "joint",
                    "left": deepcopy(state["left_arm_joint_state"]),
                    "left_gripper": state["left_ee_joint_state"][0],
                    "right": deepcopy(state["right_arm_joint_state"]),
                    "right_gripper": state["right_ee_joint_state"][0],
                }
            ]
            hold = validate_actions(raw, 1, state)
        except (KeyError, IndexError, TypeError, ValueError):
            # Missing/invalid proprioception must never be replaced by guessed
            # arm or gripper commands.
            return None
        self.local_safety_holds += 1
        remaining_steps = maximum - self.step
        correction_width = self.dialogue_config.max_action_corrections + 1
        self.pending = {
            "start": self.step,
            "predicted": 1,
            "returned": 1,
            "execution_note": "Local observed-state safety hold.",
            "local_safety_hold": {
                "reason": str(reason)[:500],
                "index": self.local_safety_holds,
            },
        }
        self._log(
            "safety_holds.jsonl",
            {
                "turn": self.turns,
                "step": self.step,
                "event": "dispatched",
                "reason": str(reason)[:500],
                "rejected_action_executed": False,
                "arm_targets": "latest_observed_joint_state",
                "gripper_targets": "latest_observed_commanded_state",
                "remaining_episode_steps": remaining_steps,
                "max_additional_provider_attempts": (
                    remaining_steps
                    * correction_width
                    * correction_width
                    * self.dialogue_config.max_transport_attempts
                ),
            },
        )
        return hold

    def _convert_tensor(self, rows, state):
        return convert_action_tensor(rows, state, self.dialogue_config)
