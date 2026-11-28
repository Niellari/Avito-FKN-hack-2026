"""Probe order, repetition and length of Fibonacci membership queries."""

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


def fibonacci_through(index: int) -> list[int]:
    numbers = [1, 1]
    for _ in range(2, index + 1):
        numbers.append(numbers[-1] + numbers[-2])
    return numbers


def expected_lines(values: list[int]) -> bytes:
    maximum = max(values)
    a, b = 1, 1
    members = {1}
    while b <= maximum:
        members.add(b)
        a, b = b, a + b
    return b"\n".join(b"Yes" if value in members else b"No" for value in values)


def candidates():
    fib = fibonacci_through(1000)
    small, large = fib[80], fib[1000]
    mod1, mod2 = 1_000_000_009, 1_000_000_007
    mixed_residues = 8 + mod1 * (((13 - 8) * pow(mod1, -1, mod2)) % mod2)
    for value in (0, 1, 4, 8, small - 1, small, small + 1,
                  small + mod2, large - 1, large, large + 1, mixed_residues):
        yield "single", [value]
    for label, values in (
        ("repeat_yes", [small] * 4),
        ("repeat_no", [small + 1] * 4),
        ("permutation_forward", [small - 1, small, small + 1]),
        ("permutation_reverse", [small + 1, small, small - 1]),
        ("permutation_rotate", [small, small + 1, small - 1]),
        ("alternating", [1, large, 4, small, 2, large + 1]),
        ("alternating_reverse", [large + 1, 2, small, 4, large, 1]),
        ("length_triple", [large - 1, large, large + 1]),
        ("long_repeat", [small, small + 1] * 20),
    ):
        yield label, values


def previous_hashes() -> set[str]:
    seen = set()
    for source in (ROOT / "baseline", ROOT / "solutions" / "llm_baseline",
                   ROOT / "solutions" / "candidate_replay"):
        for path in (source / "countertests").glob("9-*.in"):
            seen.add(sha256(path.read_bytes()).hexdigest())
    for path in (ROOT / "solutions" / "llm_baseline" / "results").glob("search-*-9-*.json"):
        log = json.loads(path.read_text(encoding="utf-8"))
        for round_record in log.get("rounds", []):
            seen.update(row["sha256"] for row in round_record.get("candidates", []))
    replay = ROOT / "solutions" / "candidate_replay" / "results" / "replay.json"
    if replay.is_file():
        seen.update(row["sha256"] for row in json.loads(replay.read_text(encoding="utf-8"))["checks"]
                    if row["pair"].startswith("9-"))
    return seen


def main() -> int:
    targets = [load_target(ROOT / "official" / "problems", 9, wrong)
               for wrong in range(1, 6)]
    runner = ValidatingRunner(HERE / ".runs" / "cache")
    excluded = previous_hashes()
    initial_excluded = len(excluded)
    rows = []
    positives = {}
    for family, values in candidates():
        data = (str(len(values)) + "\n" + "\n".join(map(str, values)) + "\n").encode()
        digest = sha256(data).hexdigest()
        if digest in excluded:
            continue
        excluded.add(digest)
        validate_input(9, data)
        expected = expected_lines(values)
        for target in targets:
            first = runner.check(target, data)
            if (first.reference.status != "ok"
                    or b"\n".join(first.reference.stdout.splitlines()) != expected):
                raise BaselineError(f"Эталон и точное множество расходятся: {digest}")
            confirmed = False
            if first.accepted:
                second = runner.check(target, data)
                confirmed = (second.accepted and second.verdict == first.verdict
                             and second.reference.stdout == first.reference.stdout
                             and second.wrong.stdout == first.wrong.stdout)
            rows.append({"pair": target.pair, "family": family, "sha256": digest,
                         "sequence": list(map(str, values)), "verdict": first.verdict,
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
              "seed": None, "source_hashes": {t.pair: t.source_hashes() for t in targets},
              "excluded_previous": initial_excluded, "checks": rows,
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
