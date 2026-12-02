"""Single and batched chunk execution with per-step observation feedback."""

from robouse_rsi.execution.policies.failure import PolicyConnection
from robouse_rsi.runtime.runners.action_chunks import ActionChunkRunner


class PolicyRollout:
    def __init__(self, env, client):
        self.env = env
        self.policy = PolicyConnection(env, client)

    def start(self):
        self.policy.call("reset")

    def ended(self):
        return self.env.is_episode_end()

    def finish(self, turns, budget_exhausted):
        """The calling benchmark finalizes the score for native policy rollouts."""
        return None

    def propose(self, turn):
        self.policy.call("update_obs", obs=self.env.get_obs())
        actions = self.policy.call("get_action")
        if len(actions) == 0:
            raise ValueError("Policy returned an empty action chunk")
        return actions

    def execute(self, actions):
        for index, action in enumerate(actions):
            if self.ended():
                break
            self.env.take_action(action)
            if not self.ended() and index + 1 < len(actions):
                self.policy.call("update_obs", obs=self.env.get_obs())


class BatchPolicyRollout(PolicyRollout):
    def propose(self, turn):
        ids = list(self.env.get_running_env_idx_list())
        if not ids:
            raise RuntimeError("Nonterminal batch has no running environments")
        self.policy.call("update_obs_batch", obs=self.env.get_obs_batch(ids))
        chunks = self.policy.call("get_action_batch", obs=ids)
        if len(chunks) != len(ids) or any(len(chunk) == 0 for chunk in chunks):
            raise ValueError("Policy must return a nonempty chunk per active environment")
        return list(zip(ids, chunks))

    def execute(self, proposal):
        horizon = min(len(chunk) for _, chunk in proposal)
        for step in range(horizon):
            running = set(self.env.get_running_env_idx_list())
            active = [(idx, chunk) for idx, chunk in proposal if idx in running]
            if not active or self.ended():
                break
            ids = [idx for idx, _ in active]
            self.env.take_action_batch([chunk[step] for _, chunk in active], ids)
            if not self.ended() and step + 1 < horizon:
                running = set(self.env.get_running_env_idx_list())
                remaining = [idx for idx in ids if idx in running]
                self.policy.call("update_obs_batch", obs=self.env.get_obs_batch(remaining))


def eval_one_episode(env, client, *, workflow=None):
    return ActionChunkRunner(PolicyRollout(env, client)).run(workflow)


def eval_one_episode_batch(env, client, *, workflow=None):
    return ActionChunkRunner(BatchPolicyRollout(env, client)).run(workflow)
