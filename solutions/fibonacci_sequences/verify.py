"""Independently verify saved Fibonacci membership inputs."""

from math import isqrt
from pathlib import Path
import sys


sys.set_int_max_str_digits(5001)
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "baseline"))

from checks import ValidatingRunner  # noqa: E402
from core import BaselineError, load_target  # noqa: E402


def is_fibonacci(value: int) -> bool:
    if value <= 0:
        return False
    for square in (5 * value * value - 4, 5 * value * value + 4):
        if isqrt(square) ** 2 == square:
            return True
    return False


def main() -> int:
    paths = sorted((HERE / "countertests").glob("*.in"))
    if not paths:
        print("Тестовые входы не найдены", file=sys.stderr)
        return 1
    runner = ValidatingRunner(HERE / ".runs" / "cache")
    for path in paths:
        lines = path.read_bytes().splitlines()
        assert len(lines) == int(lines[0]) + 1
        expected = b"\n".join(b"Yes" if is_fibonacci(int(line)) else b"No"
                              for line in lines[1:])
        problem, wrong = map(int, path.stem.split("-", 1))
        target = load_target(ROOT / "official" / "problems", problem, wrong)
        first = runner.check(target, path.read_bytes())
        second = runner.check(target, path.read_bytes())
        if (not first.accepted or not second.accepted or first.verdict != second.verdict
                or b"\n".join(first.reference.stdout.splitlines()) != expected
                or first.reference.stdout != second.reference.stdout
                or first.wrong.stdout != second.wrong.stdout):
            raise BaselineError(f"{path.name}: нет устойчивого подтверждения")
        print(f"{path.name}: допустимый вход, {first.verdict}, повтор подтверждён")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (BaselineError, OSError, ValueError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        raise SystemExit(1)
