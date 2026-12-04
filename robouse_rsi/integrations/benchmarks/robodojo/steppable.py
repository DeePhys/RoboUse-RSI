"""Adapt the steppable RoboDojo benchmark runtime to RoboUse-RSI's native contract.

The third-party package owns scene loading, physics, control and reward. This
adapter only translates lifecycle calls and never imports a research framework.
"""

import faulthandler


class Environment:
    evaluation_prepared = True

    def __init__(self, native, *, layout, step_limit=None):
        self.native = native
        self.layout = layout
        self.limit = step_limit

    def __getattr__(self, name):
        return getattr(self.native.env, name)

    def reset(self, seed=None, **options):
        if options:
            raise ValueError("Unknown RoboDojo reset options")
        if seed is None:
            layout = self.layout
        elif isinstance(seed, list):
            layout = seed[0]
        else:
            layout = seed
        self.native.reset(int(layout))
        if self.limit is not None:
            self.native.env.step_lim = min(self.native.env.step_lim, self.limit)

    def get_obs(self):
        return self.native.get_native_obs()

    def take_action(self, action):
        if self.is_episode_end():
            return
        # NativeEnv applies the benchmark's clipping and exact control cadence.
        action_type = "joint" if "left_arm_joint_state" in action else "ee"
        self.native.apply_action(action, action_type)

    def is_episode_end(self):
        env = self.native.env
        return bool(
            env.take_action_cnt[0] >= env.step_lim or env.end_flag[0] or env.is_success(env_idx=0)
        )

    def close(self):
        self.native.close(False)


def create_native(config):
    from robodojo_runtime.bridge import NativeEnv

    class OwnedNativeEnv(NativeEnv):
        def close(self, clear_cache=True):
            if self._closed:
                return
            self._closed = True
            faulthandler.dump_traceback_later(30, repeat=False)
            try:
                from isaaclab.sim import SimulationContext

                SimulationContext.clear_instance()
                self._close_capture_manager()
                if self.app is not None:
                    self._stop_replicator()
                    self.app.close(wait_for_replicator=False)
            finally:
                faulthandler.cancel_dump_traceback_later()

        @staticmethod
        def _stop_replicator():
            # RoboUse-RSI persists frames synchronously, with no asynchronous Replicator
            # writer to drain. Upstream wait_until_complete hangs after annotator
            # destruction on Isaac Sim 5.1; stop before closing the application.
            import omni.replicator.core as rep
            from omni.syntheticdata import SyntheticData

            SyntheticData.Get().reset(usd=False)
            rep.orchestrator.set_capture_on_play(False)
            rep.orchestrator.stop()

    return OwnedNativeEnv(config)
