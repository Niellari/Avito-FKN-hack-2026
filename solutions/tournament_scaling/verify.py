"""Verify the saved input for pair 7-5."""

from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "baseline"))

from checks import ValidatingRunner  # noqa: E402
from core import load_target  # noqa: E402


def main() -> int:
    data = (HERE / "countertests" / "7-5.in").read_bytes()
    target = load_target(ROOT / "official" / "problems", 7, 5)
    runner = ValidatingRunner(HERE / ".runs" / "cache")
    first, second = (runner.check(target, data) for _ in range(2))
    if not (first.accepted and second.accepted and first.verdict == second.verdict
            and first.reference.stdout == second.reference.stdout
            and first.wrong.stdout == second.wrong.stdout):
        print("7-5: расхождение не подтвердилось", file=sys.stderr)
        return 1
    print(f"7-5: {first.verdict}, повтор подтверждён")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
