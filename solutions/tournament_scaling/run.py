"""Construct feasible larger tournaments and check pair 7-5."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import random
import sys
import time


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "baseline"))
sys.path.insert(0, str(ROOT))

from checks import ValidatingRunner, validate_input  # noqa: E402
from core import BaselineError, load_target  # noqa: E402
from solutions.common_cpp_set.run import candidates as common_candidates  # noqa: E402


def tournament(k: int, pattern: str, seed: int) -> tuple[bytes, str]:
    rng = random.Random(seed)
    scores = [0] * k
    games = []
    for i in range(k):
        for j in range(i + 1, k):
            if pattern == "strict":
                points = 2
            elif pattern == "draw":
                points = 1
            elif pattern == "king":
                points = 2 if i == 0 else 1
            elif pattern == "two_groups":
                points = 2 if i < k // 2 <= j else 1
            elif pattern == "cycle":
                points = 1 if (j - i) % 3 == 0 else 2 if (j - i) % 3 == 1 else 0
            elif pattern == "random_no_draw":
                points = 2 * rng.randrange(2)
            else:
                draw_probability = float(pattern.split(":", 1)[1])
                points = 1 if rng.random() < draw_probability else 2 * rng.randrange(2)
            scores[i] += points
            scores[j] += 2 - points
            games.append(str(points))
    scores.sort(reverse=True)
    data = (f"{k}\n" + " ".join(map(str, scores)) + "\n").encode()
    return data, "".join(games)


def greedy_fails(data: bytes) -> bool:
    values = list(map(int, data.split()))
    k, wanted = values[0], values[1:]
    remaining = wanted.copy()
    actual = [0] * k
    used = [False] * k
    for _ in range(k):
        smallest = min(remaining[i] for i in range(k) if not used[i])
        chosen = max(i for i in range(k) if not used[i] and remaining[i] == smallest)
        used[chosen] = True
        for i in range(k - 1, -1, -1):
            if not used[i]:
                if remaining[chosen] > 0:
                    actual[chosen] += 1
                    actual[i] += 1
                    remaining[chosen] -= 1
                    remaining[i] -= 1
                else:
                    actual[i] += 2
                    remaining[i] -= 2
    return actual != wanted


def recipes(seed: int):
    sizes = [6, 7, 8, 10, 16, 32, 64, 100]
    fixed = ["strict", "draw", "king", "two_groups", "cycle"]
    random_patterns = ["random_no_draw", "random:0.1", "random:0.3", "random:0.6", "random:0.9"]
    for k in sizes:
        for pattern in fixed:
            yield k, pattern, seed
        for pattern in random_patterns:
            for sample in range(100):
                yield k, pattern, seed + sample


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=20261128)
    parser.add_argument("--max-candidates", type=int, default=5000)
    parser.add_argument("--max-live-checks", type=int, default=30)
    args = parser.parse_args()

    target = load_target(ROOT / "official" / "problems", 7, 5)
    runner = ValidatingRunner(HERE / ".runs" / "cache")
    excluded = set(common_candidates(7))
    seen = set(excluded)
    checked = []
    simulated_failures = 0
    generated = 0
    positive = None
    started = time.perf_counter()

    for k, pattern, sample_seed in recipes(args.seed):
        if generated >= args.max_candidates or len(checked) >= args.max_live_checks:
            break
        data, witness = tournament(k, pattern, sample_seed)
        if data in seen:
            continue
        seen.add(data)
        generated += 1
        validate_input(7, data)
        predicted = greedy_fails(data)
        simulated_failures += predicted
        if not predicted and generated % 100 != 0:
            continue
        first = runner.check(target, data)
        row = {
            "k": k, "pattern": pattern, "seed": sample_seed,
            "sha256": hashlib.sha256(data).hexdigest(),
            "predicted_failure": predicted, "verdict": first.verdict,
            "reference_status": first.reference.status,
            "wrong_status": first.wrong.status if first.wrong else None,
        }
        if first.accepted:
            second = runner.check(target, data)
            row["confirmed"] = (second.accepted and second.verdict == first.verdict
                                and second.reference.stdout == first.reference.stdout
                                and second.wrong.stdout == first.wrong.stdout)
            if row["confirmed"]:
                positive = (data, witness, row)
        checked.append(row)
        if positive:
            break

    saved_input = None
    if positive:
        data, witness, row = positive
        path = HERE / "countertests" / "7-5.in"
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(data)
        saved_input = path.relative_to(ROOT).as_posix()
    record = {
        "schema_version": 1,
        "pair": target.pair,
        "source_hashes": target.source_hashes(),
        "generator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "seed": args.seed,
        "limits": {"max_candidates": args.max_candidates, "max_live_checks": args.max_live_checks},
        "unique_generated": generated,
        "simulated_failures": simulated_failures,
        "live_checks": checked,
        "saved_input": saved_input,
        "witness": ({"k": row["k"], "pattern": row["pattern"], "seed": row["seed"],
                     "games": witness} if positive else None),
        "elapsed_seconds": round(time.perf_counter() - started, 3),
    }
    log = HERE / "results" / "local-7-5.json"
    log.parent.mkdir(exist_ok=True)
    log.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"generated": generated, "simulated_failures": simulated_failures,
                      "live_checks": len(checked), "saved_input": saved_input,
                      "seconds": record["elapsed_seconds"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (BaselineError, OSError, ValueError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        raise SystemExit(1)
