"""Pin public CodeContests pairs for the trace-feedback comparison."""

from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from solutions.stdin_transfer import prepare as source  # noqa: E402

source.HERE = HERE
source.ROWS = {"mocha_math": 60, "dislike_threes": 66, "opposite": 67}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in source.ROWS:
        raise SystemExit("usage: prepare.py mocha_math|dislike_threes|opposite")
    source.prepare(sys.argv[1])
