# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by RoboUse-RSI.
import numpy as np
from scipy.spatial.transform import Rotation

from robouse_rsi.config.robotics.robodojo_observation import STATE_KEYS
from robouse_rsi.utils.image.calibration import array, camera_arrays
from robouse_rsi.utils.serialization import plain


def capture_head_calibration(env, obs):
    if env.num_envs != 1:
        raise ValueError("Head calibration requires one live environment")
    camera_manager = env.camera_manager
    camera_id = camera_manager.camera_names[0].index("cam_head")
    camera = camera_manager.cameras[0][camera_id]
    position, quaternion = camera.get_world_pose(camera_axes="usd")
    position = array(position)
    quaternion = array(quaternion)
    if (
        position.shape != (3,)
        or quaternion.shape != (4,)
        or abs(np.linalg.norm(quaternion) - 1) > 0.001
    ):
        raise ValueError("Invalid head camera world pose")
    transform = np.eye(4)
    transform[:3, :3] = Rotation.from_quat(quaternion[[1, 2, 3, 0]]).as_matrix()
    origin = array(env.robot_manager.scene.env_origins[0])
    if origin.shape != (3,):
        raise ValueError("Invalid environment origin")
    transform[:3, 3] = position - origin
    intrinsics = array(camera.get_intrinsics_matrix(device="cpu"))
    shape = list(obs["vision"]["cam_head"]["color"].shape)
    if list(camera.get_resolution()) != [shape[1], shape[0]]:
        raise ValueError("Live RGB resolution differs from head calibration")
    head = {
        "intrinsic_matrix": intrinsics.tolist(),
        "camera_to_environment": transform.tolist(),
        "shape": shape,
    }
    camera_arrays(head)
    state = {key: plain(obs["state"][key]) for key in STATE_KEYS}
    return {
        "source": "TEST_RUNTIME",
        "head_reference": head,
        "initial_sample": {"step": 0, "state": state, "head": head},
        "camera_source": "Live Camera.get_intrinsics_matrix/get_world_pose(camera_axes=usd); environment origin subtracted",
    }
