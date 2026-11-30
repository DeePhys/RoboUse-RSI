# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by RoboUse-RSI.
"""RoboDojo RGB/proprioception adapter for action dialogues."""

from robouse_rsi.config.robots.robodojo_observation import CAMERAS, STATE_KEYS
from robouse_rsi.evaluation.detection.action_tracking import tracking_receipt
from robouse_rsi.utils.image.encoding import image_url
from robouse_rsi.utils.serialization import plain


class RoboDojoObservations:
    cameras = CAMERAS

    def metadata(self, observation):
        return observation.get("astra_meta", {})

    def encode(self, observation, step):
        # Deliberately exclude simulator truth, rewards and task internals.
        entry = {
            "step": step,
            "state": {
                key: plain(observation.get("state", {})[key])
                for key in STATE_KEYS
                if key in observation.get("state", {})
            },
            "instruction": str(observation.get("instruction", "")),
            "images": {
                name: image_url(observation["vision"][name]["color"]) for name in self.cameras
            },
        }
        maximum = self.metadata(observation).get("max_episode_steps")
        if maximum is not None:
            entry["max_episode_steps"] = int(maximum)
        return entry

    def tracking(self, submitted, state):
        return tracking_receipt(submitted, state)
