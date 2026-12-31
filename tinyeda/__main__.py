"""Command line. Example: python3 -m tinyeda regress --seeds 600"""

import argparse
import json
import math
import shlex
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from tinyeda import layout, report, slurm

WORKSPACE = Path(__file__).resolve().parent.parent
RUNS = Path("/shared/runs")
sys.path.insert(0, str(WORKSPACE / "verif"))
import rv32  # noqa: E402


def bazel(*args, capture=False):
    """Run Bazel with the shared cache of the cluster."""
    out = subprocess.run(
        ["bazel", "--quiet", *args], cwd=WORKSPACE, check=True, text=True, stdout=subprocess.PIPE if capture else None
    )
    return out.stdout


def new_run(kind):
    path = RUNS / f"{kind}-{datetime.now():%Y%m%d-%H%M%S-%f}"
    path.mkdir(parents=True)
    return path


def regress(args):
    """Split random programs across the cluster and merge the results."""
    target = f"//designs/picorv32:{args.bug + '_' if args.bug else ''}sim"
    bazel("build", "--config=cluster", target)
    built = bazel("cquery", "--config=cluster", "--output=files", target, capture=True).split()[0]
    root = bazel("info", "execution_root", capture=True).strip()

    run = new_run("regress")
    (run / "results").mkdir()
    (run / "logs").mkdir()
    sim = run / "sim"
    shutil.copy(Path(root) / built, sim)
    # The tasks use a copy, so an edit during the run does not change them
    for name in ("run_seeds.py", "rv32.py"):
        shutil.copy(WORKSPACE / "verif" / name, run)

    tasks = min(args.tasks, args.seeds)
    batch = math.ceil(args.seeds / tasks)
    tasks = math.ceil(args.seeds / batch)
    script = f"""#!/bin/bash
export PATH=/opt/eda/bin:$PATH PYTHONDONTWRITEBYTECODE=1
first=$(({args.first} + SLURM_ARRAY_TASK_ID * {batch}))
left=$(({args.first} + {args.seeds} - first))
count=$((left < {batch} ? left : {batch}))
# A failed seed is a result, not a failed task
python3 {run}/run_seeds.py --sim {sim} --first $first --count $count --length {args.length} \\
    --out {run}/results/$SLURM_ARRAY_TASK_ID.json
[ -f {run}/results/$SLURM_ARRAY_TASK_ID.json ]
"""
    start = time.monotonic()
    job = slurm.submit(script, name="regress", log=f"{run}/logs/%a.txt", array=tasks, memory_mb=args.memory)
    print(f"job {job}: {args.seeds} seeds in {tasks} tasks, results in {run}", flush=True)
    try:
        slurm.wait(job)
    except KeyboardInterrupt:
        slurm.cancel(job)
        raise
    wall = time.monotonic() - start

    summary = report.merge(run, tasks, slurm.failed_tasks(job), rv32.COVERAGE_POINTS)
    summary |= {
        "run": run.name,
        "target": target,
        "tasks": tasks,
        "wall_seconds": round(wall, 1),
        "seeds_per_second": round(summary["seeds"] / wall, 1),
    }
    repeat = f"python3 {run}/run_seeds.py --sim {sim} --length {args.length} --first {{seed}} --count 1"
    (run / "report.json").write_text(json.dumps(summary, indent=2))
    (run / "report.md").write_text(report.markdown(summary, repeat))
    print((run / "report.md").read_text())
    return int(not report.passed(summary))


def job_name(target):
    """Make a file name from a full label, so that equal last parts do not clash."""
    return target.lstrip("/").replace("/", ".").replace(":", ".")


def flow(args):
    """Build Bazel targets in one job for each target, with the shared cache."""
    jobs = {}
    try:
        return build(args, new_run("flow"), jobs)
    except BaseException:
        slurm.cancel(*jobs.values())
        raise


def build(args, run, jobs):
    """Submit the jobs, add their IDs to `jobs`, then wait for them."""
    targets = {job_name(target): target for target in args.targets}
    if len(targets) < len(set(args.targets)):
        raise SystemExit("two targets have the same job name")
    for name, target in targets.items():
        cached = "" if args.cache else "--noremote_accept_cached"
        script = f"""#!/bin/bash
set -euo pipefail
export PATH=/opt/eda/bin:$PATH
root=/var/tmp/bazel-$SLURM_JOB_ID
bazel="bazel --output_user_root=$root --host_jvm_args=-Xmx384m"
trap 'cd /workspace && $bazel shutdown; chmod -R u+w $root; rm -rf $root' EXIT
cd /workspace
start=$(date +%s.%N)
$bazel build --config=cluster {cached} --curses=no --show_progress_rate_limit=20 {shlex.quote(target)}
end=$(date +%s.%N)
# Slurm can start this job again after a node failure
mkdir -p {run}/{name}
execroot=$($bazel info execution_root)
$bazel cquery --config=cluster --output=files {shlex.quote(target)} | while read -r f; do
    cp -f "$execroot/$f" {run}/{name}/
done
echo "$end - $start" | awk '{{printf "%.1f\\n", $1 - $3}}' > {run}/{name}/seconds.txt
"""
        jobs[name] = slurm.submit(
            script, name=name, log=f"{run}/{name}.log", cpus=args.cpus, memory_mb=args.memory
        )
        print(f"job {jobs[name]}: {target}, log {run}/{name}.log", flush=True)
    ok = True
    for name, job in jobs.items():
        slurm.wait(job)
        done = run / name / "seconds.txt"
        if not done.exists():
            ok = False
            print(f"{name}: FAILED {slurm.failed_tasks(job).get(0, '')}, see {run}/{name}.log")
            continue
        print(f"{name}: built in {done.read_text().strip()} s, files in {run / name}")
        for path in sorted((run / name).glob("*_metrics.json")):
            metrics = json.loads(path.read_text())
            print("\n".join(f"  {k}: {v}" for k, v in metrics.items()))
            for problem in layout.problems(metrics):
                ok = False
                print(f"{name}: FAILED, {problem}")
    return int(not ok)


def parse(argv=None):
    parser = argparse.ArgumentParser(prog="tinyeda", description=__doc__)
    commands = parser.add_subparsers(required=True)
    p = commands.add_parser("regress", help="run random programs against the reference model")
    p.add_argument("--seeds", type=int, default=600)
    p.add_argument("--first", type=int, default=1)
    p.add_argument("--tasks", type=int, default=12, help="number of Slurm tasks that share the seeds")
    p.add_argument("--length", type=int, default=2000, help="instructions for each program")
    p.add_argument("--memory", type=int, default=400, help="MB for each task")
    p.add_argument("--bug", help="name of a known bug, to check that the regression finds it")
    p.set_defaults(run=regress)
    p = commands.add_parser("flow", help="build targets on the cluster, e.g. //designs/picorv32:pnr")
    p.add_argument("targets", nargs="+")
    p.add_argument("--cpus", type=int, default=4)
    p.add_argument("--memory", type=int, default=2700, help="MB for each job")
    p.add_argument("--no-cache", dest="cache", action="store_false", help="ignore the results in the shared cache")
    p.set_defaults(run=flow)
    args = parser.parse_args(argv)
    if "seeds" in args and (args.seeds < 1 or args.tasks < 1):
        parser.error("--seeds and --tasks must be 1 or more")
    return args


if __name__ == "__main__":
    arguments = parse()
    sys.exit(arguments.run(arguments))
