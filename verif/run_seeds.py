"""Run a range of random programs on a simulator and compare each one with the reference model."""

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rv32  # noqa: E402


def run_seed(sim, seed, length, work):
    """Run one seed. Returns its result and its coverage."""
    memory = rv32.Generator(seed, length).memory()
    expected, covered = rv32.execute(memory)
    program, final = work / "program.hex", work / "memory.hex"
    program.write_text("".join(f"{w:08x}\n" for w in memory))
    final.unlink(missing_ok=True)
    run = subprocess.run(
        [sim, str(program), str(final), str(seed)], capture_output=True, text=True, timeout=120
    )
    result = {"seed": seed, "passed": False, "detail": run.stdout.strip()}
    if run.returncode not in (0, 1):
        result["simulator_error"] = True
        result["detail"] = f"the simulator stopped with exit code {run.returncode}"
    if run.returncode == 0:
        actual = [int(line, 16) for line in final.read_text().split()]
        diffs = [i for i, (x, y) in enumerate(zip(expected, actual, strict=True)) if x != y]
        result["passed"] = not diffs
        if diffs:
            i = diffs[0]
            result["detail"] = f"address {4 * i:#x}: expected {expected[i]:08x}, got {actual[i]:08x}"
    return result, covered


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sim", required=True)
    parser.add_argument("--first", type=int, default=1)
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--length", type=int, default=2000)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--expect-failure", action="store_true", help="pass only if a seed fails")
    args = parser.parse_args()

    start = time.monotonic()
    results, covered = [], set()
    with tempfile.TemporaryDirectory() as tmp:
        for seed in range(args.first, args.first + args.count):
            result, points = run_seed(str(Path(args.sim).resolve()), seed, args.length, Path(tmp))
            results.append(result)
            covered |= points
    failed = [r for r in results if not r["passed"]]
    summary = {
        "seconds": round(time.monotonic() - start, 3),
        "results": results,
        "covered": sorted(covered),
    }
    if args.out:
        partial = args.out.with_suffix(".tmp")
        partial.write_text(json.dumps(summary))
        partial.rename(args.out)
    for r in failed[:5]:
        print(f"seed {r['seed']} failed: {r['detail']}")
    print(f"{len(results) - len(failed)}/{len(results)} seeds passed, "
          f"coverage {len(covered)}/{len(rv32.COVERAGE_POINTS)}, {summary['seconds']} s")
    if args.expect_failure:
        # A broken simulator does not prove that the test finds the bug
        return int(not failed or any("simulator_error" in r for r in failed))
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
