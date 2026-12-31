"""Tests of the layout limits."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tinyeda import layout  # noqa: E402

GOOD = {"route_violations": 0, "antenna_violations": 0, "setup_slack_ns": 0.1, "hold_slack_ns": 0.0}


class LayoutTest(unittest.TestCase):
    def test_clean_layout(self):
        self.assertEqual(layout.problems(GOOD), [])

    def test_each_limit(self):
        bad_values = {"route_violations": 1, "antenna_violations": 2, "setup_slack_ns": -0.001, "hold_slack_ns": -1}
        for name, bad in bad_values.items():
            self.assertEqual(len(layout.problems(GOOD | {name: bad})), 1)

    def test_missing_metric_is_a_problem(self):
        self.assertEqual(len(layout.problems({})), 4)


if __name__ == "__main__":
    unittest.main()
