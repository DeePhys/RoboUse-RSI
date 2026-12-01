# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by RoboUse-RSI.
"""Action-chunk dialogue with executed feedback and pluggable context selection.

Subclasses provide the action schema, conversion and fixed context. Observation
adapters define the benchmark whitelist; the default memory retains all chunks.
"""

import hashlib
import json
import os
from copy import deepcopy
from dataclasses import asdict
from uuid import uuid4

import numpy as np

from robouse_rsi.config.image_profiles import image_encoding
from robouse_rsi.context.assembly.cache import history_breakpoints, observation_end
from robouse_rsi.context.assembly.observation_images import camera_input_parts
from robouse_rsi.context.memory.trajectory import TrajectoryMemory
from robouse_rsi.execution.policies.model_session import ModelSession
from robouse_rsi.execution.policies.requests import BudgetExceeded
from robouse_rsi.integrations.providers.responses_protocol import (
    canonical_tool_history,
    without_reasoning_replay,
)
from robouse_rsi.utils.image.processing import prompt_image
from robouse_rsi.utils.serialization import plain


def sample_steps(available, count, include_endpoints=True):
    steps = sorted(set(available))
    if not steps:
        raise ValueError("No observed frames in executed interval")
    count = min(count, len(steps))
    if count == 1:
        return [steps[-1]]
    if include_endpoints:
        indices = np.linspace(0, len(steps) - 1, count).round().astype(int)
    else:
        indices = np.linspace(0, len(steps) - 1, count + 2)[1:-1].round().astype(int)
    return [steps[i] for i in sorted(set(indices.tolist()))]


class ActionDialogue(ModelSession):
    def __init__(self, cfg, dialogue_config, observation_adapter):
        super().__init__(cfg, dialogue_config)
        self.observation_adapter = observation_adapter
        self.mark_observation_end = False
        self.reset()

    def create_memory(self):
        """Override to select another view while retaining the complete local record."""
        return TrajectoryMemory()

    def _accept_metadata(self, metadata):
        """Optional benchmark metadata hook; called before archiving a new observation."""

    def _tools(self):
        raise NotImplementedError("Define the action tool contract")

    def _convert_tensor(self, rows, state):
        raise NotImplementedError("Validate and decode action rows for the robot")

    def _observed_state_safety_hold(self, reason):
        return None

    def prepare_context(self):
        """Return a system prompt and fixed messages preceding live observations."""
        return self.base_prompt, [
            {
                "role": "user",
                "content": [{"type": "input_text", "text": self.archive[self.step]["instruction"]}],
            }
        ]

    def _initialize(self):
        self.prompt, self.messages = self.prepare_context()
        self.seen_call_ids.update(
            item["call_id"] for item in self.messages if item.get("type") == "function_call"
        )
        self.fixed_prefix_length = len(self.messages)
        digest_payload = {
            "model": self.model_name,
            "instructions": self.prompt,
            "tools": self.frozen_tools,
            "prefix": self.messages,
            "effort": self.effort,
        }
        self.stable_prefix_hash = hashlib.sha256(
            json.dumps(digest_payload, sort_keys=True).encode()
        ).hexdigest()
        self.messages.append({"role": "user", "content": self._observations([self.step])})
        if self.live_memory:
            self.live_memory.configure(self.archive[self.step].get("max_episode_steps"))
        self.live_history_tail_start = len(self.messages)

    def reset(self):
        self.archive = {}
        self.ledger = []
        self.decisions = []
        self.memory = ""
        self.step = None
        self.episode_id = uuid4().hex
        self.episode_dir = self.log_root / self.episode_id

        self.messages = []
        self.fixed_prefix_length = 1
        self.pending = None
        self.turns = 0
        self.stable_prefix_hash = None
        self.cache_input_tokens = 0
        self.cache_read_tokens = 0
        self.cache_write_tokens = 0
        self.cache_reported_responses = 0
        self.cache_hit_responses = 0
        self.seen_call_ids = set()
        self.last_active_payload = None
        self.returned_reasoning_items = []
        self.reasoning_replay_disabled = False
        self.live_memory = self.create_memory()
        self.live_history_tail_start = None
        self.controller_rejection_streak = 0
        self.local_safety_holds = 0

    def update_obs(self, obs):
        meta = self.observation_adapter.metadata(obs)
        step = int(meta.get("step", len(self.archive)))
        if step in self.archive:
            self.step = step
            return
        self._accept_metadata(meta)
        entry = self.observation_adapter.encode(obs, step)
        self.archive[step] = entry
        self.step = step
        if meta.get("executed_action") is not None:
            submitted = plain(meta["executed_action"])
            self.ledger.append(
                {
                    "resulting_step": step,
                    "executed_action": submitted,
                    "state_after": entry["state"],
                    "tracking": self.observation_adapter.tracking(submitted, entry["state"]),
                }
            )
            if meta.get("controller_event"):
                self.ledger[-1]["controller_event"] = plain(meta["controller_event"])
        self._log("observations.jsonl", entry)

    def update_obs_batch(self, obs):
        if len(obs) != 1:
            raise ValueError("Use one action dialogue session per environment")
        self.update_obs(obs[0])

    def get_action_batch(self, env_idx_list=None):
        return [self.get_action()]

    def _observations(self, steps, cameras=None):
        cameras = self.observation_adapter.cameras if cameras is None else cameras
        content = []
        for step in steps:
            entry = self.archive[step]
            state = {"observation_step": step, "robot_state": entry["state"]}
            content.append({"type": "input_text", "text": json.dumps(state, ensure_ascii=False)})
            c = self.dialogue_config
            images = {
                camera: prompt_image(entry["images"][camera], image_encoding(c.image_profile))
                for camera in cameras
            }
            content.extend(
                camera_input_parts(
                    step,
                    images,
                    cameras,
                    profile=c.image_profile,
                    detail=c.image_detail,
                    image_layout=c.image_layout,
                )
            )
            if self.mark_observation_end:
                content.append(observation_end(step))
        return content

    def notify_action_rejection(self, obs):
        """Execution-side rejection after IK, before any physical action step.

        This is not an observation update: duplicate-step observations are
        intentionally ignored by the archive and must not invent execution.
        """
        step, event = obs["step"], obs["event"]
        if self.pending is None or step != self.step:
            raise ValueError("Controller rejection requires a pending action at the latest step")
        if (
            event.get("type") != "action_rejected_ik_continuity"
            or event.get("rejected_action_executed") is not False
            or event.get("action_index") != step - self.pending["start"]
            or event.get("discarded_commands")
            != self.pending["returned"] - (step - self.pending["start"])
            or self.pending.get("local_safety_hold")
            or "controller_rejection" in self.pending
        ):
            raise ValueError("Invalid or duplicate controller rejection")
        self.pending["controller_rejection"] = deepcopy(event)
        self.controller_rejection_streak = (
            self.controller_rejection_streak + 1 if step == self.pending["start"] else 0
        )
        self._log(
            "controller_rejections.jsonl",
            {"step": step, "call_id": self.pending["call_id"], **event},
        )

    def _commit_feedback(self, terminal=False):
        if self.pending is None:
            return
        start = self.pending["start"]
        records = [r for r in self.ledger if start < r["resulting_step"] <= self.step]
        expected_ids = list(range(start + 1, self.step + 1))
        if [r["resulting_step"] for r in records] != expected_ids:
            raise ValueError(
                "Missing execution receipts; will not infer execution from elapsed time"
            )
        rejection = self.pending.get("controller_rejection")
        if not records and not terminal and rejection is None:
            raise ValueError(
                "Pending act has no executed observation; duplicate inference prohibited"
            )
        if len(records) > self.pending["returned"]:
            raise ValueError("Observed more actions than dispatched")
        if records:
            self.controller_rejection_streak = 0
        steps = sample_steps(
            [s for s in self.archive if start <= s <= self.step],
            self.dialogue_config.feedback_frames,
            self.dialogue_config.include_endpoints,
        )
        command_ledger = [
            {"step": r["resulting_step"], "command": r["executed_action"]} for r in records
        ]
        receipt = {
            "executed_step_interval": [start, self.step],
            "predicted_steps": self.pending["predicted"],
            "dispatched_steps": self.pending["returned"],
            "executed_steps": len(records),
            "unexecuted_steps": self.pending["predicted"] - len(records),
            "executed_prediction_indices_inclusive": [0, len(records) - 1] if records else [],
            "executed_command_ledger_sha256": hashlib.sha256(
                json.dumps(command_ledger, sort_keys=True).encode()
            ).hexdigest(),
            "last_submitted_command": records[-1]["executed_action"] if records else {},
            "latest_tracking": records[-1].get("tracking", {}) if records else {},
            "controller_events": (
                [r["controller_event"] for r in records if "controller_event" in r]
                + ([rejection] if rejection is not None else [])
            ),
            "sampled_steps": steps,
            "terminal": terminal,
            "success": "not supplied to policy; infer progress from RGB only",
        }
        if self.pending.get("local_safety_hold"):
            if rejection is not None or len(records) != 1 or self.step != start + 1:
                raise ValueError("Local safety hold requires exactly one executed observation")
            notice = {
                "type": "local_safety_hold_result",
                "executed": True,
                "executed_step_interval": [start, self.step],
                "arm_targets": "copied from the latest observed joint state",
                "gripper_targets": "copied from the latest observed commanded state",
                "reason": self.pending["local_safety_hold"]["reason"],
                "recovery": (
                    "The rejected proposal was not executed. A new observation follows; "
                    "replan from it without compensating for rejected motion."
                ),
            }
            self.messages.append(
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "input_text",
                            "text": json.dumps(notice, ensure_ascii=False),
                        }
                    ],
                }
            )
            if self.live_memory:
                self.live_memory.capture(
                    start,
                    self.step,
                    self.messages[self.live_history_tail_start :],
                    summary={
                        "executed_steps": 1,
                        "predicted_steps": 1,
                        "discarded_prediction_steps": 0,
                        "execution_note": "Local observed-state safety hold.",
                        "controller_interrupted": False,
                        "local_safety_hold": True,
                    },
                )
            visual = self._observations(steps, self.dialogue_config.feedback_cameras)
            extra_cameras = tuple(
                camera
                for camera in self.dialogue_config.endpoint_cameras
                if camera not in self.dialogue_config.feedback_cameras or self.step not in steps
            )
            if extra_cameras:
                visual.extend(self._observations([self.step], extra_cameras))
            self.messages.append({"role": "user", "content": visual})
            self.live_history_tail_start = len(self.messages)
            self._log(
                "safety_holds.jsonl",
                {
                    "turn": self.turns,
                    **notice,
                    "full_executed_commands_local_only": command_ledger,
                },
            )
            self.pending = None
            return
        self.messages.append(
            {
                "type": "function_call_output",
                "call_id": self.pending["call_id"],
                "output": json.dumps(receipt, ensure_ascii=False),
            }
        )
        if self.live_memory and records:
            self.live_memory.capture(
                start,
                self.step,
                self.messages[self.live_history_tail_start :],
                summary={
                    "executed_steps": len(records),
                    "predicted_steps": self.pending["predicted"],
                    "discarded_prediction_steps": self.pending["predicted"] - len(records),
                    "execution_note": self.pending.get("execution_note", ""),
                    "controller_interrupted": bool(receipt["controller_events"]),
                },
            )
        if not records:
            # Retain the call/rejection in the current tail for correction. No
            # new RGB, ledger entry or anchor is created for zero execution.
            self._log(
                "tool_results.jsonl",
                {
                    "turn": self.turns,
                    "call_id": self.pending["call_id"],
                    **receipt,
                    "full_executed_commands_local_only": [],
                },
            )
            self.pending = None
            return
        # Archive each observation unchanged; the request view may omit old RGB.
        visual = self._observations(steps, self.dialogue_config.feedback_cameras)
        extra_cameras = tuple(
            camera
            for camera in self.dialogue_config.endpoint_cameras
            if camera not in self.dialogue_config.feedback_cameras or self.step not in steps
        )
        if extra_cameras:
            visual.extend(self._observations([self.step], extra_cameras))
        self.messages.append({"role": "user", "content": visual})
        self.live_history_tail_start = len(self.messages)
        self._log(
            "tool_results.jsonl",
            {
                "turn": self.turns,
                "call_id": self.pending["call_id"],
                **receipt,
                "full_executed_commands_local_only": command_ledger,
            },
        )
        self.pending = None

    def _request_inputs(self):
        self.cache_boundaries = []
        if self.live_memory:

            def observation(step):
                return {
                    "role": "user",
                    "content": self._observations([step], self.dialogue_config.feedback_cameras),
                }

            live, _ = self.live_memory.render_with_frontier(
                observation(0),
                self.step,
                observation,
                tail=self.messages[self.live_history_tail_start :],
            )
            return deepcopy(self.messages[: self.fixed_prefix_length]) + live
        inputs = deepcopy(self.messages)
        window = self.dialogue_config.visual_history_batches
        if not window:
            return inputs
        visual = [
            index
            for index, item in enumerate(inputs)
            if index >= self.fixed_prefix_length
            and item.get("role") == "user"
            and isinstance(item.get("content"), list)
            and any(part.get("type") == "input_image" for part in item["content"])
        ]
        every = self.dialogue_config.visual_history_prune_every
        # At most window+every-1 live batches. Never mutate a wire prefix each turn
        # when batching is enabled; callers must size this against their image cap.
        trim_count = max(0, (len(visual) - window) // every * every)
        trimmed = visual[:trim_count]
        omitted = 0
        for index in trimmed:
            content = inputs[index]["content"]
            omitted += sum(part.get("type") == "input_image" for part in content)
            placeholder = {
                "type": "input_text",
                "text": "Earlier RGB omitted by the configured visual-history window; text/state/action receipts are retained. "
                "Use the newer RGB below for current geometry.",
            }
            inputs[index]["content"] = [
                deepcopy(placeholder) if part.get("type") == "input_image" else part
                for part in content
            ]
        boundaries = []
        if (
            self.dialogue_config.rolling_history_cache
            and self.dialogue_config.cache_mode == "implicit"
        ):
            boundaries = history_breakpoints(
                inputs, self.messages, visual, trim_count, every, self.fixed_prefix_length
            )
            self.cache_boundaries = boundaries
            self._log(
                "cache_breakpoints.jsonl",
                {
                    "turn": self.turns + 1,
                    "trimmed_live_batches": trim_count,
                    "history_boundaries": boundaries,
                    "fixed_prefix_length": self.fixed_prefix_length,
                    "note": "Boundary placement only; cache hits require provider usage evidence.",
                },
            )
        self._log(
            "context_window.jsonl",
            {
                "turn": self.turns + 1,
                "visual_history_batches": window,
                "omitted_live_images": omitted,
                "retained_live_batches": len(visual) - trim_count,
                "prune_every": every,
                "fixed_train_prefix_unchanged": True,
                "local_archive_unchanged": True,
            },
        )
        return inputs

    def build_payload(self):
        if self.step is None:
            raise ValueError("Observation required")
        if not self.messages:
            self._initialize()
        self._commit_feedback()
        payload = {
            "model": self.model_name,
            "instructions": self.prompt,
            "tools": deepcopy(self.frozen_tools),
            "input": self._request_inputs(),
            "tool_choice": {"type": "function", "name": "act"},
            "parallel_tool_calls": False,
            "store": False,
            "reasoning": {"effort": self.effort},
        }
        if (
            self.dialogue_config.max_output_tokens is not None
            and os.environ.get("ASTRA_OMIT_MAX_OUTPUT_TOKENS") != "1"
        ):
            payload["max_output_tokens"] = self.max_output
        if self.dialogue_config.preserve_reasoning:
            payload["include"] = ["reasoning.encrypted_content"]
            payload["reasoning"]["context"] = "all_turns"
        if self.dialogue_config.reasoning_summary != "omit":
            payload["reasoning"]["summary"] = self.dialogue_config.reasoning_summary
        if self.dialogue_config.cache_mode == "implicit":
            fixed = self.fixed_prefix_length - 1
            payload["cache_boundaries"] = [
                {
                    "input_index": fixed,
                    "content_index": len(payload["input"][fixed]["content"]) - 1,
                },
                *self.cache_boundaries,
            ]
            payload["prompt_cache_options"] = {"mode": "implicit", "ttl": "30m"}
            payload["prompt_cache_key"] = "robodojo-" + self.stable_prefix_hash[:32]
        if self.reasoning_replay_disabled:
            payload, _ = without_reasoning_replay(payload)
        return payload

    def get_action(self):
        for correction in range(self.dialogue_config.max_action_corrections + 1):
            returned = self._get_action_once(
                allow_correction=correction < self.dialogue_config.max_action_corrections
            )
            if returned is not None:
                return returned
        raise RuntimeError("Unreachable action correction state")

    def _get_action_once(self, allow_correction=False):
        if (
            self.dialogue_config.max_turns is not None
            and self.turns >= self.dialogue_config.max_turns
        ):
            self.finalize()
            raise BudgetExceeded("harness_timeout: max_dialogue_turns reached")
        payload = self.build_payload()
        if self.controller_rejection_streak > self.dialogue_config.max_action_corrections:
            hold = self._observed_state_safety_hold(
                "Consecutive zero-step IK rejection correction limit reached"
            )
            if hold is not None:
                return hold
            raise ValueError(
                "Action correction limit reached; bounded observed-state hold unavailable"
            )
        self.payload_metrics(payload)
        self.last_active_payload = None
        response = self._request(payload)
        if self._time_limit_reached():
            raise BudgetExceeded(
                "harness_timeout: response arrived after deadline; no action dispatched"
            )
        self.turns += 1
        accepted_payload = self.last_active_payload or payload
        accepted_metrics = self.payload_metrics(accepted_payload)
        self._log(
            "exchanges.jsonl",
            {
                "turn": self.turns,
                "step": self.step,
                "request": accepted_payload,
                "response": response,
                "payload_metrics": accepted_metrics,
            },
        )
        outputs = response.get("output", [])
        self.returned_reasoning_items.extend(
            deepcopy([item for item in outputs if item.get("type") == "reasoning"])
        )
        calls = [item for item in outputs if item.get("type") == "function_call"]
        if len(calls) != 1 or calls[0]["name"] != "act":
            raise ValueError("Expected one act tensor, no automatic retry")
        call_id = calls[0].get("call_id")
        if not isinstance(call_id, str) or not call_id.strip() or call_id in self.seen_call_ids:
            raise ValueError("Missing, empty or reused action call_id")
        self.messages.extend(canonical_tool_history(outputs))
        self.seen_call_ids.add(call_id)
        try:
            args = json.loads(calls[0]["arguments"])
            note = args["execution_note"]
            if not isinstance(note, str) or len(note) > 400:
                raise ValueError("Invalid execution_note")
            rows = args["actions"]
            converted = self._convert_tensor(rows, self.archive[self.step]["state"])
        except (ValueError, KeyError, TypeError) as exc:
            error = {
                "executed": False,
                "executed_steps": 0,
                "observation_step": self.step,
                "error": "invalid_action_tensor",
                "detail": str(exc)[:500],
                "recovery": "No motion occurred. Correct the tensor from the SAME latest observation; do not compensate for unexecuted motion.",
            }
            self.messages.append(
                {"type": "function_call_output", "call_id": call_id, "output": json.dumps(error)}
            )
            self._log(
                "action_rejections.jsonl",
                {
                    "turn": self.turns,
                    "call_id": call_id,
                    **error,
                    "correction_allowed": allow_correction,
                },
            )
            if allow_correction:
                return None
            hold = self._observed_state_safety_hold(
                "Action tensor correction limit reached: " + str(exc)
            )
            if hold is not None:
                return hold
            raise ValueError("Action correction limit reached: " + str(exc)) from exc
        c = self.dialogue_config
        returned = converted[: c.execute_horizon]
        self.pending = {
            "call_id": call_id,
            "start": self.step,
            "predicted": len(converted),
            "returned": len(returned),
            "execution_note": note,
        }
        self.decisions.append(
            {
                "step": self.step,
                "execution_note": note,
                "requested_tensor": rows,
                "dispatched_steps": len(returned),
            }
        )
        self._log("decisions.jsonl", self.decisions[-1])
        return returned

    def finalize(self):
        self._commit_feedback(terminal=True)
        self._log(
            "dialogue_final.jsonl",
            {
                "turns": self.turns,
                "last_step": self.step,
                "stable_prefix_sha256": self.stable_prefix_hash,
                "config": asdict(self.dialogue_config),
            },
        )
        return {"turns": self.turns, "step": self.step}
