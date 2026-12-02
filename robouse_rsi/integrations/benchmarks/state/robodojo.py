"""Native RoboDojo physical state and evaluator-state capture and restoration."""

from __future__ import annotations

import copy
import time
from collections.abc import Mapping
from typing import Any

import numpy as np

from robouse_rsi.config.control.robodojo import (
    _OBJECT_DICTS,
    _REWARD_STATE_FIELDS,
    _UNSNAPSHOTTABLE_DICTS,
)
from robouse_rsi.core.errors import PrimitiveExecutionError
from robouse_rsi.integrations.benchmarks.control.robodojo import _to_np


class RoboDojoStateMixin:
    def _clone_reward_state(self, value):
        """Copy mutable evaluator data while retaining live simulator handles.

        Reward predicates reference USD prims/stages and scene entities. Those
        handles belong to the same world being restored and cannot be pickled.
        Containers and numeric buffers must still be independent of the live
        evaluator so subsequent scoring cannot mutate the captured checkpoint.
        """
        if isinstance(value, Mapping):
            return {k: self._clone_reward_state(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self._clone_reward_state(v) for v in value]
        if isinstance(value, tuple):
            return tuple(self._clone_reward_state(v) for v in value)
        if isinstance(value, set):
            return {self._clone_reward_state(v) for v in value}
        if isinstance(value, np.ndarray):
            return value.copy()
        if hasattr(value, "clone"):
            return value.clone()
        return value

    def _clone_scene_state(self, state: Any) -> Any:
        """Deep-clone ``InteractiveScene.get_state()``.

        The tensors it returns are VIEWS into the simulation buffers -- keeping
        them without cloning gives a "snapshot" that silently tracks the live
        world and restores nothing.
        """
        if isinstance(state, Mapping):
            return {k: self._clone_scene_state(v) for k, v in state.items()}
        if hasattr(state, "clone"):
            return state.clone()
        return copy.deepcopy(state)

    def _scene(self) -> Any:
        """The Isaac Lab ``InteractiveScene``.

        NOT ``env.scene``: ``EvalEnv`` wraps ``BaseEnv``, which keeps the
        DirectRLEnv in ``self.sim`` and reads the scene off it
        (``env/environment/base_env.py:236`` -> ``self.sim.scene.env_origins``).
        The first draft assumed ``env.scene`` and every window silently came up
        with ``reset_available: false``, because the capture is deliberately
        wrapped in a try/except -- rewind is a bonus, not a precondition. The
        fallback chain is ordered so a future refactor that promotes ``scene``
        onto EvalEnv keeps working.
        """
        env = self._require_env()
        for holder, attr in (
            (env, "scene"),
            (getattr(env, "sim", None), "scene"),
            (getattr(env, "robot_manager", None), "scene"),
        ):
            scene = getattr(holder, attr, None) if holder is not None else None
            if scene is not None and hasattr(scene, "get_state") and hasattr(scene, "reset_to"):
                return scene
        raise PrimitiveExecutionError(
            "cannot find an InteractiveScene with get_state/reset_to on this env "
            "(tried env.scene, env.sim.scene, env.robot_manager.scene); "
            "without it there is no rewind"
        )

    def _scene_objects(self):
        """(key, object, dict_name) for every scene object in env 0."""
        manager = getattr(self._require_env(), "scene_manager", None)
        if manager is None:
            return
        for attr in _OBJECT_DICTS:
            per_env = getattr(manager, attr, None)
            if not per_env:
                continue
            try:
                entries = per_env[0]
            except (IndexError, KeyError, TypeError):
                continue
            if not isinstance(entries, Mapping):
                continue
            for name, obj in entries.items():
                if obj is None:
                    continue
                yield f"{attr}/{name}", obj, attr

    def _capture_objects(self) -> dict[str, Any]:
        """Pose + velocity (+ joints) of every task object.

        ``apply_saved_pose`` (``objects/rigid.py:218``, ``objects/articulation.py:261``)
        is the proven read/write surface for these: local pose, scale and the
        two velocities, plus joint positions for the articulated ones. We take
        the same fields, at their CURRENT values rather than the layout's.
        """
        out: dict[str, Any] = {}
        for key, obj, attr in self._scene_objects():
            if attr in _UNSNAPSHOTTABLE_DICTS:
                continue
            entry: dict[str, Any] = {}
            try:
                pos, ori = obj.get_local_pose()
                entry["pos"] = np.asarray(_to_np(pos), dtype=np.float64).copy()
                entry["ori"] = np.asarray(_to_np(ori), dtype=np.float64).copy()
            except Exception:
                continue  # no pose surface: nothing to restore either
            for field, getter in (
                ("lin", "get_linear_velocity"),
                ("ang", "get_angular_velocity"),
                ("joints", "get_current_joint_positions"),
            ):
                fn = getattr(obj, getter, None)
                if fn is None:
                    continue
                try:
                    value = fn()
                except Exception:
                    continue
                if value is not None:
                    entry[field] = np.asarray(_to_np(value), dtype=np.float64).copy()
            out[key] = entry
        return out

    def _restore_objects(self, objects: Mapping[str, Any]) -> int:
        """Put the task objects back. Returns how many were restored.

        No settling steps: the velocities are restored exactly, so stepping
        here would advance the world past the state we are restoring rather
        than reach it. (``apply_saved_poses`` steps 20 times because it is
        PLACING objects from a layout file, which is a different problem.)
        """
        restored = 0
        live = {key: obj for key, obj, _ in self._scene_objects()}
        for key, entry in objects.items():
            obj = live.get(key)
            if obj is None:
                continue
            try:
                obj.set_local_pose(translation=entry["pos"], orientation=entry["ori"])
            except Exception:
                continue
            for field, setter in (
                ("lin", "set_linear_velocity"),
                ("ang", "set_angular_velocity"),
                ("joints", "set_current_joint_positions"),
            ):
                value = entry.get(field)
                fn = getattr(obj, setter, None)
                if value is None or fn is None:
                    continue
                try:
                    fn(value)
                except Exception:
                    pass
            restored += 1
        return restored

    def _unsnapshottable_objects(self) -> list[str]:
        """Objects a pose snapshot cannot capture (cloth, fluid). Reported, not
        hidden: on those tasks a rewind is partial and the caller must know."""
        return [key for key, _, attr in self._scene_objects() if attr in _UNSNAPSHOTTABLE_DICTS]

    def _capture_snapshot(self, tag: str) -> dict[str, Any]:
        env = self._require_env()
        reward = env.reward_manager
        return {
            "tag": str(tag),
            "ts": time.time(),
            "scene": self._clone_scene_state(self._scene().get_state()),
            # The robots come from the InteractiveScene; everything the task is
            # actually about comes from here. See _OBJECT_DICTS.
            "objects": self._capture_objects(),
            "unsnapshottable": self._unsnapshottable_objects(),
            "reward": {
                field: self._clone_reward_state(getattr(reward, field))
                for field in _REWARD_STATE_FIELDS
                if hasattr(reward, field)
            },
            "take_action_cnt": [int(v) for v in env.take_action_cnt],
            "end_flag": [bool(v) for v in env.end_flag],
            "success": [bool(v) for v in getattr(env, "success", [])],
            "step_lim": int(env.step_lim),
        }

    def _apply_snapshot(self, snap: Mapping[str, Any]) -> None:
        env = self._require_env()
        self._scene().reset_to(snap["scene"], env_ids=None, is_relative=False)
        self._restore_objects(snap.get("objects") or {})
        reward = env.reward_manager
        for field, value in (snap.get("reward") or {}).items():
            setattr(reward, field, self._clone_reward_state(value))
        env.take_action_cnt[:] = list(snap["take_action_cnt"])
        env.end_flag[:] = list(snap["end_flag"])
        if hasattr(env, "success") and snap.get("success"):
            env.success[:] = list(snap["success"])
        env.step_lim = int(snap["step_lim"])
