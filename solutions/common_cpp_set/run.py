"""One task-level candidate set against all five C++ programs."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "baseline"))

from checks import InvalidInput, ValidatingRunner, validate_input  # noqa: E402
from core import BaselineError, load_target  # noqa: E402


def graph(n: int, edges: list[tuple[int, int]], s: int, t: int) -> bytes:
    rows = [f"{n} {len(edges)}", *(f"{a} {b}" for a, b in edges), f"{s} {t}"]
    return ("\n".join(rows) + "\n").encode()


def tournament(k: int, pattern: str) -> bytes:
    scores = [0] * k
    for i in range(k):
        for j in range(i + 1, k):
            if pattern == "strict":
                points = 2
            elif pattern == "draw":
                points = 1
            elif pattern == "king":
                points = 2 if i == 0 else 1
            else:
                points = (i + j) % 3
            scores[i] += points
            scores[j] += 2 - points
    scores.sort(reverse=True)
    return (f"{k}\n" + " ".join(map(str, scores)) + "\n").encode()


def candidates(problem: int) -> list[bytes]:
    if problem == 2:
        pairs = [
            (1, 1), (1, 1_000_000_000), (1_000_000_000, 1),
            (1_000_000_000, 1_000_000_000), (1_000_000_000, 999_999_999),
            (999_999_937, 999_999_929), (144, 89), (832_040, 514_229),
            (536_870_912, 1_048_576), (999_999_999, 333_333_333),
            (999_999_998, 2), (123_456_789, 987_654_321),
            (999_999_996, 999_999_990), (999_999_937, 2),
            (999_999_999, 999_999_998), (1_000_000_000, 500_000_000),
        ]
        return [f"{a}\n{b}\n".encode() for a, b in pairs]
    if problem == 7:
        choices = [
            (1, "draw"), (2, "strict"), (2, "draw"),
            (3, "strict"), (3, "draw"), (3, "king"),
            (4, "strict"), (4, "draw"), (4, "king"), (4, "mixed"),
            (5, "strict"), (5, "draw"), (5, "king"),
            (6, "mixed"), (10, "mixed"), (100, "mixed"),
        ]
        return [tournament(*choice) for choice in choices]
    if problem == 8:
        specs = [
            (2, [(1, 2)], 1, 2),
            (2, [(1, 2), (1, 2)], 1, 2),
            (3, [(1, 2), (2, 3)], 1, 3),
            (3, [(1, 2), (2, 3), (1, 3)], 1, 3),
            (4, [(1, 2), (2, 4), (1, 3), (3, 4)], 1, 4),
            (4, [(1, 2), (2, 3), (3, 4), (4, 1)], 1, 3),
            (4, [(1, 2), (1, 3), (1, 4), (2, 3), (2, 4), (3, 4)], 1, 4),
            (5, [(1, 2), (1, 3), (1, 4), (1, 5)], 2, 3),
            (5, [(1, 2), (2, 3), (3, 4), (4, 5), (1, 5)], 2, 4),
            (4, [(1, 2), (1, 2), (2, 3), (3, 4)], 1, 4),
            (4, [(1, 2), (2, 3), (3, 4), (1, 4), (1, 4)], 1, 4),
            (5, [(1, 2), (2, 3), (3, 4), (4, 5), (2, 5)], 1, 5),
            (5, [(1, 2), (1, 3), (2, 4), (3, 4), (4, 5)], 2, 5),
            (6, [(1, 2), (2, 3), (3, 4), (4, 5), (5, 6), (1, 6)], 3, 6),
            (6, [(1, 2), (1, 3), (2, 4), (3, 4), (4, 5), (4, 6)], 5, 6),
            (5, [(1, 2), (2, 3), (3, 4), (4, 5), (1, 3), (2, 4), (3, 5)], 1, 5),
        ]
        return [graph(*spec) for spec in specs]
    raise ValueError("Поддерживаются задачи 2, 7 и 8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--problem", type=int, choices=[2, 7, 8], required=True)
    parser.add_argument("--wrong", type=int, choices=range(1, 6), required=True)
    args = parser.parse_args()
    target = load_target(ROOT / "official" / "problems", args.problem, args.wrong)
    runner = ValidatingRunner(HERE / ".runs" / "cache")
    rows = []
    positive = []
    for index, value in enumerate(candidates(args.problem), 1):
        try:
            validate_input(args.problem, value)
        except InvalidInput as error:
            raise BaselineError(f"Кандидат {index} недопустим: {error}") from error
        first = runner.check(target, value)
        row = {
            "candidate": index,
            "sha256": hashlib.sha256(value).hexdigest(),
            "bytes": len(value),
            "verdict": first.verdict,
            "detail": first.detail,
            "reference_status": first.reference.status,
            "wrong_status": first.wrong.status if first.wrong else None,
        }
        if first.accepted:
            second = runner.check(target, value)
            row["confirmed"] = (
                second.accepted and second.verdict == first.verdict
                and second.reference.stdout == first.reference.stdout
                and second.wrong.stdout == first.wrong.stdout
            )
            if row["confirmed"]:
                positive.append((value, index, first.verdict))
        rows.append(row)
    output = None
    if positive:
        value, index, verdict = min(positive, key=lambda item: (len(item[0]), item[1]))
        directory = HERE / "countertests"
        directory.mkdir(exist_ok=True)
        output = directory / f"{target.pair}.in"
        if output.exists() and output.read_bytes() != value:
            raise BaselineError(f"Существующий вход отличается: {output}")
        output.write_bytes(value)
    record = {
        "schema_version": 1,
        "pair": target.pair,
        "source_hashes": target.source_hashes(),
        "compiler": Path(runner.compiler).name if runner.compiler else None,
        "candidate_set_sha256": hashlib.sha256(b"".join(candidates(args.problem))).hexdigest(),
        "seed": None,
        "candidates": rows,
        "saved_input": output.relative_to(ROOT).as_posix() if output else None,
    }
    log = HERE / "results" / f"local-{target.pair}.json"
    log.parent.mkdir(exist_ok=True)
    log.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"pair": target.pair, "checked": len(rows), "confirmed": len(positive),
                      "saved_input": record["saved_input"], "log": str(log)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (BaselineError, OSError, ValueError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        raise SystemExit(1)
