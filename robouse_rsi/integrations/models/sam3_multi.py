import numpy as np

from robouse_rsi.integrations.models.sam3_local import _array, shared
from robouse_rsi.robotics.perception.segmentation import Segment


def candidates(masks, scores, *, min_score=0.0, max_masks=8):
    if masks is None or scores is None:
        return []
    masks, scores = _array(masks), _array(scores).reshape(-1)
    if masks.size == 0:
        return []
    if masks.ndim == 4 and masks.shape[1] == 1:
        masks = masks[:, 0]
    if masks.ndim == 2:
        masks = masks[None]
    if masks.ndim != 3 or len(masks) != len(scores):
        raise ValueError("Invalid SAM3 candidate shapes")
    out = []
    for i in np.argsort(-scores):
        if not np.isfinite(scores[i]) or scores[i] < min_score:
            continue
        mask = masks[i] > 0
        ys, xs = np.nonzero(mask)
        if not len(xs):
            continue
        out.append(
            Segment(
                mask,
                float(scores[i]),
                (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())),
                int(mask.sum()),
            )
        )
        if len(out) >= max_masks:
            break
    return out


class LocalCandidates:
    def __init__(self, checkpoint):
        self.model = shared(str(checkpoint))

    def health(self):
        return {"ok": True, "backend": "local_sam3"}

    def close(self):
        pass  # process-wide shared model; no owned network resources

    def segment(
        self,
        image,
        *,
        text=None,
        points=None,
        labels=None,
        box=None,
        max_masks=8,
        min_score=0.0,
        multimask=None,
    ):
        if type(max_masks) is not int or max_masks < 1 or not 0 <= min_score <= 1:
            raise ValueError("Invalid candidate limits")
        if (text is not None) == (points is not None or box is not None):
            raise ValueError("Provide text or points/box")
        if text is not None and (
            not isinstance(text, str) or not text.strip() or labels is not None
        ):
            raise ValueError("Invalid text prompt")
        rgb = np.ascontiguousarray(np.asarray(image)[..., :3].astype(np.uint8))
        if rgb.ndim != 3 or rgb.shape[2] != 3:
            raise ValueError("Expected RGB image")
        h, w = rgb.shape[:2]
        xy = None if points is None else np.asarray(points, dtype=np.float32)
        lab = None
        if xy is not None:
            if (
                xy.ndim != 2
                or xy.shape[1] != 2
                or not len(xy)
                or not np.isfinite(xy).all()
                or (xy < 0).any()
                or (xy[:, 0] >= w).any()
                or (xy[:, 1] >= h).any()
            ):
                raise ValueError("points must be valid image (x,y) coordinates")
            lab = np.ones(len(xy), dtype=np.int64) if labels is None else np.asarray(labels)
            if lab.shape != (len(xy),) or not np.isin(lab, [0, 1]).all():
                raise ValueError("One binary label is required per point")
        elif labels is not None:
            raise ValueError("labels require points")
        bbox = None if box is None else np.asarray(box, dtype=np.float32)
        if bbox is not None and (
            bbox.shape != (4,)
            or not np.isfinite(bbox).all()
            or not (0 <= bbox[0] < bbox[2] <= w and 0 <= bbox[1] < bbox[3] <= h)
        ):
            raise ValueError("Invalid image box")
        model = self.model
        with model._lock, model._torch.inference_mode(), model._autocast():
            state = model._state_for(rgb)
            model._processor.reset_all_prompts(state)
            if text is not None:
                out = model._processor.set_text_prompt(prompt=text.strip(), state=state)
                return candidates(
                    out.get("masks"), out.get("scores"), min_score=min_score, max_masks=max_masks
                )
            if multimask is None:
                multimask_output = xy is not None and len(xy) == 1 and bbox is None
            else:
                multimask_output = bool(multimask)
            masks, scores, _ = model._model.predict_inst(
                state,
                point_coords=xy,
                point_labels=lab,
                box=bbox,
                multimask_output=multimask_output,
            )
            return candidates(masks, scores, min_score=min_score, max_masks=max_masks)
