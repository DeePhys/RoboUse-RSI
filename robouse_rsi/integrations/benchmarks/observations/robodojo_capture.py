# Adapted from RoboDojo (MIT), commit f57e1633ffed59761bc8e568cfe7530c4b33381c.
# Copyright (c) 2026 RoboDojo Contributors. See licenses/RoboDojo-MIT.txt.
"""Capture and validate public observations without modifying benchmark sources."""

import os
from copy import deepcopy


def get_obs_batch(self, env_idx_list=None, last_frame=False):
    if self.physx_monitor_enabled:
        self._check_physx_broken_envs()
    if env_idx_list is None:
        env_idx_list = list(range(self.num_envs))
    if self.physx_monitor_enabled:
        self._check_endpose_finite(env_idx_list)
    if os.environ.get("ASTRA_VALIDATE_RGB") == "1":
        from robouse_rsi.integrations.benchmarks.camera_readiness import capture

        data = capture(self, env_idx_list)
    else:
        self.obs_manager.render_for_capture()
        data = self.obs_manager.get_obs(env_idx_list=env_idx_list)
    data_list = []
    for env_idx in env_idx_list:
        if not self.end_flag[env_idx] or last_frame:
            self._stream_vision(env_idx, data[env_idx])
        env_data = deepcopy(data[env_idx])
        env_data["env_idx"] = env_idx
        data_list.append(env_data)
    return data_list
