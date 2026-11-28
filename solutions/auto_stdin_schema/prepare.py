"""Pin new CodeContests examples and program pairs using the earlier public-only rule."""

from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from solutions.stdin_transfer import prepare as source  # noqa: E402

source.HERE = HERE
source.ROWS = {"digits": 24, "penalty": 26, "cherry": 33}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in source.ROWS:
        raise SystemExit("usage: prepare.py digits|penalty|cherry")
    source.prepare(sys.argv[1])
