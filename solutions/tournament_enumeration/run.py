"""Enumerate feasible small tournament scores and check remaining programs."""

from __future__ import annotations

import argparse
import hashlib
from itertools import product
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "baseline"))
sys.path.insert(0, str(ROOT))

from checks import ValidatingRunner, validate_input  # noqa: E402
from core import BaselineError, load_target  # noqa: E402
from solutions.common_cpp_set.run import candidates as common_candidates  # noqa: E402


def score_inputs() -> list[bytes]:
    found = set()
    for k in range(2, 6):
        games = [(i, j) for i in range(k) for j in range(i + 1, k)]
        for outcomes in product(range(3), repeat=len(games)):
            scores = [0] * k
            for (i, j), points in zip(games, outcomes):
                scores[i] += points
                scores[j] += 2 - points
            found.add((k, tuple(sorted(scores, reverse=True))))
    already = set(common_candidates(7))
    return [value for k, scores in sorted(found)
            if (value := (f"{k}\n" + " ".join(map(str, scores)) + "\n").encode()) not in already]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wrong", type=int, choices=[3, 4, 5], required=True)
    parser.add_argument("--max-candidates", type=int, default=500)
    args = parser.parse_args()
    target = load_target(ROOT / "official" / "problems", 7, args.wrong)
    runner = ValidatingRunner(HERE / ".runs" / "cache")
    rows = []
    positives = []
    values = score_inputs()[:args.max_candidates]
    for index, value in enumerate(values, 1):
        validate_input(7, value)
        first = runner.check(target, value)
        row = {
            "candidate": index,
            "sha256": hashlib.sha256(value).hexdigest(),
            "bytes": len(value),
            "verdict": first.verdict,
            "detail": first.detail,
        }
        if first.accepted:
            second = runner.check(target, value)
            row["confirmed"] = (
                second.accepted and second.verdict == first.verdict
                and second.reference.stdout == first.reference.stdout
                and second.wrong.stdout == first.wrong.stdout
            )
            if row["confirmed"]:
                positives.append((value, index))
        rows.append(row)
    output = None
    if positives:
        value, index = min(positives, key=lambda item: (len(item[0]), item[1]))
        output = HERE / "countertests" / f"{target.pair}.in"
        output.parent.mkdir(exist_ok=True)
        output.write_bytes(value)
    record = {
        "schema_version": 1,
        "pair": target.pair,
        "source_hashes": target.source_hashes(),
        "compiler": Path(runner.compiler).name if runner.compiler else None,
        "generator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "seed": None,
        "candidate_count": len(values),
        "candidates": rows,
        "saved_input": output.relative_to(ROOT).as_posix() if output else None,
    }
    log = HERE / "results" / f"local-{target.pair}.json"
    log.parent.mkdir(exist_ok=True)
    log.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"pair": target.pair, "checked": len(rows), "confirmed": len(positives),
                      "saved_input": record["saved_input"], "log": str(log)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (BaselineError, OSError, ValueError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        raise SystemExit(1)
