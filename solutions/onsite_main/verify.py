"""Verify every saved onsite input against the independent task checker."""

from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run import OnsiteRunner, target  # noqa: E402


def main() -> None:
    paths = sorted((HERE / "countertests").glob("*.in"))
    if not paths:
        raise SystemExit("нет сохранённых тестовых входов")
    runner = OnsiteRunner(HERE / ".runs" / "cache", timeout_seconds=2.0)
    for path in paths:
        task, wrong = map(int, path.stem.split("-"))
        pair = target(task, wrong)
        checks = [runner.check(pair, path.read_bytes()) for _ in range(2)]
        if not all(check.accepted and check.verdict == checks[0].verdict for check in checks):
            raise SystemExit(f"{pair.pair}: нет повторного подтверждённого расхождения")
        print(f"{pair.pair}: {checks[0].verdict}")


if __name__ == "__main__":
    main()
