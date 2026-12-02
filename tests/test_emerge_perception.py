"""Real adapter contracts with light model substitutes; native runs are separate."""

from types import SimpleNamespace

import numpy as np
import pytest

from robouse_rsi.core.decisions import ToolCall, ToolExecutionContext
from robouse_rsi.core.services import ServiceSpec
from robouse_rsi.core.types import Observation
from robouse_rsi.execution.tools.capabilities import CapabilityRegistry
from robouse_rsi.execution.tools.perception import register_segmentation
from robouse_rsi.orchestration.assembly.perception import register_perception
from robouse_rsi.orchestration.planning.verified_plan import VerifiedPlan as EmergeState


def test_perception_measures_masks_and_uses_independent_context(tmp_path):
    observation = Observation(
        "fixture", 0, images={"overview": np.zeros((8, 8, 3), dtype=np.uint8)}
    )
    requests = []

    class Segmenter:
        def call(self, query, **kwargs):
            mask = np.zeros((8, 8), dtype=bool)
            mask[2:5, 3:6] = True
            assert query["return_mask"]
            return {"found": True, "centroid_rc": [3, 4], "score": 0.8, "mask": mask}

    class Model:
        def call(self, payload, **kwargs):
            requests.append(payload)
            assert '"history": []' in payload["prompt"]
            assert '"capabilities": []' in payload["prompt"]
            return {
                "objects": ["p1-q0: fixture"],
                "relations": [],
                "task_region": "measured pixel 3,4",
                "uncertainty": ["no world geometry"],
            }

    tools = CapabilityRegistry()
    register_segmentation(tools, Segmenter(), lambda: observation, cameras={"cam_head": "overview"})
    state = EmergeState()
    services = SimpleNamespace(role=lambda _: Model(), recorder=None)
    register_perception(
        tools,
        services,
        SimpleNamespace(observe=lambda: observation),
        state,
        tmp_path,
        {"role": "perceiver", "tool_name": "emerge.perceive"},
    )
    args = {"queries": [{"text_prompt": "fixture", "camera": "cam_head"}]}
    _, handler = tools.resolve(ToolCall("test", "emerge.perceive", args))
    result = handler(args, ToolExecutionContext("test", observation, lambda: False, lambda _: None))
    assert result.executed_steps == 0 and result.data["measurements"][0]["result"]["found"]
    assert "observation" not in result.data["measurements"][0]["result"]
    assert state.facts["perception"]["value"]["source_step"] == 0
    assert (tmp_path / "perception-00001/result.json").is_file()


def test_sam3_alternative_is_lazy_validates_text_and_releases_resources():
    from robouse_rsi.integrations.registry import builtin_registry

    adapter = builtin_registry().create(ServiceSpec("sam3_transformers", {"checkpoint": "."}))
    assert adapter.model is None
    with pytest.raises(ValueError, match="text prompts"):
        adapter.call("segment", {"point": [0, 0]}, {}, None)
    with pytest.raises(ValueError, match="uint8 RGB"):
        adapter.call("segment", {"image": np.zeros((2, 2)), "text_prompt": "bowl"}, {}, None)
    adapter.model = object()
    adapter.close()
    assert adapter.model is adapter.processor is adapter._state is None
