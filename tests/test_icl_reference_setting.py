# Adapted under MIT; see licenses/RoboICL-MIT.txt.
import copy
import json
import tempfile
import unittest
from pathlib import Path

from robouse_rsi.config.icl_tasks import load_adaptive_horizons
from robouse_rsi.config.reference_setting import load_reference_setting


class ReferenceSettingTest(unittest.TestCase):
    def custom_setting(self):
        setting = load_reference_setting("references/one_shot_j12_b12.json")
        setting["schema"] = "robouse_rsi.reference_setting.custom.v1"
        setting["id"] = "local-reference-test"
        setting["zero_shot_tasks"] = []
        setting["one_shot_references"] = [
            next(row for row in setting["one_shot_references"] if row["task"] == "swap_blocks")
        ]
        return setting

    def load_temporary_setting(self, setting):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "setting.json"
            path.write_text(json.dumps(setting), encoding="utf-8")
            return load_reference_setting(path)

    def test_explicit_custom_setting_accepts_one_locked_reference(self):
        setting = self.load_temporary_setting(self.custom_setting())
        self.assertEqual(setting["schema"], "robouse_rsi.reference_setting.custom.v1")
        self.assertEqual(len(setting["one_shot_references"]), 1)

    def test_custom_partition_cannot_be_presented_as_paper_setting(self):
        setting = self.custom_setting()
        setting["schema"] = "robouse_rsi.reference_setting.v1"
        with self.assertRaisesRegex(ValueError, "Paper setting"):
            self.load_temporary_setting(setting)

    def test_custom_setting_rejects_empty_or_duplicate_references(self):
        for case in ("empty", "duplicate", "overlapping_partitions"):
            with self.subTest(case=case):
                setting = self.custom_setting()
                row = setting["one_shot_references"][0]
                if case == "empty":
                    setting["one_shot_references"] = []
                elif case == "duplicate":
                    setting["one_shot_references"].append(copy.deepcopy(row))
                else:
                    setting["zero_shot_tasks"] = [{"task": row["task"]}]
                with self.assertRaisesRegex(ValueError, "Custom setting"):
                    self.load_temporary_setting(setting)

    def test_custom_setting_preserves_source_and_window_validation(self):
        for case in (
            "overlap",
            "negative_start",
            "zero_horizon",
            "out_of_bounds",
            "source_path",
            "episode",
        ):
            with self.subTest(case=case):
                setting = self.custom_setting()
                row = setting["one_shot_references"][0]
                if case == "overlap":
                    row["selected_action_starts"][1] = row["selected_action_starts"][0] + 1
                elif case == "negative_start":
                    row["selected_action_starts"][0] = -1
                elif case == "zero_horizon":
                    row["reference_horizon"] = 0
                elif case == "out_of_bounds":
                    row["selected_action_starts"][-1] = row["source"]["total_frames"]
                elif case == "source_path":
                    row["source"]["install_path"] = "../episode_0000001.hdf5"
                else:
                    row["source"]["episode"] = 99
                with self.assertRaises(ValueError):
                    self.load_temporary_setting(setting)

    def test_paper_task_partition_and_locked_windows(self):
        setting = load_reference_setting("references/one_shot_j12_b12.json")
        self.assertEqual(len(setting["zero_shot_tasks"]), 8)
        self.assertEqual(len(setting["one_shot_references"]), 22)
        categories = {}
        for row in setting["zero_shot_tasks"] + setting["one_shot_references"]:
            categories[row["category"]] = categories.get(row["category"], 0) + 1
        self.assertEqual(categories, {"Open": 8, "Memory": 6, "Precision": 8, "Long-Horizon": 8})

    def test_reference_horizons_match_main_profile(self):
        setting = load_reference_setting("references/one_shot_j12_b12.json")
        horizons = load_adaptive_horizons()
        for row in setting["one_shot_references"]:
            self.assertEqual(row["reference_horizon"], horizons[row["task"]])
            self.assertNotIn("evaluation_status", row)
            self.assertNotIn("exception", row)
            self.assertNotIn("bundle_source_episode", row["source"])
        swap_blocks = next(
            row for row in setting["one_shot_references"] if row["task"] == "swap_blocks"
        )
        self.assertEqual(swap_blocks["reference_horizon"], 10)

    def test_replaced_upstream_sources_pin_their_original_revisions(self):
        setting = load_reference_setting("references/one_shot_j12_b12.json")
        records = {row["task"]: row["source"] for row in setting["one_shot_references"]}
        self.assertEqual(
            records["build_tower"]["repository_revision"],
            "0a709fe7863f6c869a8d141676585a883fce4270",
        )
        self.assertEqual(
            records["organize_table"]["repository_revision"],
            "16f509f1dd2a10a2ed7312ef0de8dd7db135869b",
        )

    def test_repository_episode_alias_is_explicit(self):
        setting = load_reference_setting("references/one_shot_j12_b12.json")
        records = {row["task"]: row["source"] for row in setting["one_shot_references"]}
        self.assertEqual(records["swap_blocks"]["episode"], 1)
        self.assertNotIn("repository_episode", records["swap_blocks"])
        self.assertEqual(records["play_Xylophone"]["episode"], 0)
        self.assertEqual(records["play_Xylophone"]["repository_episode"], 1)

    def test_missing_upstream_lfs_objects_use_archived_downloads(self):
        setting = load_reference_setting("references/one_shot_j12_b12.json")
        records = {row["task"]: row["source"] for row in setting["one_shot_references"]}
        for task in ("build_tower", "fill_pen_holder"):
            self.assertEqual(
                records[task]["download_url"],
                "https://github.com/Mosi-AI/RoboICL/releases/download/"
                f"paper-reference-sources-2026-09-29/{task}_episode_0000000.hdf5",
            )


if __name__ == "__main__":
    unittest.main()
