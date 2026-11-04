# Adapted from RoboProbe (Apache-2.0); see licenses/RoboProbe-Apache-2.0.txt.
import unittest

from openrsi.analysis.roboprobe import compare


class OfficialAggregationTest(unittest.TestCase):
    def test_average_is_equal_weighted_across_dimensions(self):
        complete = {
            "task_a": [(True, 1.0)] * 50,
            "task_b": [(True, 1.0)] * 50,
            "task_c": [(False, 0.0)] * 50,
        }
        dimensions = {
            "Large": ["task_a", "task_b"],
            "Small": ["task_c"],
        }

        metrics = compare.aggregate_official_metrics(complete, dimensions)

        self.assertEqual(metrics["Large"]["success_rate"], 100.0)
        self.assertEqual(metrics["Small"]["success_rate"], 0.0)
        self.assertEqual(metrics["average"]["success_rate"], 50.0)
        self.assertAlmostEqual(metrics["micro"]["success_rate"], 200 / 3)

    def test_generalization_reports_standard_and_random_halves(self):
        raw = {
            "task_a": [(True, 1.0)] * 25,
            "task_a_random": [(False, 0.0)] * 25,
        }

        metrics = compare.aggregate_generalization_halves(raw, ["task_a"])

        self.assertEqual(metrics["standard"]["episodes"], 25)
        self.assertEqual(metrics["standard"]["success_rate"], 100.0)
        self.assertEqual(metrics["random"]["episodes"], 25)
        self.assertEqual(metrics["random"]["success_rate"], 0.0)

    def test_dimension_task_counts_match_official_42_task_table(self):
        self.assertEqual(
            {name: len(tasks) for name, tasks in compare.DIMENSIONS.items()},
            {
                "Generalization": 12,
                "Precision": 8,
                "Long-Horizon": 8,
                "Memory": 6,
                "Open": 8,
            },
        )
        self.assertEqual(
            len({task for tasks in compare.DIMENSIONS.values() for task in tasks}),
            42,
        )
