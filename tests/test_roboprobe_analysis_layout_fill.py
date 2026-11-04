# Adapted from RoboProbe (Apache-2.0); see licenses/RoboProbe-Apache-2.0.txt.
import json

from openrsi.analysis.roboprobe.layout_fill import plan, skipped_and_pending


def test_skipped_layouts_sit_behind_highest_completed():
    skipped, pending = skipped_and_pending(range(28, 34), [28, 30, 31, 32])
    assert skipped == {29}
    assert pending == {33}


def test_no_completed_layouts_are_all_pending():
    skipped, pending = skipped_and_pending(range(4, 10), [])
    assert skipped == set()
    assert pending == {4, 5, 6, 7, 8, 9}


def test_plan_assigns_skipped_layout_to_free_gpu(tmp_path):
    result_root = tmp_path
    run = result_root / "2026-09-02_gpick-shard-28-33"
    run.mkdir()
    details = {str(i): {"layout_id": i, "success": i == 28} for i in list(range(29)) + [30, 31, 32]}
    (run / "_result.json").write_text(json.dumps({"details": details}))
    (result_root / "_resume_2026-09-02_gpick-shard-28-33.json").write_text(
        json.dumps({"completed_layout_ids": [28, 30, 31, 32]})
    )
    summary = plan(
        result_root=result_root,
        layout_total=34,
        run_globs=["2026-09-02_gpick-shard-*"],
        live_shards=[
            {
                "gpu": 4,
                "run_id": "2026-09-02_gpick-shard-28-33",
                "first": 28,
                "last": 33,
            }
        ],
        live_fills=set(),
        occupied={4},
        gpu_ids=[0, 4],
    )
    assert summary["fillable"] == [29]
    assert 33 not in summary["fillable"]
    assert summary["assignments"] == [{"gpu": 0, "layout_id": 29}]
