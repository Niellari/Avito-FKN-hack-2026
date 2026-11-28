"""Check capacity transitions and close knapsack optima."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "baseline"))

from checks import ValidatingRunner, validate_input  # noqa: E402
from core import BaselineError, load_target  # noqa: E402


def exact_value(capacity: int, masses: list[int], values: list[int]) -> int:
    best = [0] * (capacity + 1)
    for mass, value in zip(masses, values):
        for weight in range(capacity, mass - 1, -1):
            best[weight] = max(best[weight], best[weight - mass] + value)
    return best[capacity]


def candidates():
    families = [
        ("empty_boundary", [2], [1], [1, 2]),
        ("empty_boundary", [4, 5], [7, 8], [3, 4, 5]),
        ("close_optima", [2, 3], [4, 5], [2, 3, 4, 5]),
        ("close_optima", [2, 3, 4], [4, 5, 7], [3, 4, 5, 6, 7]),
        ("close_optima", [2, 3, 5], [4, 5, 9], [4, 5, 6, 7, 8]),
        ("close_optima", [4, 5, 8], [7, 8, 15], [4, 5, 8, 9, 12]),
    ]
    for family, masses, values, capacities in families:
        for capacity in capacities:
            rows = [f"{len(masses)} {capacity}", " ".join(map(str, masses)),
                    " ".join(map(str, values))]
            yield family, masses, values, capacity, ("\n".join(rows) + "\n").encode()


def previous_hashes() -> set[str]:
    seen = set()
    for source in (ROOT / "baseline", ROOT / "solutions" / "llm_baseline",
                   ROOT / "solutions" / "candidate_replay"):
        for path in (source / "countertests").glob("4-*.in"):
            seen.add(sha256(path.read_bytes()).hexdigest())
    for path in (ROOT / "solutions" / "llm_baseline" / "results").glob("search-*-4-*.json"):
        log = json.loads(path.read_text(encoding="utf-8"))
        for round_record in log.get("rounds", []):
            seen.update(row["sha256"] for row in round_record.get("candidates", []))
    replay = ROOT / "solutions" / "candidate_replay" / "results" / "replay.json"
    if replay.is_file():
        seen.update(row["sha256"] for row in json.loads(replay.read_text(encoding="utf-8"))["checks"]
                    if row["pair"].startswith("4-"))
    return seen


def main() -> int:
    targets = {wrong: load_target(ROOT / "official" / "problems", 4, wrong)
               for wrong in (4, 5)}
    runner = ValidatingRunner(HERE / ".runs" / "cache")
    excluded = previous_hashes()
    rows = []
    positives = {}
    for family, masses, values, capacity, data in candidates():
        digest = sha256(data).hexdigest()
        if digest in excluded:
            continue
        validate_input(4, data)
        expected = exact_value(capacity, masses, values)
        for target in targets.values():
            first = runner.check(target, data)
            if first.reference.status != "ok" or first.reference.stdout.strip() != str(expected).encode():
                raise BaselineError(f"Эталон и точный оптимум расходятся: {digest}")
            confirmed = False
            if first.accepted:
                second = runner.check(target, data)
                confirmed = (second.accepted and second.verdict == first.verdict
                             and second.reference.stdout == first.reference.stdout
                             and second.wrong.stdout == first.wrong.stdout)
            rows.append({"pair": target.pair, "family": family, "sha256": digest,
                         "capacity": capacity, "masses": masses, "values": values,
                         "expected_value": expected, "verdict": first.verdict,
                         "confirmed": confirmed})
            if confirmed and target.pair not in positives:
                positives[target.pair] = data

    for pair, data in positives.items():
        path = HERE / "countertests" / f"{pair}.in"
        path.parent.mkdir(exist_ok=True)
        if path.exists() and path.read_bytes() != data:
            raise BaselineError(f"Сохранённый вход отличается: {path}")
        path.write_bytes(data)
    record = {"schema_version": 1, "generator_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
              "seed": None, "source_hashes": {target.pair: target.source_hashes()
                                             for target in targets.values()},
              "excluded_previous": len(excluded), "checks": rows,
              "saved_inputs": sorted(positives)}
    path = HERE / "results" / "local.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"checked": len(rows), "confirmed": sum(row["confirmed"] for row in rows),
                      "saved_inputs": record["saved_inputs"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (BaselineError, OSError, ValueError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        raise SystemExit(1)
