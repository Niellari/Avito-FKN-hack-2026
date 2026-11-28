"""Verify saved card inputs with the independent small-cost oracle."""

from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "baseline"))
sys.path.insert(0, str(ROOT))

from checks import ValidatingRunner  # noqa: E402
from core import BaselineError, load_target  # noqa: E402
from solutions.card_boundaries.run import exact_cost  # noqa: E402


def main() -> int:
    paths = sorted((HERE / "countertests").glob("*.in"))
    if not paths:
        print("Тестовые входы не найдены", file=sys.stderr)
        return 1
    runner = ValidatingRunner(HERE / ".runs" / "cache")
    for path in paths:
        problem, wrong = map(int, path.stem.split("-", 1))
        data = path.read_bytes()
        values = list(map(int, data.split()))
        expected = str(exact_cost(values[0], values[1:])).encode()
        target = load_target(ROOT / "official" / "problems", problem, wrong)
        first = runner.check(target, data)
        second = runner.check(target, data)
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
