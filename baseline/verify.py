"""Recheck saved baseline inputs against the documented contract and both programs."""

from pathlib import Path
import sys

from checks import ValidatingRunner
from core import BaselineError, load_target


ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
EXPECTED = {
    "1-1": (b"3 1", b"2 1"),
    "4-1": (b"2", b"1"),
    "4-3": (b"1", b"2"),
    "5-1": (b"1440", b"0"),
    "5-2": (b"1", b"10"),
    "5-3": (b"1410", b"0"),
}


def main() -> int:
    tests = sorted((HERE / "countertests").glob("*.in"))
    if not tests:
        print("Тестовые входы не найдены", file=sys.stderr)
        return 1
    runner = ValidatingRunner(HERE / ".runs" / "cache")
    for path in tests:
        try:
            problem, wrong = (int(part) for part in path.stem.split("-", 1))
            target = load_target(ROOT / "official" / "problems", problem, wrong)
            value = path.read_bytes()
            first = runner.check(target, value)
            second = runner.check(target, value)
        except (BaselineError, ValueError, OSError) as error:
            print(f"{path.name}: ошибка проверки: {error}", file=sys.stderr)
            return 1
        if not first.accepted or first.verdict != second.verdict or not second.accepted:
            print(f"{path.name}: {first.verdict} / {second.verdict}: {first.detail}", file=sys.stderr)
            return 1
        if first.reference.stdout != second.reference.stdout or first.wrong.stdout != second.wrong.stdout:
            print(f"{path.name}: нестабильный результат", file=sys.stderr)
            return 1
        if path.stem in EXPECTED:
            expected = EXPECTED[path.stem]
            if (first.reference.stdout.strip(), first.wrong.stdout.strip()) != expected:
                print(f"{path.name}: результат изменился", file=sys.stderr)
                return 1
        print(f"{path.name}: допустимый вход, {first.verdict}, повтор подтверждён")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
