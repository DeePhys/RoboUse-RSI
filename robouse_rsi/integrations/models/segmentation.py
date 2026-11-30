# Copyright 2026 The RPent Authors.
# Licensed under the Apache License, Version 2.0.
# Model invocation and top-mask selection adapted from rpent/robots/components/
# sam3_server.py at 0e406bb96d670d0c18a4cea9a6ea047119661d19.
"""Optional local SAM3 service; imports and weights load only on first use."""

import hashlib
import math
from pathlib import Path

import numpy as np

from robouse_rsi.core.services import BaseAdapter
from robouse_rsi.integrations.configuration import settings
from robouse_rsi.robotics.perception.mask_anchor import mask_geometry


class Sam3Adapter(BaseAdapter):
    operations = frozenset({"segment"})
    read_operations = operations

    def __init__(self, spec):
        self.config = settings(spec, {"checkpoint", "device"}, {"checkpoint"})
        self.model = self.processor = self._state = None
        self._digest = None

    def start(self):
        import torch
        from sam3.model.sam3_image_processor import Sam3Processor
        from sam3.model_builder import build_sam3_image_model

        checkpoint = Path(self.config["checkpoint"]).expanduser().resolve()
        if not checkpoint.is_file():
            raise FileNotFoundError(checkpoint)
        self.torch = torch
        self.device = self.config.get("device", "cuda")
        self.model = build_sam3_image_model(
            device=self.device,
            checkpoint_path=str(checkpoint),
            load_from_HF=False,
            enable_inst_interactivity=True,
        )
        self.processor = Sam3Processor(self.model, device=self.device, confidence_threshold=0.0)

    def call(self, operation, payload, options, context):
        from contextlib import nullcontext

        from PIL import Image

        if operation != "segment" or options:
            raise ValueError("Unsupported segmentation operation/options")
        image = np.asarray(payload["image"])
        if image.ndim != 3 or image.shape[2] != 3 or image.dtype != np.uint8:
            raise ValueError("Segmentation requires uint8 RGB")
        prompt = payload.get("text_prompt", "")
        point = payload.get("point")
        if point is not None:
            point = np.asarray(point)
            if (
                point.shape != (2,)
                or not np.isfinite(point).all()
                or not (0 <= point[0] < image.shape[0] and 0 <= point[1] < image.shape[1])
                or prompt
            ):
                raise ValueError("Invalid point segmentation query")
        score = payload.get("min_score", 0.2)
        if (
            not isinstance(prompt, str)
            or (point is None and not prompt.strip())
            or type(score) not in (int, float)
            or not math.isfinite(score)
            or not 0 <= score <= 1
        ):
            raise ValueError("Invalid segmentation query")
        digest = hashlib.sha256(str(image.shape).encode() + image.tobytes()).hexdigest()
        autocast = (
            self.torch.autocast("cuda", dtype=self.torch.bfloat16)
            if self.device.startswith("cuda")
            else nullcontext()
        )
        with self.torch.inference_mode(), autocast:
            if digest != self._digest:
                self._state = self.processor.set_image(Image.fromarray(image))
                self._digest = digest
            if point is None:
                result = self.processor.set_text_prompt(prompt=prompt, state=self._state)
            else:
                masks, scores, _ = self.model.predict_inst(
                    self._state,
                    point_coords=np.asarray([[point[1], point[0]]], dtype=np.float32),
                    point_labels=np.ones(1, dtype=np.int32),
                    multimask_output=True,
                )
                result = {"masks": masks, "scores": scores}
        masks, scores = result.get("masks"), result.get("scores")
        if masks is None or scores is None:
            return {"found": False}

        def array(value):
            return value if isinstance(value, np.ndarray) else value.detach().float().cpu().numpy()

        masks, scores = array(masks), array(scores).reshape(-1)
        if not masks.size or not scores.size:
            return {"found": False}
        if masks.ndim == 4 and masks.shape[1] == 1:
            masks = masks[:, 0]
        if masks.ndim == 2:
            masks = masks[None]
        if masks.ndim != 3 or masks.shape[0] != len(scores):
            raise ValueError("Unexpected SAM3 mask/score shape")
        index = int(np.argmax(scores))
        confidence = float(scores[index])
        mask = masks[index] > 0
        if confidence < score or not mask.any():
            return {"found": False, "score": confidence}
        value = {"found": True, "score": confidence, **mask_geometry(mask)}
        if result.get("boxes") is not None:
            value["box_px"] = array(result["boxes"])[index].reshape(-1)[:4].tolist()
        if payload.get("return_mask", False):
            value["mask"] = mask
        return value

    def close(self):
        self.model = self.processor = self._state = None
        self._digest = None
