"""Verify saved tournament inputs with the semantic checker."""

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
        try:
            problem, wrong = (int(part) for part in path.stem.split("-", 1))
            target = load_target(ROOT / "official" / "problems", problem, wrong)
            value = path.read_bytes()
            first = runner.check(target, value)
            second = runner.check(target, value)
        except (BaselineError, OSError, ValueError) as error:
            print(f"{path.name}: {error}", file=sys.stderr)
            return 1
        if not first.accepted or not second.accepted or first.verdict != second.verdict:
            print(f"{path.name}: расхождение не подтверждено", file=sys.stderr)
            return 1
        print(f"{path.name}: {first.verdict}, повтор подтверждён")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
