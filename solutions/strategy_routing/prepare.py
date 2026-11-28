"""Pin public examples and Python program pairs for the strategy-routing slice."""

from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from solutions.stdin_transfer import prepare as source  # noqa: E402

source.HERE = HERE
source.ROWS = {"pizza": 38, "coins_rows": 40, "subarrays": 53}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in source.ROWS:
        raise SystemExit("usage: prepare.py pizza|coins_rows|subarrays")
    source.prepare(sys.argv[1])
