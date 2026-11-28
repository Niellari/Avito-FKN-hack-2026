"""Search small purchase boundaries with an exact cost oracle."""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import time


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "baseline"))

from checks import ValidatingRunner, validate_input  # noqa: E402
from core import BaselineError, load_target  # noqa: E402


def exact_cost(need: int, durations: list[int]) -> int:
    """Maximize seconds at each cost; a cost-1 card bounds the search."""
    limit = (need + durations[0] - 1) // durations[0]
    best = [0] * (limit + 1)
    for cost in range(1, limit + 1):
        best[cost] = max(best[cost - (1 << i)] + duration
                         for i, duration in enumerate(durations) if (1 << i) <= cost)
        if best[cost] >= need:
            return cost
    raise AssertionError("карточка за 1 рубль должна покрывать потребность")


def candidate_inputs():
    configs = []
    for base in (1, 2, 3):
        for offsets in ((0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1),
                        (-1, -1, -1), (1, 1, 1)):
            a1 = max(1, 2 * base + offsets[0])
            a2 = max(1, 2 * a1 + offsets[1])
            a3 = max(1, 2 * a2 + offsets[2])
            configs.append((base, a1, a2, a3))
    configs.extend(((1, 3, 1, 1), (1, 1, 5, 1), (2, 3, 7, 1),
                    (2, 5, 7, 1), (3, 4, 9, 1), (3, 7, 10, 1)))
    seen = set()
    for active in configs:
        durations = list(active) + [1] * 27
        a0, a1, a2, a3 = active
        thresholds = {1, a1 - 1, a1, a1 + 1, a2 - 1, a2, a2 + 1,
                      a3 - 1, a3, a3 + 1, a1 + a2 - 1, a1 + a2, a1 + a2 + 1}
        for need in sorted(m for m in thresholds if 1 <= m <= 100):
            data = (f"{need}\n" + " ".join(map(str, durations)) + "\n").encode()
            digest = sha256(data).hexdigest()
            if digest not in seen:
                seen.add(digest)
                yield need, active, durations, digest, data


def previously_tested() -> set[str]:
    seen = set()
    for source in (ROOT / "baseline", ROOT / "solutions" / "llm_baseline",
                   ROOT / "solutions" / "candidate_replay"):
        for path in (source / "countertests").glob("6-*.in"):
            seen.add(sha256(path.read_bytes()).hexdigest())
    for path in (ROOT / "solutions" / "llm_baseline" / "results").glob("search-*-6-*.json"):
        log = json.loads(path.read_text(encoding="utf-8"))
        for round_record in log.get("rounds", []):
            seen.update(row["sha256"] for row in round_record.get("candidates", []))
    replay = ROOT / "solutions" / "candidate_replay" / "results" / "replay.json"
    if replay.is_file():
        seen.update(row["sha256"] for row in json.loads(replay.read_text(encoding="utf-8"))["checks"]
                    if row["pair"].startswith("6-"))
    return seen


def save(record: dict) -> None:
    path = HERE / "results" / "search.json"
    path.parent.mkdir(exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--inventory", action="store_true")
    parser.add_argument("--max-checks", type=int, default=40)
    parser.add_argument("--max-seconds", type=float, default=40)
    args = parser.parse_args()
    if args.max_checks < 1 or args.max_seconds <= 0:
        parser.error("лимиты должны быть положительными")

    candidates = list(candidate_inputs())
    old = previously_tested()
    candidates = [row for row in candidates if row[3] not in old]
    if args.inventory:
        print(json.dumps({"candidates": len(candidates), "excluded_previous": len(old)}, ensure_ascii=False))
        return 0

    targets = {wrong: load_target(ROOT / "official" / "problems", 6, wrong)
               for wrong in (1, 4, 5)}
    path = HERE / "results" / "search.json"
    record = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {
        "schema_version": 1, "generator_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "seed": None, "source_hashes": {target.pair: target.source_hashes()
                                       for target in targets.values()}, "checks": []}
    if record["generator_sha256"] != sha256(Path(__file__).read_bytes()).hexdigest():
        raise BaselineError("Генератор изменён; разберите прежний результат до продолжения")
    if record["source_hashes"] != {target.pair: target.source_hashes() for target in targets.values()}:
        raise BaselineError("Версия программ изменилась; прежняя матрица неприменима")
    done = {(row["pair"], row["sha256"]) for row in record["checks"]}
    resolved = {row["pair"] for row in record["checks"] if row["confirmed"]}
    runner = ValidatingRunner(HERE / ".runs" / "cache")
    started = time.monotonic()
    count = 0
    for need, active, durations, digest, data in candidates:
        validate_input(6, data)
        expected = exact_cost(need, durations)
        for target in targets.values():
            if target.pair in resolved or (target.pair, digest) in done:
                continue
            if count >= args.max_checks or time.monotonic() - started >= args.max_seconds:
                print(json.dumps({"checked_now": count, "total_checks": len(record["checks"]),
                                  "resolved": sorted(resolved)}, ensure_ascii=False))
                return 0
            first = runner.check(target, data)
            if first.reference.status != "ok" or first.reference.stdout.strip() != str(expected).encode():
                raise BaselineError(f"Эталон и независимый оптимум расходятся: {target.pair} {digest}")
            confirmed = False
            if first.accepted:
                second = runner.check(target, data)
                confirmed = (second.accepted and second.verdict == first.verdict
                             and second.reference.stdout == first.reference.stdout
                             and second.wrong.stdout == first.wrong.stdout)
            record["checks"].append({"pair": target.pair, "sha256": digest, "need": need,
                                     "active_durations": active, "expected_cost": expected,
                                     "verdict": first.verdict, "confirmed": confirmed})
            if confirmed:
                output = HERE / "countertests" / f"{target.pair}.in"
                output.parent.mkdir(exist_ok=True)
                if output.exists() and output.read_bytes() != data:
                    raise BaselineError(f"Сохранённый вход отличается: {output}")
                output.write_bytes(data)
                resolved.add(target.pair)
            save(record)
            count += 1
            print(json.dumps({"pair": target.pair, "sha256": digest[:12],
                              "verdict": first.verdict, "confirmed": confirmed}, ensure_ascii=False), flush=True)
    print(json.dumps({"checked_now": count, "total_checks": len(record["checks"]),
                      "resolved": sorted(resolved), "complete": True}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (BaselineError, OSError, ValueError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        raise SystemExit(1)
