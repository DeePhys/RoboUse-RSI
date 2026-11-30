"""Lossless, deduplicated array artifacts instead of pixel arrays in JSON logs."""

import hashlib
import json
from dataclasses import fields, is_dataclass
from pathlib import Path

import numpy as np


class ArtifactStore:
    def __init__(self, directory):
        self.directory = Path(directory)

    def encode(self, value):
        if is_dataclass(value) and not isinstance(value, type):
            return {field.name: self.encode(getattr(value, field.name)) for field in fields(value)}
        if isinstance(value, np.ndarray):
            if value.ndim < 2 or value.size < 1024:
                return value.tolist()
            digest = hashlib.sha256(
                str((value.shape, value.dtype.str)).encode() + value.tobytes()
            ).hexdigest()
            png = value.dtype == np.uint8 and value.ndim == 3 and value.shape[2] in (3, 4)
            relative = f"arrays/{digest}.{'png' if png else 'npy'}"
            target = self.directory / relative
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                if png:
                    from PIL import Image

                    Image.fromarray(value).save(target)
                else:
                    np.save(target, value, allow_pickle=False)
            return {
                "array_artifact": relative,
                "shape": list(value.shape),
                "dtype": value.dtype.str,
            }
        if isinstance(value, np.generic):
            return value.item()
        if isinstance(value, dict):
            return {key: self.encode(child) for key, child in value.items()}
        if isinstance(value, (tuple, list)):
            return [self.encode(child) for child in value]
        return value

    def write(self, name, value):
        with (self.directory / name).open("w") as stream:
            json.dump(self.encode(value), stream, ensure_ascii=False, indent=2)

    def decode(self, value):
        if isinstance(value, dict) and set(value) == {"array_artifact", "shape", "dtype"}:
            path = (self.directory / value["array_artifact"]).resolve()
            if not path.is_relative_to(self.directory.resolve()):
                raise ValueError("Array artifact escapes its run")
            if path.suffix == ".png":
                from PIL import Image

                array = np.array(Image.open(path))
            else:
                array = np.load(path, allow_pickle=False)
            if list(array.shape) != value["shape"] or array.dtype.str != value["dtype"]:
                raise ValueError("Array artifact metadata mismatch")
            return array
        if isinstance(value, dict):
            return {key: self.decode(child) for key, child in value.items()}
        if isinstance(value, list):
            return [self.decode(child) for child in value]
        return value
