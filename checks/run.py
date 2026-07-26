#!/usr/bin/env python3
"""Run every check in this directory.

Each check is a `check_*.py` file next to this one. A check passes by exiting 0
and fails by exiting non-zero with a readable message on stderr. Checks must run
without the user present and must never touch the real `data/` directory unless
they are explicitly read-only.

Usage:
    python3 checks/run.py            # run all
    python3 checks/run.py planner    # run only checks whose name contains "planner"
"""

import subprocess
import sys
from pathlib import Path

CHECKS_DIR = Path(__file__).resolve().parent


def main() -> int:
    pattern = sys.argv[1] if len(sys.argv) > 1 else ""
    checks = sorted(p for p in CHECKS_DIR.glob("check_*.py") if pattern in p.name)

    if not checks:
        where = f" matching {pattern!r}" if pattern else ""
        print(f"No checks{where} in {CHECKS_DIR}.", file=sys.stderr)
        return 1

    failed = []
    for check in checks:
        print(f"── {check.name}")
        result = subprocess.run([sys.executable, str(check)])
        if result.returncode != 0:
            failed.append(check.name)

    print()
    if failed:
        print(f"FAILED ({len(failed)}/{len(checks)}): {', '.join(failed)}", file=sys.stderr)
        return 1
    print(f"All {len(checks)} checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
