"""Owned single and batched policy loops with per-step observation feedback."""

from openrsi.execution.policies.failure import policy_call


def eval_one_episode(env, client):
    policy_call(env, client, "reset")
    while not env.is_episode_end():
        policy_call(env, client, "update_obs", obs=env.get_obs())
        actions = policy_call(env, client, "get_action")
        if len(actions) == 0:
            raise ValueError("Policy returned an empty action chunk")
        for index, action in enumerate(actions):
            if env.is_episode_end():
                break
            env.take_action(action)
            if not env.is_episode_end() and index + 1 < len(actions):
                policy_call(env, client, "update_obs", obs=env.get_obs())


def eval_one_episode_batch(env, client):
    policy_call(env, client, "reset")
    while not env.is_episode_end():
        ids = list(env.get_running_env_idx_list())
        if not ids:
            raise RuntimeError("Nonterminal batch has no running environments")
        policy_call(env, client, "update_obs_batch", obs=env.get_obs_batch(ids))
        chunks = policy_call(env, client, "get_action_batch", obs=ids)
        if len(chunks) != len(ids) or any(len(chunk) == 0 for chunk in chunks):
            raise ValueError("Policy must return a nonempty chunk per active environment")
        # Unequal horizons replan the batch when the shortest remaining chunk ends.
        horizon = min(map(len, chunks))
        for step in range(horizon):
            running = set(env.get_running_env_idx_list())
            active = [(idx, chunk) for idx, chunk in zip(ids, chunks) if idx in running]
            if not active or env.is_episode_end():
                break
            active_ids = [idx for idx, _ in active]
            env.take_action_batch([chunk[step] for _, chunk in active], active_ids)
            if not env.is_episode_end() and step + 1 < horizon:
                remaining = [
                    idx for idx in active_ids if idx in set(env.get_running_env_idx_list())
                ]
                policy_call(env, client, "update_obs_batch", obs=env.get_obs_batch(remaining))
