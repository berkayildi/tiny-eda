"""Tests of the regression result: a lost task or a failed seed must never pass."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tinyeda import report  # noqa: E402

POINTS = ["add", "sub"]
EXTRA = {"run": "r", "tasks": 2, "wall_seconds": 1, "seeds_per_second": 1}


class ReportTest(unittest.TestCase):
    def merge(self, files, tasks=2, states=None):
        with tempfile.TemporaryDirectory() as tmp:
            results = Path(tmp) / "results"
            results.mkdir()
            for task, (oks, covered) in files.items():
                seeds = [{"seed": 10 * task + i, "passed": ok, "detail": "x"} for i, ok in enumerate(oks)]
                data = {"seconds": 1.5, "results": seeds, "covered": covered}
                (results / f"{task}.json").write_text(json.dumps(data))
            return report.merge(Path(tmp), tasks, states or {}, POINTS)

    def test_all_seeds_pass(self):
        summary = self.merge({0: ([True, True], ["add"]), 1: ([True], ["sub"])})
        self.assertTrue(report.passed(summary))
        self.assertEqual((summary["seeds"], summary["covered"], summary["task_seconds"]), (3, 2, 3.0))

    def test_failed_seed_fails_the_run_and_shows_the_repeat_command(self):
        summary = self.merge({0: ([True, False], ["add"]), 1: ([True], [])})
        self.assertFalse(report.passed(summary))
        text = report.markdown(summary | EXTRA, "repeat {seed}")
        self.assertIn("FAIL", text)
        self.assertIn("repeat 1", text)
        self.assertIn("Not covered: sub", text)

    def test_lost_task_fails_the_run(self):
        summary = self.merge({0: ([True], POINTS)}, states={1: "OUT_OF_MEMORY"})
        self.assertFalse(report.passed(summary))
        self.assertIn("Task 1: OUT_OF_MEMORY", report.markdown(summary | EXTRA, ""))

    def test_empty_run_fails(self):
        self.assertFalse(report.passed(self.merge({}, tasks=0)))


if __name__ == "__main__":
    unittest.main()
