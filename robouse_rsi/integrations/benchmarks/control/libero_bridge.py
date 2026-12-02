"""Public camera evidence and OSC primitive dispatch; never expose object truth."""

import numpy as np

from robouse_rsi.integrations.benchmarks.codecs.libero import LiberoCodec
from robouse_rsi.integrations.benchmarks.control.libero import LiberoPrimitives

MOTION = ("move_to", "rotate_wrist", "rotate_pitch", "move_pose", "release", "set_gripper")
READ = ("view_env_state", "back_project", "view_camera_meta", "camera_frame", "back_project_mask")


def project_pixel(depth, meta, row, col):
    d = np.asarray(depth, dtype=float).squeeze()
    if (
        type(row) is not int
        or type(col) is not int
        or not 0 <= row < d.shape[0]
        or not 0 <= col < d.shape[1]
    ):
        raise ValueError("Pixel outside image")
    z = meta["depth_near"] / (
        1.0 - float(d[row, col]) * (1.0 - meta["depth_near"] / meta["depth_far"])
    )
    if not np.isfinite(z) or z <= 0:
        raise ValueError("Invalid depth")
    k = np.asarray(meta["intrinsic_K"])
    e = np.asarray(meta["extrinsic_cam2world"])
    world = e @ np.array([(col - k[0, 2]) * z / k[0, 0], (row - k[1, 2]) * z / k[1, 1], z, 1.0])
    return {"world_xyz": world[:3].tolist(), "depth_m": float(z), "row": row, "col": col}


class LiberoPrimitiveBridge:
    read_operations = frozenset(READ) | {"execution_trace"}
    operations = frozenset(MOTION) | read_operations

    def __init__(self, env, codec=None):
        self.env = env
        self.codec = codec if codec is not None else LiberoCodec()
        self.records = {}

    def reset(self):
        self.records.clear()

    def _capture(self, camera, step=-1):
        index = self.env.steps if step == -1 else step
        key = (index, camera)
        if key not in self.records:
            if index != self.env.steps:
                raise ValueError("Historical camera was not captured at this physical step")
            self.records[key] = self.env.camera(camera)
        return self.records[key]

    def call(self, operation, args):
        args = dict(args)
        if operation == "execution_trace":
            return {
                "identity": self.env.identity,
                "initial_observation": self.env.initial_observation,
                "transitions": self.env.frames,
                "result": self.codec.result(self.env),
            }
        if operation in MOTION:
            if self.env.terminated or self.env.truncated:
                raise RuntimeError("Episode ended")
            start = self.env.steps
            value = getattr(LiberoPrimitives(self.env), operation)(**args).data
            value["executed_steps"] = self.env.steps - start
            value.update(self.call("view_env_state", {}))
            return value
        camera = args.pop("camera", "agentview")
        step = args.pop("step", -1)
        rgb, depth, meta = self._capture(camera, step)
        if operation == "camera_frame":
            if args:
                raise ValueError("Unknown camera arguments")
            return {"image": rgb, "step": self.env.steps if step == -1 else step}
        if operation == "back_project_mask":
            mask = np.asarray(args["mask"], dtype=bool)
            if mask.shape != depth.shape[:2]:
                raise ValueError("Mask/depth shape mismatch")
            rows, cols = np.where(mask)
            d = np.asarray(depth).squeeze()[rows, cols]
            z = meta["depth_near"] / (1.0 - d * (1.0 - meta["depth_near"] / meta["depth_far"]))
            k = np.asarray(meta["intrinsic_K"])
            e = np.asarray(meta["extrinsic_cam2world"])
            points = (
                np.stack(
                    (
                        (cols - k[0, 2]) * z / k[0, 0],
                        (rows - k[1, 2]) * z / k[1, 1],
                        z,
                        np.ones_like(z),
                    ),
                    axis=1,
                )
                @ e.T
            )
            points = points[:, :3]
            points = points[np.isfinite(points).all(axis=1) & (np.abs(points).sum(axis=1) > 1e-6)]
            return {
                "world_xyz": np.median(points, axis=0).round(4).tolist()
                if len(points) >= 10
                else None,
                "n_valid": len(points),
                "n_pixels": int(mask.sum()),
            }
        if operation == "back_project":
            return {"camera": camera, **project_pixel(depth, meta, **args)}
        if operation == "view_camera_meta":
            return meta
        if operation == "view_env_state":
            if step not in (-1, self.env.steps):
                raise ValueError("View state currently supports latest physical step")
            if args:
                raise ValueError("Unknown observation arguments")
            raw = self.env.raw_obs()
            return {
                "step": self.env.steps,
                "task_language": self.env.observation["task_descriptions"],
                "terminated": self.env.terminated,
                "truncated": self.env.truncated,
                "observation": {
                    "instruction": self.env.observation["task_descriptions"],
                    "step": self.env.steps,
                    "robot_state": {
                        k: raw[k]
                        for k in ("robot0_eef_pos", "robot0_eef_quat", "robot0_gripper_qpos")
                    },
                    "images": {
                        "agentview_high.png": self._capture("agentview")[0],
                        "wrist_high.png": self._capture("wrist")[0],
                    },
                },
            }
        raise ValueError("Unknown LIBERO operation")
