"""Verify replayed inputs before submission."""

from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "baseline"))

from checks import ValidatingRunner  # noqa: E402
from core import BaselineError, load_target  # noqa: E402


def main() -> int:
    paths = sorted((HERE / "countertests").glob("*.in"))
    if not paths:
        print("Тестовые входы не найдены", file=sys.stderr)
        return 1
    runner = ValidatingRunner(HERE / ".runs" / "cache")
    for path in paths:
        problem, wrong = map(int, path.stem.split("-", 1))
        target = load_target(ROOT / "official" / "problems", problem, wrong)
        data = path.read_bytes()
        first = runner.check(target, data)
        second = runner.check(target, data)
        if not first.accepted or not second.accepted or first.verdict != second.verdict:
            raise BaselineError(f"{path.name}: {first.verdict} / {second.verdict}")
        if first.reference.stdout != second.reference.stdout or first.wrong.stdout != second.wrong.stdout:
            raise BaselineError(f"{path.name}: нестабильный результат")
        print(f"{path.name}: {first.verdict}, повтор подтверждён")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (BaselineError, OSError, ValueError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        raise SystemExit(1)
