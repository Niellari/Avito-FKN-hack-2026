"""Check intersecting day-wrap schedules near minute boundaries."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "baseline"))

from checks import ValidatingRunner, validate_input  # noqa: E402
from core import BaselineError, load_target  # noqa: E402


def schedule(ordinary_start: int, ordinary_end: int) -> bytes:
    rows = [(22 * 60, 2 * 60), (23 * 60, 1 * 60),
            (ordinary_start, ordinary_end)]
    lines = ["3", *(f"{a // 60} {a % 60} {b // 60} {b % 60}" for a, b in rows)]
    return ("\n".join(lines) + "\n").encode()


def minute_oracle(data: bytes) -> int:
    values = list(map(int, data.split()))
    windows = []
    for i in range(values[0]):
        hour_a, minute_a, hour_b, minute_b = values[1 + 4 * i:5 + 4 * i]
        windows.append((60 * hour_a + minute_a, 60 * hour_b + minute_b))
    return sum(all(a == b or (a <= t < b if a < b else t >= a or t < b)
                   for a, b in windows) for t in range(1440))


def main() -> int:
    target = load_target(ROOT / "official" / "problems", 5, 4)
    runner = ValidatingRunner(HERE / ".runs" / "cache")
    previous = set()
    for source in (ROOT / "baseline", ROOT / "solutions" / "llm_baseline",
                   ROOT / "solutions" / "candidate_replay"):
        for path in (source / "countertests").glob("5-*.in"):
            previous.add(hashlib.sha256(path.read_bytes()).hexdigest())
    for path in (ROOT / "solutions" / "llm_baseline" / "results").glob("search-*-5-4-*.json"):
        log = json.loads(path.read_text(encoding="utf-8"))
        for round_record in log.get("rounds", []):
            previous.update(row["sha256"] for row in round_record.get("candidates", []))
    for row in json.loads((ROOT / "solutions" / "candidate_replay" / "results" / "replay.json").read_text(encoding="utf-8"))["checks"]:
        if row["pair"] == "5-4":
            previous.add(row["sha256"])

    rows = []
    positives = []
    for start, end in ((0, 180), (0, 60), (60, 120), (120, 180), (1380, 1439)):
        data = schedule(start, end)
        digest = hashlib.sha256(data).hexdigest()
        if digest in previous:
            continue
        validate_input(5, data)
        expected = minute_oracle(data)
        first = runner.check(target, data)
        if first.reference.status != "ok" or first.reference.stdout.strip() != str(expected).encode():
            raise BaselineError("Независимый подсчёт не совпал с эталоном")
        confirmed = False
        if first.accepted:
            second = runner.check(target, data)
            confirmed = (second.accepted and second.verdict == first.verdict
                         and second.reference.stdout == first.reference.stdout
                         and second.wrong.stdout == first.wrong.stdout)
        rows.append({"start": start, "end": end, "sha256": digest,
                     "expected_minutes": expected, "verdict": first.verdict,
                     "confirmed": confirmed})
        if confirmed:
            positives.append(data)

    output = None
    if positives:
        value = min(positives, key=lambda data: (len(data), data))
        output = HERE / "countertests" / "5-4.in"
        output.parent.mkdir(exist_ok=True)
        if output.exists() and output.read_bytes() != value:
            raise BaselineError("Сохранённый вход отличается")
        output.write_bytes(value)
    record = {"schema_version": 1, "pair": target.pair,
              "source_hashes": target.source_hashes(),
              "generator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "seed": None, "candidates": rows,
              "saved_input": output.relative_to(ROOT).as_posix() if output else None}
    path = HERE / "results" / "local-5-4.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"checked": len(rows), "confirmed": len(positives),
                      "saved_input": record["saved_input"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (BaselineError, OSError, ValueError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        raise SystemExit(1)
