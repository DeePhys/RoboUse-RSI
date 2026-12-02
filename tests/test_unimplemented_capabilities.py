"""Unavailable capabilities fail explicitly before allocation or publication."""

import json

import pytest

from robouse_rsi.core.services import BaseAdapter
from robouse_rsi.integrations.models.policy import BasePolicy
from robouse_rsi.integrations.transport.http_rpc import (
    RpcError,
    check_response,
    make_error_response,
)
from robouse_rsi.integrations.transport.policy import dispatch_for


def test_policy_health_excludes_inherited_stubs_and_rpc_preserves_error_type():
    class SinglePolicy(BasePolicy):
        def get_action(self):
            return self._observation

    dispatch = dispatch_for(SinglePolicy())
    health = dispatch("healthz", (), {})
    assert "predict_actions" in health["operations"]
    assert "get_action_batch" not in health["operations"]
    assert "update_obs_batch" not in health["operations"]
    assert dispatch("predict_actions", ([1, 2],), {}) == [1, 2]
    with pytest.raises(NotImplementedError, match="get_action_batch") as error:
        dispatch("get_action_batch", (), {})
    with pytest.raises(RpcError, match="NotImplementedError") as remote:
        check_response(make_error_response(error.value), "get_action_batch")
    assert remote.value.error_type == "NotImplementedError"

    class BatchPolicy(SinglePolicy):
        def update_obs_batch(self, observations):
            self._batch = observations

        def get_action_batch(self, env_idx_list=None):
            return self._batch

    dispatch = dispatch_for(BatchPolicy())
    assert "get_action_batch" in dispatch("healthz", (), {})["operations"]
    dispatch("update_obs_batch", ([[3], [4]],), {})
    assert dispatch("get_action_batch", (), {}) == [[3], [4]]


def test_base_service_reports_the_missing_operation():
    with pytest.raises(NotImplementedError, match="predict_actions"):
        BaseAdapter().call("predict_actions", None, {}, None)


def test_unimplemented_failure_mode_does_not_allocate_a_simulator(monkeypatch):
    from robouse_rsi.evaluation.recovery import failure
    from robouse_rsi.runtime.hosts.robocasa import RecoveryEnvService

    monkeypatch.setattr(
        failure, "build_fresh_env", lambda **kwargs: pytest.fail("Allocated an unsupported mode")
    )
    host = object.__new__(RecoveryEnvService)
    host._env = None
    with pytest.raises(NotImplementedError, match="policy"):
        host.make_failure("task", mode="policy")
    assert host._env is None


def test_empty_export_exception_preserves_the_journal_and_a_readable_failure(tmp_path, monkeypatch):
    from robouse_rsi.runtime.datasets import recording
    from robouse_rsi.runtime.recording.finalize import finalize_run

    root = tmp_path / "run"
    root.mkdir()
    (root / "manifest.json").write_text(json.dumps({"recording": {"target": "both"}}))
    (root / "result.json").write_text(json.dumps({"execution": {"status": "completed"}}))
    journal = root / "evidence.json"
    journal.write_text('{"observation": 1}')
    before = journal.read_bytes()
    monkeypatch.setattr("robouse_rsi.runtime.recording.media.finalize_media", lambda root: None)

    def unavailable(root):
        raise NotImplementedError

    monkeypatch.setattr(recording, "finalize_with_runtime", unavailable)
    with pytest.warns(RuntimeWarning, match="journal retained: NotImplementedError"):
        finalize_run(root, owned=True, mode="standard")
    manifest = json.loads((root / "manifest.json").read_text())
    assert manifest["recording"]["finalization_error"] == "NotImplementedError"
    assert journal.read_bytes() == before
