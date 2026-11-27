#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import sys

from core import BaselineError, ProgramRunner, load_target


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PROBLEMS = ROOT / "official" / "problems"
COUNTERTESTS = HERE / "countertests"


def main() -> int:
    tests = sorted(COUNTERTESTS.glob("*.in"))
    if not tests:
        print(f"Тестовые входы не найдены: {COUNTERTESTS}", file=sys.stderr)
        return 1
    runner = ProgramRunner(HERE / ".runs" / "cache")
    for path in tests:
        try:
            problem, wrong = (int(part) for part in path.stem.split("-", 1))
            target = load_target(PROBLEMS, problem, wrong)
            check = runner.check(target, path.read_bytes())
        except (BaselineError, ValueError) as error:
            print(f"{path.name}: ERROR {error}", file=sys.stderr)
            return 1
        if not check.accepted:
            print(f"{path.name}: FAIL {check.verdict} — {check.detail}", file=sys.stderr)
            return 1
        print(f"{path.name}: {check.verdict} — {check.detail}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

