import json

from robouse_rsi.evaluation.comparison.supervision import summarize, write_dashboard
from robouse_rsi.runtime.recording import ExperimentRecorder


def test_comparison_uses_canonical_outcomes_and_roles(tmp_path, monkeypatch):
    monkeypatch.setenv("ROBOUSE_RSI_RECORDING_PRIMARY", "interaction")
    run = tmp_path / "run"
    recording = ExperimentRecorder(run)
    episode = recording.episode()
    episode.call("llm", "generate", lambda: {"ok": True}, role="judge")
    episode.event("runtime", "repair", data={"steps": 2})
    episode.finish("infrastructure_error")
    recording.finish("infrastructure_error")
    value = summarize(run)
    assert value["task"]["success"] is None
    assert value["calls"] == {"screen": 0, "judge": 1, "planner": 0, "interventions": 1}
    manifest = tmp_path / "compare.json"
    manifest.write_text(json.dumps({"runs": ["run"]}))
    html = write_dashboard(manifest).read_text()
    assert "error" in html and "None" in html
