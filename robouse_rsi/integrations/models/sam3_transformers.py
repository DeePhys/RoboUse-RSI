"""Text SAM3 through Transformers, using an explicitly supplied local checkpoint.

The model and processor are provided by Hugging Face Transformers under Apache-2.0;
the separately acquired SAM3 weights retain their own license and access terms.
Point prompts require the existing native ``sam3`` adapter instead.
"""

from pathlib import Path

from robouse_rsi.integrations.models.segmentation import Sam3Adapter


class _TextProcessor:
    def __init__(self, model, processor, device):
        self.model = model
        self.processor = processor
        self.device = device

    def set_image(self, image):
        return image

    def set_text_prompt(self, *, prompt, state):
        inputs = self.processor(images=state, text=prompt, return_tensors="pt").to(self.device)
        outputs = self.model(**inputs)
        return self.processor.post_process_instance_segmentation(
            outputs, threshold=0.0, target_sizes=[(state.height, state.width)]
        )[0]


class TransformersSam3Adapter(Sam3Adapter):
    def start(self):
        import torch
        from transformers import Sam3Model, Sam3Processor

        checkpoint = Path(self.config["checkpoint"]).expanduser().resolve()
        if not checkpoint.is_dir():
            raise FileNotFoundError(checkpoint)
        self.torch = torch
        self.device = self.config.get("device", "cuda")
        self.model = Sam3Model.from_pretrained(str(checkpoint), local_files_only=True)
        self.model = self.model.to(self.device).eval()
        processor = Sam3Processor.from_pretrained(str(checkpoint), local_files_only=True)
        self.processor = _TextProcessor(self.model, processor, self.device)

    def call(self, operation, payload, options, context):
        if payload.get("point") is not None:
            raise ValueError("Transformers SAM3 supports text prompts; use native sam3 for points")
        return super().call(operation, payload, options, context)
