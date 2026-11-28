"""Extend experiment #17 to the standard Python decimal conversion boundary."""

from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sys


sys.set_int_max_str_digits(5001)
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "baseline"))

from checks import ValidatingRunner, validate_input  # noqa: E402
from core import BaselineError, load_target  # noqa: E402

spec = importlib.util.spec_from_file_location("fibonacci_sequence_run", HERE / "run.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
expected_lines = module.expected_lines


def main() -> int:
    log_path = HERE / "results" / "local.json"
    record = json.loads(log_path.read_text(encoding="utf-8"))
    run_hash = sha256((HERE / "run.py").read_bytes()).hexdigest()
    if record["generator_sha256"] != run_hash:
        raise BaselineError("Исходный журнал создан другой версией генератора")
    targets = [load_target(ROOT / "official" / "problems", 9, wrong)
               for wrong in (3, 5)]
    if record["source_hashes"] != {t.pair: t.source_hashes() for t in
                                    [load_target(ROOT / "official" / "problems", 9, i)
                                     for i in range(1, 6)]}:
        raise BaselineError("Исходники проверяемых программ изменились")

    a, b = 1, 1
    while b < 10 ** 4300:
        a, b = b, a + b
    assert len(str(b)) == 4301
    runner = ValidatingRunner(HERE / ".runs" / "cache")
    seen = {row["sha256"] for row in record["checks"]}
    new_rows = []
    for family, values in (("long_fibonacci", [b]), ("long_neighbor", [b + 1])):
        data = ("1\n" + str(values[0]) + "\n").encode()
        digest = sha256(data).hexdigest()
        if digest in seen:
            continue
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
            new_rows.append({"pair": target.pair, "family": family, "sha256": digest,
                             "sequence": list(map(str, values)), "verdict": first.verdict,
                             "confirmed": confirmed})
            if confirmed and target.pair not in record["saved_inputs"]:
                path = HERE / "countertests" / f"{target.pair}.in"
                if path.exists() and path.read_bytes() != data:
                    raise BaselineError(f"Сохранённый вход отличается: {path}")
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(data)
                record["saved_inputs"].append(target.pair)
    record["checks"].extend(new_rows)
    record["saved_inputs"].sort()
    record["long_probe_sha256"] = sha256(Path(__file__).read_bytes()).hexdigest()
    log_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"additional_checks": len(new_rows),
                      "confirmed": sum(row["confirmed"] for row in new_rows),
                      "saved_inputs": record["saved_inputs"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (BaselineError, OSError, ValueError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        raise SystemExit(1)
