"""Merge the results of a regression into one report."""

import json


def merge(run_dir, tasks, states, points):
    """Read the result file of each task. A task without a file is an error."""
    results, covered, missing, busy = [], set(), {}, 0.0
    for task in range(tasks):
        path = run_dir / "results" / f"{task}.json"
        if not path.exists():
            missing[task] = states.get(task, "NO_RESULT")
            continue
        data = json.loads(path.read_text())
        results += data["results"]
        covered |= set(data["covered"])
        busy += data["seconds"]
    failed = [r for r in results if not r["passed"]]
    return {
        "seeds": len(results),
        "failed": failed,
        "lost_tasks": missing,
        "covered": len(covered & set(points)),
        "points": len(points),
        "not_covered": sorted(set(points) - covered),
        "task_seconds": round(busy, 2),
    }


def passed(summary):
    """A regression passes only if every seed ran and passed."""
    return not summary["failed"] and not summary["lost_tasks"] and summary["seeds"] > 0


def markdown(summary, repeat):
    """Write the report that a person reads."""
    lines = [
        f"# Regression {summary['run']}: {'PASS' if passed(summary) else 'FAIL'}",
        "",
        "| Item | Value |",
        "| ---- | ----- |",
        f"| Seeds | {summary['seeds'] - len(summary['failed'])} of {summary['seeds']} passed |",
        f"| Lost tasks | {len(summary['lost_tasks'])} |",
        f"| Coverage | {summary['covered']} of {summary['points']} points |",
        f"| Slurm tasks | {summary['tasks']} |",
        f"| Wall time | {summary['wall_seconds']} s |",
        f"| Work inside the tasks | {summary['task_seconds']} s |",
        f"| Seeds per second | {summary['seeds_per_second']} |",
    ]
    if summary["not_covered"]:
        lines += ["", "Not covered: " + ", ".join(summary["not_covered"])]
    if summary["failed"]:
        lines += ["", "## Failed seeds", ""]
        lines += [f"- Seed {r['seed']}: {r['detail']}" for r in summary["failed"][:10]]
        lines += ["", "Repeat the first one:", "", "```bash", repeat.format(seed=summary["failed"][0]["seed"]), "```"]
    if summary["lost_tasks"]:
        lines += ["", "## Lost tasks", ""]
        lines += [f"- Task {task}: {state}" for task, state in list(summary["lost_tasks"].items())[:10]]
    return "\n".join(lines) + "\n"
