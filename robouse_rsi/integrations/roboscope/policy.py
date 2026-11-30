"""Share one reference Pi0.5 model through RoboScope's public Policy server."""

from __future__ import annotations

import json
import random
import time
from contextlib import contextmanager
from pathlib import Path

import numpy as np
from roboscope_kit import ActionChunk, Policy, PolicyCapabilities

from robouse_rsi.integrations.roboscope.codec import decode_observation, encode_actions


class EpisodeRandomState:
    """Swap process generators while Kit serializes inference requests."""

    def __init__(self, torch):
        self.torch = torch

    def capture(self):
        return (
            random.getstate(),
            np.random.get_state(),
            self.torch.get_rng_state(),
            self.torch.cuda.get_rng_state_all() if self.torch.cuda.is_available() else [],
        )

    def restore(self, state):
        python, numpy, cpu, cuda = state
        random.setstate(python)
        np.random.set_state(numpy)
        self.torch.set_rng_state(cpu)
        if cuda:
            self.torch.cuda.set_rng_state_all(cuda)

    def seeded(self, seed):
        original = self.capture()
        try:
            random.seed(seed)
            np.random.seed(seed % (2**32))
            self.torch.manual_seed(seed)
            return self.capture()
        finally:
            self.restore(original)

    @contextmanager
    def activate(self, episode):
        original = self.capture()
        self.restore(episode["random_state"])
        try:
            yield
        finally:
            episode["random_state"] = self.capture()
            self.restore(original)


class RoboUseRSIPolicy(Policy):
    """Pi0.5's only episode-local model field is its latest observation.

    Other policy families can keep additional histories or private generators;
    they require their own explicit state adapter before sharing a replica.
    """

    def __init__(self, config):
        if set(config) - {"model", "settings", "metrics_path"}:
            raise ValueError("Unknown RoboScope policy configuration fields")
        if config.get("model", "pi05_rlinf") != "pi05_rlinf":
            raise ValueError("Shared RoboScope inference currently supports pi05_rlinf only")
        self.config = config
        self.model = None
        self.episodes = {}
        self.random = None

    def _metric(self, event, **values):
        path = self.config.get("metrics_path")
        if path:
            path = Path(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as output:
                output.write(json.dumps({"event": event, "time": time.time(), **values}) + "\n")

    def load(self, context):
        import torch

        from robouse_rsi.integrations.models.loading import load_model

        if context.benchmark.name != "robodojo":
            raise ValueError("Shared Pi0.5 inference requires the RoboDojo contract")
        settings = dict(self.config.get("settings", {}))
        if context.checkpoint_path:
            configured = settings.get("weights")
            if configured and Path(configured).resolve() != Path(context.checkpoint_path).resolve():
                raise ValueError("Session checkpoint differs from configured Pi0.5 weights")
            settings["weights"] = context.checkpoint_path
        self.seed = int(settings.get("seed", 0))
        started = time.perf_counter()
        self.model = load_model("pi05_rlinf", settings, benchmark="robodojo")
        self.random = EpisodeRandomState(torch)
        self._metric(
            "model_load",
            elapsed_s=time.perf_counter() - started,
            checkpoint=settings["weights"],
            seed=self.seed,
        )
        return PolicyCapabilities(
            supported_benchmarks=("robodojo",),
            supported_suites={"robodojo": ("arx_x5", "arx_x5_randomized")},
            required_features=(
                "images.head",
                "images.left_wrist",
                "images.right_wrist",
                "state.joints",
                "state.ee_pose",
                "language.instruction",
            ),
            supported_action_chunk_sizes=tuple(range(1, 257)),
            action_representations={"robodojo": "robodojo.x5-joint-v1"},
            step_observation_updates=("robodojo",),
        )

    def reset(self, context):
        seed = context.metadata.get("seed", self.seed)
        if type(seed) is not int or seed < 0:
            raise ValueError("Episode seed must be a nonnegative integer")
        self.episodes[context.episode_id] = {
            "random_state": self.random.seeded(seed),
            "observation": None,
            "seed": seed,
            "task": context.task_id,
        }
        self._metric("reset", episode_id=context.episode_id, seed=seed, task=context.task_id)

    def _episode(self, episode_id):
        if episode_id not in self.episodes:
            raise ValueError("reset must precede an episode's observations")
        return self.episodes[episode_id]

    def observe(self, observation):
        self._episode(observation.episode_id)["observation"] = decode_observation(observation)

    def act(self, observation):
        self.observe(observation)
        episode = self._episode(observation.episode_id)
        started = time.perf_counter()
        with self.random.activate(episode):
            self.model.update_obs(episode["observation"])
            try:
                actions = encode_actions(self.model.get_action())
            finally:
                # No observations from a completed request remain in shared model state.
                self.model.reset()
        self._metric(
            "inference",
            episode_id=observation.episode_id,
            step=observation.step,
            elapsed_s=time.perf_counter() - started,
            actions=len(actions),
        )
        return ActionChunk(actions)

    def end_episode(self, episode_id):
        self.episodes.pop(episode_id, None)
        self._metric("end_episode", episode_id=episode_id)

    def unload(self):
        self.episodes.clear()
        if self.model is not None:
            self.model.close()
            self.model = None


def serve_policy(config, socket_path, *, preload=False):
    from roboscope_kit import SessionContext
    from roboscope_kit.benchmark_specs import get_benchmark_spec
    from roboscope_kit.server import PolicyServer

    server = PolicyServer(RoboUseRSIPolicy(config), socket_path)
    errors = []
    thread = None
    if preload:
        context = SessionContext(
            session_id="robouse-rsi-shared-pi05",
            checkpoint_path=config["settings"]["weights"],
            benchmark=get_benchmark_spec("robodojo", "arx_x5"),
        )
        # Use the same public protocol for load in standalone and managed modes.
        import threading

        from roboscope_kit import PolicyClient

        def initialize():
            client = PolicyClient(socket_path, timeout_s=900, encoding="msgpack")
            try:
                client.wait_until_ready(30)
                client.load(context)
            except Exception as error:
                errors.append(error)
                # A failed model load must terminate a standalone service so its
                # supervisor can report failure immediately and release resources.
                client.unload()
            finally:
                client.close()

        thread = threading.Thread(target=initialize, daemon=True)
        thread.start()
    server.serve()
    if thread is not None:
        thread.join(timeout=1)
    if errors:
        raise RuntimeError("RoboScope policy initialization failed") from errors[0]


# Import name used by existing external plugins.
OpenRSIPolicy = RoboUseRSIPolicy
