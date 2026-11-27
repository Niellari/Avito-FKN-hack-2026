#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import sys

from core import BaselineError, load_target


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from baseline.checks import ValidatingRunner  # noqa: E402

PROBLEMS = ROOT / "official" / "problems"
COUNTERTESTS = HERE / "countertests"


def main() -> int:
    tests = sorted(COUNTERTESTS.glob("*.in"))
    if not tests:
        print(f"Тестовые входы не найдены: {COUNTERTESTS}", file=sys.stderr)
        return 1
    runner = ValidatingRunner(HERE / ".runs" / "cache")
    for path in tests:
        try:
            problem, wrong = (int(part) for part in path.stem.split("-", 1))
            target = load_target(PROBLEMS, problem, wrong)
            value = path.read_bytes()
            check = runner.check(target, value)
            repeat = runner.check(target, value)
        except (BaselineError, ValueError) as error:
            print(f"{path.name}: ERROR {error}", file=sys.stderr)
            return 1
        if not check.accepted or not repeat.accepted or check.verdict != repeat.verdict:
            print(f"{path.name}: FAIL {check.verdict} / {repeat.verdict} — {check.detail}", file=sys.stderr)
            return 1
        if check.reference.stdout != repeat.reference.stdout or check.wrong.stdout != repeat.wrong.stdout:
            print(f"{path.name}: нестабильный результат", file=sys.stderr)
            return 1
        print(f"{path.name}: {check.verdict} — {check.detail}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

