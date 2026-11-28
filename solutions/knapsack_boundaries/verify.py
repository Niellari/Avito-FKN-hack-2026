"""Verify saved knapsack inputs and exact values."""

from itertools import combinations
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "baseline"))

from checks import ValidatingRunner  # noqa: E402
from core import BaselineError, load_target  # noqa: E402


def brute_value(capacity: int, masses: list[int], values: list[int]) -> int:
    return max(sum(values[i] for i in subset)
               for size in range(len(masses) + 1)
               for subset in combinations(range(len(masses)), size)
               if sum(masses[i] for i in subset) <= capacity)


def main() -> int:
    paths = sorted((HERE / "countertests").glob("*.in"))
    if not paths:
        print("Тестовые входы не найдены", file=sys.stderr)
        return 1
    runner = ValidatingRunner(HERE / ".runs" / "cache")
    for path in paths:
        values = list(map(int, path.read_bytes().split()))
        n, capacity = values[:2]
        expected = str(brute_value(capacity, values[2:2+n], values[2+n:])).encode()
        problem, wrong = map(int, path.stem.split("-", 1))
        target = load_target(ROOT / "official" / "problems", problem, wrong)
        first = runner.check(target, path.read_bytes())
        second = runner.check(target, path.read_bytes())
        if (not first.accepted or not second.accepted or first.verdict != second.verdict
                or first.reference.stdout.strip() != expected
                or first.reference.stdout != second.reference.stdout
                or first.wrong.stdout != second.wrong.stdout):
            raise BaselineError(f"{path.name}: {first.verdict} / {second.verdict}, оптимум {expected!r}")
        print(f"{path.name}: допустимый вход, {first.verdict}, повтор подтверждён")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (BaselineError, OSError, ValueError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        raise SystemExit(1)
