"""Regression coverage for memory paths, publication and context output."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from memory_fixtures import sample_memory

from robouse_rsi.context.memory.definition import schema
from robouse_rsi.context.memory.definition.interaction import Interaction
from robouse_rsi.context.memory.storage.store import BANK_ROOT, MemoryBank
from robouse_rsi.context.selection import fewshot_select
from robouse_rsi.core.types import Interaction as RuntimeInteraction

ROOT = Path(__file__).resolve().parents[1]


class MemoryArchitectureTests(unittest.TestCase):
    def run_cli(self, *args, env=None):
        return subprocess.run(
            [sys.executable, *args],
            cwd=ROOT,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        ).stdout

    def test_memory_and_runtime_share_interaction_type(self):
        self.assertIs(Interaction, RuntimeInteraction)

    def test_memory_defaults_to_user_data_not_packaged_priors(self):
        from robouse_rsi.utils.paths import external_assets

        self.assertEqual(BANK_ROOT, external_assets() / "data/memory/robocasa")
        from robouse_rsi.config.memory import bank_root, fewshot_root

        self.assertEqual(bank_root({}), BANK_ROOT)
        self.assertEqual(fewshot_root({}), external_assets() / "data/fewshot_bank")

    def test_selection_cli_reads_configured_bank(self):
        args = [
            "--kind",
            "pnp",
            "--instruction",
            "pick up a mug",
            "--limit",
            "3",
            "--task-slots",
            "1",
        ]
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory) / "global"
            folder.mkdir()
            meta, body = sample_memory()
            (folder / (meta["id"] + ".md")).write_text(schema.render(meta, body))
            env = dict(os.environ, MEMORY_BANK=directory)
            expected = self.run_cli(
                "-m", "robouse_rsi.cli.main", "memory", "select", *args, env=env
            )
            self.assertIn("Synthetic mug sample", expected)

    def test_publication_corroboration_and_conflict_preserve_bank(self):
        metadata, body = sample_memory()
        memory_id = metadata["id"]
        metadata["related"] = []
        with tempfile.TemporaryDirectory() as directory:
            bank = MemoryBank(directory)

            def draft(cell, text=body):
                folder = bank.inbox_dir / cell
                folder.mkdir(parents=True)
                entry = dict(
                    metadata, evidence={"cells": [cell], "attempts": 1}, confidence="single-shot"
                )
                (folder / "draft.md").write_text(schema.render(entry, text))

            draft("grasp_s1")
            self.assertEqual(bank.merge_inbox("grasp_s1", dry_run=True)["published"], [memory_id])
            destination = bank.global_dir / f"{memory_id}.md"
            self.assertFalse(destination.exists())
            bank.merge_inbox("grasp_s1")
            draft("grasp_s2")
            bank.merge_inbox("grasp_s2")
            draft("carry_s3")
            bank.merge_inbox("carry_s3")
            published, _ = schema.split_frontmatter(destination)
            self.assertEqual(published["confidence"], "verified")
            self.assertEqual(
                set(published["evidence"]["cells"]), {"grasp_s1", "grasp_s2", "carry_s3"}
            )
            original = destination.read_bytes()
            draft("other_s4", body + "\nA different conclusion.\n")
            self.assertTrue(bank.merge_inbox("other_s4")["conflicts"])
            self.assertEqual(destination.read_bytes(), original)
            self.assertEqual(bank.validate(), [])
            self.assertIn(memory_id, bank.index_path.read_text())

    def test_only_approved_fewshots_reach_output(self):
        with tempfile.TemporaryDirectory() as directory:
            for name, approved in [("accepted", True), ("pending", False)]:
                folder = Path(directory) / "robotwin" / "handover_block" / name
                folder.mkdir(parents=True)
                (folder / "notes.json").write_text(json.dumps({"approved": approved}))
                (folder / "raw.json").write_text(json.dumps({"kind": "repair"}))
                (folder / "exemplar.txt").write_text("Example")
            from robouse_rsi.context.memory.ingestion.examples import load_examples

            selected = fewshot_select.pick(
                "robotwin", "handover_block", 2, examples=load_examples(directory)
            )
            self.assertEqual(len(selected), 1)
            self.assertEqual(Path(selected[0].source).name, "accepted")

    def test_compression_keeps_original_and_recent_images(self):
        from robouse_rsi.integrations.providers.message_retention import compress_messages

        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": str(i)},
                    {"type": "text", "text": "observed"},
                ],
            }
            for i in range(10)
        ]
        compact = compress_messages(messages, keep_recent_turns=1)
        self.assertEqual(compact[:2], messages[:2])
        self.assertEqual(compact[-2:], messages[-2:])
        self.assertEqual(compact[2]["content"], [{"type": "text", "text": "observed"}])
        self.assertEqual(messages[2]["content"][0]["type"], "image_url")


if __name__ == "__main__":
    unittest.main()
