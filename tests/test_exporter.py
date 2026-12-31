"""Tests of the metrics exporter with recorded shapes of the Slurm output."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "monitoring"))
import exporter  # noqa: E402

NODE = {"name": "n1", "state": ["IDLE"], "cpus": 4, "alloc_cpus": 1, "real_memory": 1800, "alloc_memory": 400}


def job(state, submitted=0, tasks=""):
    return {"job_state": [state], "submit_time": {"number": submitted}, "array_task_string": tasks}


class ExporterTest(unittest.TestCase):
    def test_pending_array_counts_each_task(self):
        self.assertEqual(exporter.pending_tasks("3,7-20%4"), 15)
        self.assertEqual(exporter.pending_tasks("5"), 1)
        self.assertEqual(exporter.pending_tasks(""), 1)

    def test_queue_state_and_oldest_pending_job(self):
        jobs = [job("RUNNING"), job("PENDING", 40, "0-9"), job("PENDING", 90)]
        lines = exporter.cluster_metrics(jobs, [NODE], now=100)
        self.assertIn('tinyeda_jobs{state="running"} 1', lines)
        self.assertIn('tinyeda_jobs{state="pending"} 11', lines)
        self.assertIn("tinyeda_oldest_pending_seconds 60", lines)

    def test_node_states(self):
        for states, up in ((["IDLE"], 1), (["MIXED"], 1), (["DOWN", "NOT_RESPONDING"], 0), (["IDLE", "DRAIN"], 0)):
            lines = exporter.cluster_metrics([], [NODE | {"state": states}], now=0)
            self.assertIn(f'tinyeda_node_up{{node="n1"}} {up}', lines)

    def test_node_cgroup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "cpu.stat").write_text("usage_usec 2500000\n")
            (root / "memory.stat").write_text("anon 1000\nfile 2000\n")
            (root / "memory.events").write_text("oom 1\noom_kill 3\n")
            (root / "io.pressure").write_text("some avg10=0.00 avg60=0.00 avg300=0.00 total=1500000\nfull total=0\n")
            lines = exporter.node_metrics(root)
        self.assertIn("tinyeda_cpu_seconds_total 2.5", lines)
        self.assertIn("tinyeda_oom_kills_total 3", lines)
        self.assertIn('tinyeda_pressure_seconds_total{resource="io"} 1.5', lines)


if __name__ == "__main__":
    unittest.main()
