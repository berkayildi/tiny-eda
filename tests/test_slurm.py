"""Tests of the wait for Slurm jobs and of the job names."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tinyeda import __main__ as cli  # noqa: E402
from tinyeda import slurm  # noqa: E402


class WaitTest(unittest.TestCase):
    def test_a_short_controller_failure_is_not_an_error(self):
        with mock.patch.object(slurm, "active", side_effect=[True, RuntimeError("no answer"), True, False]) as active:
            slurm.wait(1, poll=0)
        self.assertEqual(active.call_count, 4)

    def test_a_long_controller_failure_is_an_error(self):
        broken = mock.patch.object(slurm, "active", side_effect=RuntimeError("no answer"))
        with broken, self.assertRaises(RuntimeError):
            slurm.wait(1, poll=0, patience=-1)


class FlowTest(unittest.TestCase):
    def test_names_are_different_for_equal_last_parts(self):
        self.assertEqual(cli.job_name("//designs/picorv32:pnr"), "designs.picorv32.pnr")
        self.assertNotEqual(cli.job_name("//a:pnr"), cli.job_name("//b:pnr"))

    def test_two_targets_with_one_name_are_an_error(self):
        args = cli.parse(["flow", "//a/b:c", "//a:b.c"])
        with mock.patch.object(cli, "new_run", return_value=Path("/run")), self.assertRaises(SystemExit):
            args.run(args)

    def test_an_interrupt_cancels_all_jobs(self):
        args = cli.parse(["flow", "//a:x", "//b:x"])
        with (
            mock.patch.object(cli, "new_run", return_value=Path("/run")),
            mock.patch.object(slurm, "submit", side_effect=["1", "2"]),
            mock.patch.object(slurm, "wait", side_effect=KeyboardInterrupt),
            mock.patch.object(slurm, "cancel") as cancel,
            self.assertRaises(KeyboardInterrupt),
        ):
            args.run(args)
        cancel.assert_called_once_with("1", "2")


if __name__ == "__main__":
    unittest.main()
