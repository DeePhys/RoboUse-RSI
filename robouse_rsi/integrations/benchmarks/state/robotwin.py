"""Native RoboTwin physical state and evaluator-state capture and restoration."""

from __future__ import annotations

import copy
import time
from collections.abc import Mapping
from typing import Any

import numpy as np

from robouse_rsi.config.control.robotwin import (
    _SCALAR_DENYLIST,
)


def _is_scalar(v: Any) -> bool:
    return v is None or isinstance(v, (bool, int, float, str, np.bool_, np.integer, np.floating))


class RoboTwinStateMixin:
    def _articulations(self):
        return list(self._require_env().scene.get_all_articulations())

    def _dynamic_actors(self):
        """(key, entity, rigid-dynamic component) for every movable actor."""
        import sapien  # local: keeps the module importable without SAPIEN

        out = []
        for i, entity in enumerate(self._require_env().scene.get_all_actors()):
            comp = entity.find_component_by_type(sapien.physx.PhysxRigidDynamicComponent)
            if comp is None:
                continue
            out.append((f"{i}:{entity.get_name()}", entity, comp))
        return out

    def _capture_entities(self) -> dict[str, Any]:
        """Explicit per-entity physical state.  Used for the belt-and-braces
        restore after ``unpack`` and as the fidelity digest."""
        state: dict[str, Any] = {"actors": {}, "articulations": {}}
        for key, entity, comp in self._dynamic_actors():
            pose = entity.get_pose()
            state["actors"][key] = {
                "pose": np.concatenate(
                    [np.asarray(pose.p, dtype=np.float64), np.asarray(pose.q, dtype=np.float64)]
                ),
                "lin": np.asarray(comp.get_linear_velocity(), dtype=np.float64).copy(),
                "ang": np.asarray(comp.get_angular_velocity(), dtype=np.float64).copy(),
                "kinematic": bool(comp.get_kinematic()),
            }
        for i, art in enumerate(self._articulations()):
            root = art.get_root_pose()
            joints = art.get_active_joints()
            state["articulations"][f"{i}:{art.get_name()}"] = {
                "root_pose": np.concatenate(
                    [np.asarray(root.p, dtype=np.float64), np.asarray(root.q, dtype=np.float64)]
                ),
                "qpos": np.asarray(art.get_qpos(), dtype=np.float64).copy(),
                "qvel": np.asarray(art.get_qvel(), dtype=np.float64).copy(),
                "drive_target": np.asarray(
                    [
                        float(np.asarray(j.get_drive_target()).reshape(-1)[0])
                        if j.get_dof()
                        else 0.0
                        for j in joints
                    ],
                    dtype=np.float64,
                ),
                "drive_vel_target": np.asarray(
                    [
                        float(np.asarray(j.get_drive_velocity_target()).reshape(-1)[0])
                        if j.get_dof()
                        else 0.0
                        for j in joints
                    ],
                    dtype=np.float64,
                ),
            }
        return state

    def _restore_entities(self, state: Mapping[str, Any]) -> int:
        import sapien

        restored = 0
        live = {key: (entity, comp) for key, entity, comp in self._dynamic_actors()}
        for key, entry in (state.get("actors") or {}).items():
            if key not in live:
                continue
            entity, comp = live[key]
            pose = np.asarray(entry["pose"], dtype=np.float64)
            entity.set_pose(sapien.Pose(pose[:3], pose[3:]))
            if not entry.get("kinematic"):
                comp.set_linear_velocity(np.asarray(entry["lin"], dtype=np.float32))
                comp.set_angular_velocity(np.asarray(entry["ang"], dtype=np.float32))
            restored += 1
        arts = {f"{i}:{a.get_name()}": a for i, a in enumerate(self._articulations())}
        for key, entry in (state.get("articulations") or {}).items():
            art = arts.get(key)
            if art is None:
                continue
            root = np.asarray(entry["root_pose"], dtype=np.float64)
            art.set_root_pose(sapien.Pose(root[:3], root[3:]))
            art.set_qpos(np.asarray(entry["qpos"], dtype=np.float32))
            art.set_qvel(np.asarray(entry["qvel"], dtype=np.float32))
            for j, dt, dv in zip(
                art.get_active_joints(), entry["drive_target"], entry["drive_vel_target"]
            ):
                j.set_drive_target(float(dt))
                j.set_drive_velocity_target(float(dv))
            restored += 1
        return restored

    def _capture_scalars(self, obj: Any) -> dict[str, Any]:
        return {
            k: (v.item() if isinstance(v, np.generic) else v)
            for k, v in vars(obj).items()
            if _is_scalar(v) and k not in _SCALAR_DENYLIST
        }

    def _capture_snapshot(self, tag: str) -> dict[str, Any]:
        env = self._require_env()
        return {
            "tag": str(tag),
            "ts": time.time(),
            # bytes: immutable, so this is a true copy, not a view.
            "physx": env.scene.physx_system.pack(),
            "entities": copy.deepcopy(self._capture_entities()),
            # RoboTwin-side bookkeeping: take_action_cnt, eval_success,
            # stage_success_tag, plan_success, task flags ...
            "env_scalars": self._capture_scalars(env),
            # the commanded gripper values check_success reads
            "robot_scalars": self._capture_scalars(env.robot),
            "step_lim": env.step_lim,
        }

    def _apply_snapshot(self, snap: Mapping[str, Any]) -> None:
        env = self._require_env()
        env.scene.physx_system.unpack(snap["physx"])
        self._restore_entities(snap.get("entities") or {})
        for k, v in (snap.get("env_scalars") or {}).items():
            setattr(env, k, v)
        for k, v in (snap.get("robot_scalars") or {}).items():
            setattr(env.robot, k, v)
        env.step_lim = snap["step_lim"]
        # Render-side poses (wrist cameras ride on links) follow physics.
        try:
            env._update_render()
        except Exception:
            try:
                env.scene.update_render()
            except Exception:
                pass
