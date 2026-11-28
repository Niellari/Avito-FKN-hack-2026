"""Verify saved task-10 inputs and repeated answer divergences."""

from __future__ import annotations

from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from solutions.polygon_constructions.run import PolygonRunner, check, load_target  # noqa: E402


def main() -> int:
    paths = sorted((HERE / "countertests").glob("10-*.in"))
    if not paths:
        print("Тестовые входы не найдены", file=sys.stderr)
        return 1
    runner = PolygonRunner(HERE / ".runs" / "cache")
    for path in paths:
        try:
            wrong_id = int(path.stem.split("-")[1])
            target = load_target(ROOT / "official" / "problems", 10, wrong_id)
            row = check(path.read_bytes(), target.reference, target.wrong, runner)
        except (OSError, ValueError) as error:
            print(f"{path.name}: ошибка {error}", file=sys.stderr)
            return 1
        if not row.get("confirmed_answer_divergence"):
            print(f"{path.name}: расхождение не подтверждено", file=sys.stderr)
            return 1
        print(f"{path.name}: допустимый вход, геометрия проверена, расхождение повторено")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
