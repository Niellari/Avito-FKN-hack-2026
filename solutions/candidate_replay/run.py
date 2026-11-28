"""Replay saved inputs against other open programs of the same problem."""

from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import sys
import time


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "baseline"))
sys.path.insert(0, str(ROOT / "solutions" / "llm_baseline"))

from agent import parse_plan  # noqa: E402
from checks import InvalidInput, ValidatingRunner, validate_input  # noqa: E402
from core import BaselineError, load_target  # noqa: E402


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def candidate_pool() -> dict[int, dict[str, dict]]:
    pool: dict[int, dict[str, dict]] = defaultdict(dict)
    sources = [ROOT / "baseline", *(ROOT / "solutions" / name for name in
                                      ("llm_baseline", "common_cpp_set", "tournament_enumeration"))]
    for source in sources:
        for path in sorted((source / "countertests").glob("*.in")):
            problem = int(path.stem.split("-", 1)[0])
            value = path.read_bytes()
            key = digest(value)
            row = pool[problem].setdefault(key, {"data": value, "origins": []})
            row["origins"].append(path.relative_to(ROOT).as_posix())

    for source in (ROOT / "baseline", ROOT / "solutions" / "llm_baseline"):
        for path in sorted((source / ".runs").glob("*/response-*.txt")):
            run_file = path.parent / "run.json"
            if not run_file.is_file():
                continue
            run = json.loads(run_file.read_text(encoding="utf-8"))
            round_number = int(path.stem.split("-")[-1])
            rounds = run.get("rounds", [])
            if round_number > len(rounds):
                continue
            expected = rounds[round_number - 1].get("response_sha256")
            raw = path.read_bytes()
            if expected and digest(raw) != expected:
                raise BaselineError(f"Изменён сохранённый ответ: {path}")
            problem = int(run["pair"].split("-", 1)[0])
            plan = parse_plan(raw.decode("utf-8"), 100, 128 * 1024)
            for proposed in plan.candidates:
                value = proposed.test_input
                key = digest(value)
                row = pool[problem].setdefault(key, {"data": value, "origins": []})
                row["origins"].append(path.relative_to(ROOT).as_posix())
    return pool


def previous_checks() -> dict[str, dict[str, set[str]]]:
    found: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for source in (ROOT / "baseline", *(ROOT / "solutions" / name for name in
                                         ("llm_baseline", "common_cpp_set", "tournament_enumeration"))):
        for path in (source / "results").rglob("*.json"):
            if not path.name.startswith(("search-", "local-")):
                continue
            log = json.loads(path.read_text(encoding="utf-8"))
            pair = log.get("pair")
            if not pair or not log.get("source_hashes"):
                continue
            rows = log.get("candidates", [])
            for round_record in log.get("rounds", []):
                rows.extend(round_record.get("candidates", []))
            for row in rows:
                if row.get("sha256") and row.get("verdict"):
                    found[pair][json.dumps(log["source_hashes"], sort_keys=True)].add(row["sha256"])
    return found


def save(record: dict) -> None:
    path = HERE / "results" / "replay.json"
    path.parent.mkdir(exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--inventory", action="store_true")
    parser.add_argument("--max-checks", type=int, default=12)
    parser.add_argument("--max-seconds", type=float, default=45)
    parser.add_argument("--exclude-problems", type=int, nargs="*", default=[2, 8])
    args = parser.parse_args()
    if args.max_checks < 1 or args.max_seconds <= 0:
        parser.error("лимиты должны быть положительными")

    pool = candidate_pool()
    progress = json.loads((ROOT / "baseline" / "results" / "progress.json").read_text(encoding="utf-8"))
    accepted = {pair for pair, result in progress["response"]["results"].items() if result == "HACKED"}
    prior = previous_checks()
    result_file = HERE / "results" / "replay.json"
    record = json.loads(result_file.read_text(encoding="utf-8")) if result_file.is_file() else {
        "schema_version": 1,
        "source_revision": "e666043f2c1e48ed8db107823696b0d05c78e245",
        "runner_sha256": digest(Path(__file__).read_bytes()),
        "excluded_problems": args.exclude_problems,
        "checks": [],
    }
    if record["runner_sha256"] != digest(Path(__file__).read_bytes()):
        raise BaselineError("Код проверки изменён; сохранённую матрицу нужно разобрать перед продолжением")
    if record["excluded_problems"] != args.exclude_problems:
        raise BaselineError("Область проверки изменилась; нужен отдельный результат")

    done = {(row["pair"], row["sha256"]) for row in record["checks"]}
    resolved = {row["pair"] for row in record["checks"] if row["confirmed"]}
    pending = []
    skipped = defaultdict(int)
    for problem, values in sorted(pool.items()):
        if problem in args.exclude_problems:
            continue
        for wrong in range(1, 6):
            pair = f"{problem}-{wrong}"
            if pair in accepted or pair in resolved:
                continue
            target = load_target(ROOT / "official" / "problems", problem, wrong)
            hashes = target.source_hashes()
            known = prior[pair].get(json.dumps(hashes, sort_keys=True), set())
            for key, item in values.items():
                if (pair, key) in done or key in known:
                    skipped[pair] += 1
                    continue
                try:
                    validate_input(problem, item["data"])
                except InvalidInput:
                    skipped[pair] += 1
                    continue
                pending.append((target, hashes, key, item))

    summary = {"unique_inputs": {str(p): len(v) for p, v in sorted(pool.items())},
               "pending": len(pending), "previous_or_invalid": dict(skipped),
               "already_replayed": len(record["checks"])}
    if args.inventory:
        print(json.dumps(summary, ensure_ascii=False))
        return 0

    runner = ValidatingRunner(HERE / ".runs" / "cache")
    started = time.monotonic()
    for target, hashes, key, item in pending:
        if len(record["checks"]) - len(done) >= args.max_checks or time.monotonic() - started >= args.max_seconds:
            break
        if target.pair in resolved:
            continue
        first = runner.check(target, item["data"])
        confirmed = False
        if first.accepted:
            second = runner.check(target, item["data"])
            confirmed = (second.accepted and second.verdict == first.verdict
                         and second.reference.stdout == first.reference.stdout
                         and second.wrong.stdout == first.wrong.stdout)
        row = {"pair": target.pair, "sha256": key, "bytes": len(item["data"]),
               "origins": item["origins"], "source_hashes": hashes,
               "verdict": first.verdict, "confirmed": confirmed,
               "reference_status": first.reference.status,
               "wrong_status": first.wrong.status if first.wrong else None}
        record["checks"].append(row)
        if confirmed:
            resolved.add(target.pair)
            output = HERE / "countertests" / f"{target.pair}.in"
            output.parent.mkdir(exist_ok=True)
            if not output.exists() or len(item["data"]) < output.stat().st_size:
                output.write_bytes(item["data"])
        save(record)
        print(json.dumps({"pair": target.pair, "sha256": key[:12],
                          "verdict": first.verdict, "confirmed": confirmed}, ensure_ascii=False), flush=True)
    print(json.dumps({"checked_now": len(record["checks"]) - len(done),
                      "total_checks": len(record["checks"]), "pending_before": len(pending)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (BaselineError, OSError, ValueError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        raise SystemExit(1)
