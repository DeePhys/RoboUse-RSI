"""Boundary tests for the experimental Codex transport."""

import base64
import importlib.util
from pathlib import Path
import tempfile
import unittest

from openrsi.services import codex as adapter


class CodexAdapterTests(unittest.TestCase):
    def test_nested_image_order_preserves_history_mapping(self):
        def pic(data):
            return {
                "type": "input_image",
                "image_url": "data:image/png;base64," + base64.b64encode(data).decode(),
            }

        payload = {
            "input": [
                {"role": "user", "content": [pic(b"old")]},
                {"role": "user", "content": [pic(b"current")]},
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            prompt, paths = adapter.prepare_prompt(payload, Path(tmp))
            self.assertEqual([p.read_bytes() for p in paths], [b"old", b"current"])
            self.assertLess(
                prompt.index('"attachment_index": 1'), prompt.index('"attachment_index": 2')
            )
            self.assertNotIn("base64,", prompt)

    def test_invalid_actions_fail_before_dispatch(self):
        schema = {"properties": {"actions": {"minItems": 1, "maxItems": 5}}}
        for rows in (
            [],
            [[0] * 13],
            [[True] * 14],
            [[float("nan")] * 14],
            [[float("inf")] * 14],
            [[0] * 14] * 6,
        ):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                adapter.validate_output({"actions": rows, "execution_note": ""}, schema)
        adapter.validate_output(
            {"actions": [[0.01] * 14] * 5, "execution_note": "approach"}, schema
        )

    def test_remote_images_are_not_silently_fetched(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(ValueError):
            adapter.prepare_prompt(
                {"input": [{"type": "input_image", "image_url": "https://example.com/image.png"}]},
                Path(tmp),
            )


if __name__ == "__main__":
    unittest.main()
