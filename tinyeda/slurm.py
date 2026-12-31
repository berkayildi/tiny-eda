"""Submit Slurm jobs and wait for them."""

import re
import subprocess
import time


def submit(script, *, name, log, cpus=1, memory_mb=400, array=None, minutes=60):
    """Submit a shell script. Returns the job ID."""
    command = [
        "sbatch", "--parsable", f"--job-name={name}", f"--output={log}",
        f"--cpus-per-task={cpus}", f"--mem={memory_mb}", f"--time={minutes}",
    ]
    if array:
        command.append(f"--array=0-{array - 1}")
    out = subprocess.run(command, input=script, capture_output=True, text=True, check=False)
    if out.returncode:
        raise RuntimeError(out.stderr.strip())
    return out.stdout.strip().split(";")[0]


def active(job):
    """Tell if any task of the job is still in the queue."""
    out = subprocess.run(
        ["squeue", "--noheader", f"--jobs={job}", "--format=%i"], capture_output=True, text=True, check=False
    )
    if out.returncode and "Invalid job id" not in out.stderr:
        raise RuntimeError(out.stderr.strip())
    return bool(out.stdout.strip())


def failed_tasks(job):
    """Return the state of each task that did not complete."""
    out = subprocess.run(
        ["scontrol", "--oneliner", "show", "job", str(job)], capture_output=True, text=True, check=False
    )
    states = {}
    for line in out.stdout.splitlines():
        state = re.search(r"JobState=(\S+)", line)
        task = re.search(r"ArrayTaskId=(\d+)", line)
        if state and state[1] != "COMPLETED":
            states[int(task[1]) if task else 0] = state[1]
    return states


def cancel(*jobs):
    if jobs:
        subprocess.run(["scancel", *map(str, jobs)], check=False)


def wait(job, poll=0.5, patience=120):
    """Wait until the job leaves the queue. The controller can be away for `patience` seconds."""
    answered = time.monotonic()
    while True:
        try:
            if not active(job):
                return
            answered = time.monotonic()
        except RuntimeError:
            if time.monotonic() - answered > patience:
                raise
        time.sleep(poll)
