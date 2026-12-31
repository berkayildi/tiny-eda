"""Serve Slurm and node metrics for Prometheus. Usage: exporter.py cluster|node [port]"""

import json
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CGROUP = Path("/sys/fs/cgroup")
JOB_STATES = (
    "PENDING", "RUNNING", "COMPLETING", "COMPLETED", "FAILED", "TIMEOUT", "OUT_OF_MEMORY", "NODE_FAIL", "CANCELLED",
)
DOWN_STATES = {"DOWN", "DRAIN", "FAIL", "NOT_RESPONDING", "UNKNOWN"}


def slurm(command):
    """Run a Slurm command and return its JSON output."""
    out = subprocess.run([*command, "--json"], capture_output=True, text=True, timeout=10, check=True)
    return json.loads(out.stdout)


def number(value):
    """Slurm wraps some numbers in an object."""
    return value.get("number", 0) if isinstance(value, dict) else value


def sample(name, value, **labels):
    text = ",".join(f'{k}="{v}"' for k, v in labels.items())
    return f"{name}{{{text}}} {value}" if text else f"{name} {value}"


def cluster_metrics(jobs, nodes, now):
    """Queue and node state, as the controller sees it."""
    counts = dict.fromkeys(JOB_STATES, 0)
    oldest = 0
    for job in jobs:
        state = job["job_state"][0]
        # A pending array is one record that stands for many tasks
        tasks = pending_tasks(job["array_task_string"]) if state == "PENDING" else 1
        counts[state] = counts.get(state, 0) + tasks
        if state == "PENDING":
            oldest = max(oldest, now - number(job["submit_time"]))
    lines = [sample("tinyeda_jobs", n, state=state.lower()) for state, n in counts.items()]
    lines.append(sample("tinyeda_oldest_pending_seconds", max(0, round(oldest))))
    for node in nodes:
        name = node["name"]
        up = int(not DOWN_STATES & set(node["state"]))
        lines += [
            sample("tinyeda_node_up", up, node=name),
            sample("tinyeda_node_cpus", node["cpus"], node=name),
            sample("tinyeda_node_cpus_allocated", node["alloc_cpus"], node=name),
            sample("tinyeda_node_memory_bytes", node["real_memory"] * 2**20, node=name),
            sample("tinyeda_node_memory_allocated_bytes", node["alloc_memory"] * 2**20, node=name),
        ]
    return lines


def pending_tasks(task_string):
    """Count the tasks in an array range such as 3,7-20%4."""
    total = 0
    for part in task_string.split("%")[0].split(","):
        first, _, last = part.partition("-")
        if first.isdigit():
            total += int(last) - int(first) + 1 if last.isdigit() else 1
    return max(1, total)


def node_metrics(root=CGROUP):
    """CPU, memory and pressure of this node, from its cgroup."""
    lines = []
    cpu = dict(line.split() for line in (root / "cpu.stat").read_text().splitlines())
    lines.append(sample("tinyeda_cpu_seconds_total", int(cpu["usage_usec"]) / 1e6))
    lines.append(sample("tinyeda_cpu_throttled_seconds_total", int(cpu.get("throttled_usec", 0)) / 1e6))
    memory = dict(line.split() for line in (root / "memory.stat").read_text().splitlines())
    lines.append(sample("tinyeda_memory_anon_bytes", memory["anon"]))
    lines.append(sample("tinyeda_memory_file_bytes", memory["file"]))
    events = dict(line.split() for line in (root / "memory.events").read_text().splitlines())
    lines.append(sample("tinyeda_oom_kills_total", events["oom_kill"]))
    for resource in ("cpu", "memory", "io"):
        path = root / f"{resource}.pressure"
        if path.exists():
            some = path.read_text().splitlines()[0].split("total=")[1]
            lines.append(sample("tinyeda_pressure_seconds_total", int(some) / 1e6, resource=resource))
    return lines


def collect(mode):
    if mode == "node":
        return node_metrics()
    jobs = slurm(["squeue", "--states=all"])["jobs"]
    nodes = slurm(["scontrol", "show", "nodes"])["nodes"]
    return cluster_metrics(jobs, nodes, time.time())


def main():
    mode = sys.argv[1]
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 9100

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            try:
                body, status = "\n".join(collect(mode)) + "\n", 200
            except (OSError, subprocess.SubprocessError, ValueError, KeyError) as error:
                body, status = f"{type(error).__name__}: {error}\n", 500
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; version=0.0.4")
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *args):
            pass

    ThreadingHTTPServer(("", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
