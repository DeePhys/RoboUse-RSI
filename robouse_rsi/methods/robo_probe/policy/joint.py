# Adapted from RoboProbe (Apache-2.0); see LICENSE.
"""RoboProbe joint tool policy with injected planner transport and native action contracts."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Mapping, Sequence
from typing import Any

from robouse_rsi.config.motion_planning import (
    _DEFAULT_IMAGE_HORIZON,
    _DEFAULT_MAX_LLM_CALLS,
    _DEFAULT_REASONING_EFFORT,
    _WATCH_MESSAGE_PREFIX,
    _defer_llm_plan,
    _optional_absent_int,
    _optional_bool,
    _optional_int,
    _optional_str,
    api_key_pool,
    client_config_from_env,
    validate_rgb_only_depth,
)
from robouse_rsi.context.assembly.motion_images import (
    camera_is_masked,
    encode_jpeg_data_uri,
    masked_camera_names,
    vision_model_view_array,
)
from robouse_rsi.context.memory.conversation import ConversationMemory
from robouse_rsi.context.memory.ingestion.motion_demonstrations import (
    _DEFAULT_ICL_TEXT_FIELD,
    _icl_message,
    _icl_mode,
    _icl_text_root,
)
from robouse_rsi.context.selection.recent_images import recent_image_messages
from robouse_rsi.core.motion import (
    Action,
    ActionSpec,
    CapabilityFailure,
    InfrastructureFailure,
    MotionOutcome,
    MotionPlan,
    Observation,
)
from robouse_rsi.methods.robo_probe.memory import HistorySelection, protect_image_turn
from robouse_rsi.methods.robo_probe.policy.source_revision import source_revision
from robouse_rsi.methods.robo_probe.policy.tool_schema import tool_schemas
from robouse_rsi.methods.robo_probe.prompts.recipes import (
    general_pickup_bimanual_enabled,
    general_pickup_bimanual_lift_enabled,
    use_task_recipe,
)
from robouse_rsi.methods.robo_probe.prompts.render import joint_system, task_goal
from robouse_rsi.robotics.motion.joint_targets import (
    _interpolate_chunk,
    _named_targets_to_vector,
    _state_dict_from_vector,
    _vector_from_state,
)


def _state_text(labels: Sequence[str], values: Sequence[float], instruction: str | None) -> str:
    pairs = [f"{label}={values[index]:.4f}" for index, label in enumerate(labels)]
    lines = [f"Instruction: {instruction or ''}", "Joint state:"]
    lines.extend(pairs)
    return "\n".join(lines)


class JointAgentPolicy:
    """Local inspect-inspired joint-target policy backed by Azure chat completions."""

    motion_tool_name = "move_joints"
    _default_max_llm_calls = _DEFAULT_MAX_LLM_CALLS

    def __init__(
        self,
        *,
        action_spec: ActionSpec,
        env: Mapping[str, str],
        client: Any,
    ) -> None:
        self.action_spec = action_spec
        self._env = dict(env)
        self._prompt_files = json.loads(self._env.get("ROBOUSE_RSI_POLICY_PROMPT_FILES", "null"))
        self._history_selection = HistorySelection()
        if self._env.get("ROBOUSE_RSI_MOTION_MEMORY_SELECTOR"):
            from robouse_rsi.context.selection.factory import build_index_selector

            self._history_selection = build_index_selector(
                json.loads(self._env["ROBOUSE_RSI_MOTION_MEMORY_SELECTOR"])
            )
        validate_rgb_only_depth(self._env)
        # Resolved once, here, so a planner name nothing recognises is refused
        # before the simulator spends its cold start rather than at the first
        # transcript write -- and so the trace cannot disagree with the client
        # about which model ran.
        self._client_config = client_config_from_env(self._env)
        self._tools = self._build_tools(action_spec)
        self._max_llm_calls = _optional_int(
            self._env, "L3_INSPECT_MAX_LLM_CALLS", self._default_max_llm_calls
        )
        self._defer_llm_until_env_step = _optional_absent_int(
            self._env, "L3_INSPECT_DEFER_LLM_UNTIL_ENV_STEP"
        )
        if self._defer_llm_until_env_step is not None and self._defer_llm_until_env_step < 0:
            raise InfrastructureFailure("L3_INSPECT_DEFER_LLM_UNTIL_ENV_STEP must be >= 0")
        self._defer_llm_tasks = {
            item.strip()
            for item in _optional_str(self._env, "L3_INSPECT_DEFER_LLM_TASKS", "").split(",")
            if item.strip()
        }
        self._defer_llm_sample_every = _optional_absent_int(
            self._env, "L3_INSPECT_DEFER_LLM_SAMPLE_EVERY_ENV_STEP"
        )
        if self._defer_llm_sample_every is not None and self._defer_llm_sample_every < 0:
            raise InfrastructureFailure("L3_INSPECT_DEFER_LLM_SAMPLE_EVERY_ENV_STEP must be >= 0")
        self._keep_all_images = _optional_bool(self._env, "L3_INSPECT_KEEP_ALL_IMAGES", True)
        self._image_horizon = _optional_int(
            self._env, "L3_INSPECT_IMAGE_HORIZON", _DEFAULT_IMAGE_HORIZON
        )
        if not self._keep_all_images and self._image_horizon < 1:
            raise InfrastructureFailure(
                f"L3_INSPECT_IMAGE_HORIZON={self._image_horizon} would stub every "
                "camera image out of the conversation; set it to 1 or more, or "
                f"unset it to use {_DEFAULT_IMAGE_HORIZON}."
            )
        self._depth = _optional_str(self._env, "L3_INSPECT_DEPTH", "off").lower()
        self._layout_id: int | None = None
        self._task_name: str | None = None
        self._messages: list[dict[str, Any]] = []
        self._goal_sent = False
        self._calls = 0
        self._hindsight: str | None = None
        self._decisions: list[dict[str, Any]] = []
        if client is None or not callable(getattr(client, "complete", None)):
            raise TypeError("client must provide complete(messages, tools)")
        self._client = client
        self.reset()

    def _build_tools(self, action_spec: ActionSpec) -> list[dict[str, Any]]:
        return tool_schemas(action_spec, env=self._env)

    def _system_message(self) -> str:
        return joint_system(self.action_spec.docs, self._prompt_files)

    def reset(self) -> None:
        uses_responses = getattr(self._client, "uses_responses_api", lambda: False)
        self._session_id = (
            uuid.uuid4().hex
            if self._client_config["pin_session"] and (self._keep_all_images or uses_responses())
            else None
        )
        reset_session = getattr(self._client, "reset_session", None)
        if callable(reset_session):
            reset_session(self._session_id)
        self._messages = ConversationMemory(
            [
                {
                    "role": "system",
                    "content": self._system_message(),
                }
            ],
            source="motion_planning",
        )
        self._goal_sent = False
        self._goal_text: str | None = None
        self._calls = 0
        self._hindsight = None
        self._layout_id = None
        self._task_name = None
        self._decisions = []

    def prepare(self, observation: Observation) -> None:
        layout_id = observation.metadata.get("layout_id")
        if isinstance(layout_id, int):
            self._layout_id = layout_id
        task_name = observation.metadata.get("task")
        if isinstance(task_name, str) and task_name.strip():
            self._task_name = task_name.strip()
        if not self._goal_sent:
            self._goal_text = task_goal(
                instruction=observation.instruction,
                task_name=self._task_name,
                env=self._env,
                sources=self._prompt_files,
            )
            self._messages.append({"role": "user", "content": self._goal_text})
            if self._task_name:
                demonstration = self._icl_demonstration(self._task_name)
                if demonstration is not None:
                    self._messages.append(demonstration)
            self._goal_sent = True

    def _icl_demonstration(self, task_name: str) -> dict[str, Any] | None:
        return _icl_message(task_name, self._env)

    def act(self, observation: Observation) -> MotionPlan:
        if self._calls >= self._max_llm_calls:
            return self._give_up_chunk("LLM call budget exhausted", observation)
        self._messages.step = observation.step
        self.prepare(observation)
        deferred = self._deferred_llm_chunk(observation)
        if deferred is not None:
            return deferred
        self._messages.begin_turn()
        self._messages.append(self._observation_message(observation))
        repair_attempts = 0
        while True:
            if self._calls >= self._max_llm_calls:
                return self._give_up_chunk("LLM call budget exhausted", observation)
            messages = recent_image_messages(
                self._messages.context(self._history_selection),
                protect=protect_image_turn,
                image_horizon=None if self._keep_all_images else self._image_horizon,
            )
            started = time.monotonic()
            response = self._client.complete(messages, self._tools)
            latency_s = time.monotonic() - started
            self._calls += 1
            turn_record = self._decision_record(
                response,
                policy_step=observation.step,
                repair_attempt=repair_attempts,
                latency_s=latency_s,
            )
            message = response["choices"][0]["message"]
            tool_calls = message.get("tool_calls") or []
            content = message.get("content")
            if not tool_calls:
                turn_record["validation_error"] = (
                    "model returned text without a tool call"
                    if content
                    else "model returned an empty response"
                )
                if content:
                    self._messages.append({"role": "assistant", "content": content})
                    self._messages.append(
                        {
                            "role": "user",
                            "content": (
                                "Reply with exactly one tool call from the provided tools."
                            ),
                        }
                    )
                    repair_attempts += 1
                    if repair_attempts >= 3:
                        raise CapabilityFailure("Model kept failing: no tool call")
                    continue
                self._messages.append(
                    {
                        "role": "user",
                        "content": (
                            "The model returned an empty response. "
                            "Reply with exactly one tool call from the provided tools."
                        ),
                    }
                )
                repair_attempts += 1
                if repair_attempts >= 3:
                    raise CapabilityFailure("Model kept failing: empty response")
                continue
            tool_calls = self._normalize_tool_calls(tool_calls)
            if len(tool_calls) != 1:
                turn_record["validation_error"] = (
                    f"model returned {len(tool_calls)} tool calls; expected exactly one"
                )
                raise CapabilityFailure("Model must return exactly one tool call")
            call = tool_calls[0]
            name = call["function"]["name"]
            turn_record["tool"] = name
            try:
                arguments = json.loads(call["function"]["arguments"])
            except json.JSONDecodeError as error:
                repair = f"invalid JSON arguments: {error}"
                turn_record["validation_error"] = repair
                turn_record["tool_result"] = repair
                self._append_tool_repair(call, content, repair)
                repair_attempts += 1
                if repair_attempts >= 3:
                    raise CapabilityFailure(
                        "Model kept failing to produce a valid tool call"
                    ) from error
                continue
            turn_record["arguments"] = arguments
            self._messages.append(
                {
                    "role": "assistant",
                    "content": content,
                    "tool_calls": tool_calls,
                }
            )
            if self._is_motion_tool(name):
                outcome = self._handle_motion(name, arguments, observation)
                turn_record["tool_result"] = outcome.tool_result
                self._messages.append(self._tool_result(call["id"], outcome.tool_result))
                if outcome.chunk is not None:
                    turn_record["accepted"] = True
                    return outcome.chunk
                if outcome.repairable:
                    turn_record["validation_error"] = outcome.tool_result
                    repair_attempts += 1
                    if repair_attempts >= 3:
                        raise CapabilityFailure("Model kept failing to produce a valid tool call")
                else:
                    # A valid Cartesian request can still be unreachable. Let
                    # the model choose another pose without counting it as a
                    # schema-repair attempt.
                    turn_record["accepted"] = True
                continue
            # "done" is refused unless L3_INSPECT_ALLOW_DONE opted it into the
            # tool list: a hallucinated finish would forfeit a run the episode
            # itself would otherwise have been allowed to complete.
            if name == "give_up" or (
                name == "done" and _optional_bool(self._env, "L3_INSPECT_ALLOW_DONE", False)
            ):
                turn_record["accepted"] = True
                turn_record["tool_result"] = f"Acknowledged {name}."
                self._messages.append(self._tool_result(call["id"], turn_record["tool_result"]))
                return self._stop_chunk(name, arguments, observation)
            repair = f"unknown tool {name!r}"
            turn_record["validation_error"] = repair
            turn_record["tool_result"] = repair
            self._messages.append(self._tool_result(call["id"], repair))
            repair_attempts += 1
            if repair_attempts >= 3:
                raise CapabilityFailure("Model kept failing to produce a valid tool call")

    def _defer_plan(self) -> tuple[int, int]:
        return _defer_llm_plan(
            task_name=self._task_name,
            control_hz=self.action_spec.control_hz,
            env_until=self._defer_llm_until_env_step,
            env_tasks=self._defer_llm_tasks,
            env_sample_every=self._defer_llm_sample_every,
        )

    def _deferred_llm_chunk(self, observation: Observation) -> MotionPlan | None:
        until_env_step, sample_every = self._defer_plan()
        if until_env_step <= 0:
            return None
        current_env_step = observation.metadata.get("env_step")
        if not isinstance(current_env_step, int):
            return None
        wait_steps = until_env_step - current_env_step
        if wait_steps <= 0:
            return None
        chunk_steps = wait_steps
        if sample_every > 0:
            chunk_steps = min(sample_every, wait_steps)
            self._messages.append(
                self._observation_message(
                    observation,
                    watch_until_env_step=until_env_step,
                )
            )
        hold = _state_dict_from_vector(_vector_from_state(observation.robot_state))
        return MotionPlan(
            actions=[
                Action(actuator="robot", command="joint", parameters=hold)
                for _ in range(chunk_steps)
            ],
            control_hz=self.action_spec.control_hz,
            meta={
                "trace": {
                    "tool": "defer_llm",
                    "arguments": {
                        "from_env_step": current_env_step,
                        "until_env_step": until_env_step,
                        "sample_every_env_step": sample_every,
                    },
                    "planned_waypoints": chunk_steps,
                }
            },
        )

    def confirm_executed(self, played: int) -> None:
        del played

    @property
    def calls(self) -> int:
        return self._calls

    @property
    def hindsight(self) -> str | None:
        return self._hindsight

    def decisions(self) -> list[dict[str, Any]] | None:
        return list(self._decisions)

    def audit_config(self) -> dict[str, Any]:
        client = self._client_config
        return {
            "adapter": "robodojo-agent-l3-inspect",
            "planner": client["planner"],
            "transport": client["transport"],
            "provider": client["provider"],
            "model": client["model"],
            "azure_endpoint": client["azure_endpoint"],
            "api_version": client["api_version"],
            # How many accounts this episode could draw on, not which ones. A
            # throttled run that had one key reads very differently from one
            # that had two. Deliberately not named after the key: the transcript
            # redacts any field whose name looks like one, which would blank
            # this count out.
            "provider_keys": len(api_key_pool(self._env, str(client["api_key_env"]))),
            # What the provider actually answered this episode, per key slot.
            # Empty on a run that never saw a provider error, which is most of
            # them; non-empty is the record of a run that spent time on one.
            "provider_status": (
                self._client.provider_status() if hasattr(self._client, "provider_status") else {}
            ),
            "scene": {"init_seed": self._layout_id},
            # Every word the model was given, so a published transcript can be
            # read without the code that produced it. The three cover the whole
            # prompt between them: the system message carries the embodiment
            # notes, the goal turn carries the task recipe, and the tool schema
            # carries the bounds, the units and the angle convention. Taken
            # from the messages as sent rather than regenerated, because what
            # this has to record is what the model saw.
            "prompt": {
                "system": self._messages[0]["content"] if self._messages else None,
                "goal": self._goal_text,
                "tools": self._tools,
            },
            "code": source_revision(),
            "embodiment": {
                "labels": list(self.action_spec.labels),
                "low": self.action_spec.low.tolist(),
                "high": self.action_spec.high.tolist(),
                "control_hz": self.action_spec.control_hz,
                "max_step": (
                    list(self.action_spec.max_step)
                    if self.action_spec.max_step is not None
                    else None
                ),
                "docs": self.action_spec.docs,
            },
            "policy_config": {
                "depth": self._depth,
                "max_llm_calls": self._max_llm_calls,
                "use_recipe": use_task_recipe(self._env),
                "icl_root": _optional_str(self._env, "L3_INSPECT_ICL_ROOT", "") or None,
                "icl_text_root": _icl_text_root(self._env) or None,
                "icl_text_field": _optional_str(
                    self._env, "L3_INSPECT_ICL_TEXT_FIELD", _DEFAULT_ICL_TEXT_FIELD
                )
                or _DEFAULT_ICL_TEXT_FIELD,
                "icl_mode": _icl_mode(self._env),
                "icl_tasks": _optional_str(self._env, "L3_INSPECT_ICL_TASKS", "") or None,
                "icl_camera": _optional_str(self._env, "L3_INSPECT_ICL_CAMERA", "cam_head"),
                "defer_llm_until_env_step": self._defer_plan()[0],
                "defer_llm_sample_every_env_step": self._defer_plan()[1],
                "defer_llm_tasks": sorted(self._defer_llm_tasks),
                "task": self._task_name,
                "keep_all_images": self._keep_all_images,
                "cache_session_id": self._session_id,
                "image_horizon": self._image_horizon,
                "hard_timeout_s": client["hard_timeout_s"],
                "api_style": client["api_style"],
                "reasoning_effort": _optional_str(
                    self._env, "L3_INSPECT_REASONING_EFFORT", _DEFAULT_REASONING_EFFORT
                ),
                "flip_vision_ud": _optional_bool(self._env, "L3_INSPECT_FLIP_VISION_UD", False),
                "flip_vision_lr": _optional_bool(self._env, "L3_INSPECT_FLIP_VISION_LR", False),
                "mask_cameras": sorted(masked_camera_names(self._env)),
                "general_pickup_bimanual": general_pickup_bimanual_enabled(self._env),
                "general_pickup_bimanual_lift": general_pickup_bimanual_lift_enabled(self._env),
                "allow_done": _optional_bool(self._env, "L3_INSPECT_ALLOW_DONE", False),
                "disable_give_up": _optional_bool(self._env, "L3_INSPECT_DISABLE_GIVE_UP", False),
                "env_step_limit_override": _optional_int(self._env, "L3_INSPECT_ENV_STEP_LIMIT", 0)
                or None,
            },
        }

    def _state_block(self, observation: Observation) -> str:
        """Render the state in the space the model commands, one line per dim.

        A subclass whose model-facing action space is not the joint space has to
        replace this whole block rather than append to it: the leading state is
        the reference its absolute targets are measured against, so rendering
        some other space here would hand the model the wrong starting point.
        """
        current = _vector_from_state(observation.robot_state)
        return _state_text(
            self.action_spec.labels,
            current.tolist(),
            observation.instruction,
        )

    def _observation_message(
        self,
        observation: Observation,
        *,
        watch_until_env_step: int | None = None,
    ) -> dict[str, Any]:
        text = self._state_block(observation)
        if watch_until_env_step is not None:
            env_step = observation.metadata.get("env_step")
            text = (
                f"{_WATCH_MESSAGE_PREFIX}\n"
                "Hold still. This is a sampled frame from the opposite arm's "
                f"demonstration (env step {env_step} of {watch_until_env_step}). "
                "Do not move and do not give_up; write down which object was "
                "just placed.\n"
                f"{text}"
            )
        parts: list[dict[str, Any]] = [{"type": "text", "text": text}]
        if observation.remaining_steps is not None:
            # The step limit is the budget that actually ends most episodes,
            # and until it is reported the model has no way to know it exists.
            parts[0]["text"] += (
                f"\nEnv steps remaining before the episode ends: {observation.remaining_steps}"
            )
        for name, image in observation.images.items():
            array = vision_model_view_array(image, name, self._env)
            label = f"camera '{name}' (step {observation.step})"
            if camera_is_masked(name, self._env):
                label += ", MASKED"
            parts.append({"type": "text", "text": f"{label}:"})
            parts.append(
                {
                    "type": "image_url",
                    "image_url": {"url": encode_jpeg_data_uri(array)},
                }
            )
        return {"role": "user", "content": parts}

    def _handle_move(
        self, arguments: Mapping[str, Any], observation: Observation
    ) -> tuple[MotionPlan | None, str | None, list[str]]:
        targets = arguments.get("targets")
        if not isinstance(targets, Mapping):
            return None, "move_joints.targets must be an object of named joint targets", []
        current = _vector_from_state(observation.robot_state)
        target, error, clamp_notes = _named_targets_to_vector(
            labels=self.action_spec.labels,
            current=current,
            targets=targets,
            low=self.action_spec.low,
            high=self.action_spec.high,
        )
        if error is not None:
            return None, error, []
        assert target is not None
        max_step = self.action_spec.max_step or tuple(None for _ in self.action_spec.labels)
        actions = _interpolate_chunk(
            current=current,
            target=target,
            max_step=max_step,
            control_hz=self.action_spec.control_hz,
            low=self.action_spec.low,
            high=self.action_spec.high,
        )
        requested_targets = {str(name): float(value) for name, value in targets.items()}
        clamped_targets = {
            name: float(target[self.action_spec.labels.index(name)]) for name in requested_targets
        }
        return (
            MotionPlan(
                actions=actions.actions,
                control_hz=actions.control_hz,
                meta={
                    "trace": {
                        "tool": "move_joints",
                        "requested_targets": requested_targets,
                        "clamped_targets": clamped_targets,
                        "target": dict(
                            zip(
                                self.action_spec.labels,
                                (float(value) for value in target),
                                strict=True,
                            )
                        ),
                        "clamp_notes": list(clamp_notes),
                        "planned_waypoints": len(actions),
                    }
                },
            ),
            None,
            clamp_notes,
        )

    def _handle_motion(
        self,
        name: str,
        arguments: Mapping[str, Any],
        observation: Observation,
    ) -> MotionOutcome:
        del name
        chunk, repair, clamp_notes = self._handle_move(arguments, observation)
        if repair is not None:
            return MotionOutcome(
                chunk=None,
                tool_result=repair,
                repairable=True,
            )
        assert chunk is not None
        message = (
            "Accepted after clamping: " + "; ".join(clamp_notes) if clamp_notes else "Accepted."
        )
        return MotionOutcome(
            chunk=chunk,
            tool_result=message,
            notes=tuple(clamp_notes),
        )

    def _normalize_tool_calls(self, tool_calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return tool_calls

    def _is_motion_tool(self, name: str) -> bool:
        return name == self.motion_tool_name

    def _stop_chunk(
        self, name: str, arguments: Mapping[str, Any], observation: Observation
    ) -> MotionPlan:
        hindsight = str(arguments.get("hindsight") or "")
        self._hindsight = hindsight or None
        detail = arguments.get("summary") if name == "done" else arguments.get("reason")
        hold = _state_dict_from_vector(_vector_from_state(observation.robot_state))
        meta = {
            "request_stop": True,
            "stop_reason": name,
            "stop_detail": detail,
        }
        return MotionPlan(
            actions=[Action(actuator="robot", command="joint", parameters=hold, metadata=meta)],
            control_hz=self.action_spec.control_hz,
            meta={
                "trace": {
                    "tool": name,
                    "arguments": dict(arguments),
                    "planned_waypoints": 1,
                }
            },
        )

    def _give_up_chunk(self, reason: str, observation: Observation) -> MotionPlan:
        self._hindsight = None
        hold = _state_dict_from_vector(_vector_from_state(observation.robot_state))
        return MotionPlan(
            actions=[
                Action(
                    actuator="robot",
                    command="joint",
                    parameters=hold,
                    metadata={
                        "request_stop": True,
                        "stop_reason": "give_up",
                        "stop_detail": reason,
                    },
                )
            ],
            control_hz=self.action_spec.control_hz,
            meta={
                "trace": {
                    "tool": "give_up",
                    "arguments": {"reason": reason},
                    "planned_waypoints": 1,
                }
            },
        )

    def _append_tool_repair(self, call: Mapping[str, Any], content: Any, message: str) -> None:
        self._messages.append(
            {
                "role": "assistant",
                "content": content,
                "tool_calls": [call],
            }
        )
        self._messages.append(self._tool_result(str(call["id"]), message))

    def _tool_result(self, tool_call_id: str, content: str) -> dict[str, Any]:
        return {"role": "tool", "tool_call_id": tool_call_id, "content": content}

    def _decision_record(
        self,
        response: dict[str, Any],
        *,
        policy_step: int,
        repair_attempt: int,
        latency_s: float,
    ) -> dict[str, Any]:
        sanitized = json.loads(json.dumps(response))
        choice = (sanitized.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        record = {
            "call_index": self._calls,
            "policy_step": int(policy_step),
            "repair_attempt": int(repair_attempt),
            "latency_s": float(latency_s),
            "response_id": sanitized.get("id"),
            "model": sanitized.get("model"),
            "finish_reason": choice.get("finish_reason"),
            "usage": sanitized.get("usage") or {},
            "content": message.get("content"),
            "accepted": False,
            "tool": None,
            "arguments": None,
            "validation_error": None,
            "tool_result": None,
            "response": sanitized,
        }
        self._decisions.append(record)
        return record
