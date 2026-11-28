"""Verify the selected cashier schedule before submission."""

from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "baseline"))
sys.path.insert(0, str(ROOT))

from checks import ValidatingRunner  # noqa: E402
from core import BaselineError, load_target  # noqa: E402
from solutions.cashier_boundaries.run import minute_oracle  # noqa: E402


def main() -> int:
    path = HERE / "countertests" / "5-4.in"
    data = path.read_bytes()
    target = load_target(ROOT / "official" / "problems", 5, 4)
    runner = ValidatingRunner(HERE / ".runs" / "cache")
    first = runner.check(target, data)
    second = runner.check(target, data)
    expected = str(minute_oracle(data)).encode()
    if (not first.accepted or not second.accepted or first.verdict != second.verdict
            or first.reference.stdout.strip() != expected
            or first.reference.stdout != second.reference.stdout
            or first.wrong.stdout != second.wrong.stdout):
        raise BaselineError(f"5-4: {first.verdict} / {second.verdict}, независимый ответ {expected!r}")
    print(f"5-4.in: допустимый вход, {first.verdict}, повтор подтверждён")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (BaselineError, OSError, ValueError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        raise SystemExit(1)
