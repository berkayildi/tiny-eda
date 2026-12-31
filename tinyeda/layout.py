"""Check the metrics of a layout. Usage: layout.py <metrics.json>"""

import json
import sys
from pathlib import Path

LIMITS = {
    "route_violations": lambda v: v == 0,
    "antenna_violations": lambda v: v == 0,
    "setup_slack_ns": lambda v: v >= 0,
    "hold_slack_ns": lambda v: v >= 0,
}


def problems(metrics):
    """Return a line for each limit that the layout breaks."""
    broken = [name for name, ok in LIMITS.items() if name not in metrics or not ok(metrics[name])]
    return [f"{name} is {metrics.get(name)}" for name in broken]


if __name__ == "__main__":
    data = json.loads(Path(sys.argv[1]).read_text())
    print("\n".join(f"{k}: {v}" for k, v in data.items()))
    found = problems(data)
    print("\n".join(f"FAILED: {p}" for p in found))
    sys.exit(int(bool(found)))
