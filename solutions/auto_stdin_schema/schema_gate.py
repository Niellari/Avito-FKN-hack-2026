"""Check that an inferred schema can parse the published example before generation."""

from __future__ import annotations

import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
TASKS = ("digits", "penalty", "cherry")


def accepts(schema: dict, source: str) -> tuple[bool, str]:
    lines = source.splitlines()
    try:
        t = int(lines[0])
        if not 1 <= t <= schema["max_cases"]:
            return False, "case_count"
        case = schema["case"]
        pos = 1
        for _ in range(t):
            if case["type"] == "int":
                tokens = lines[pos].split()
                if len(tokens) != 1 or not case["min"] <= int(tokens[0]) <= case["max"]:
                    return False, "integer_case"
                pos += 1
            elif case["type"] == "fixed_string":
                value = lines[pos]
                if len(value) != case["length"] or not set(value) <= set(case["alphabet"]):
                    return False, "string_case"
                pos += 1
            elif case["type"] == "counted_int_list":
                n = int(lines[pos])
                values = list(map(int, lines[pos + 1].split()))
                if not case["min_length"] <= n <= case["max_length"] or len(values) != n:
                    return False, "list_length"
                if any(not case["min_value"] <= x <= case["max_value"] for x in values):
                    return False, "list_value"
                pos += 2
            else:
                return False, "unsupported_type"
        return (pos == len(lines), "ok" if pos == len(lines) else "extra_lines")
    except (IndexError, KeyError, TypeError, ValueError):
        return False, "parse_error"


if __name__ == "__main__":
    rows = []
    for task in TASKS:
        folder = HERE / "upstream" / task
        sample = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["public_input"]
        for arm in ("manual", "model"):
            result = json.loads((HERE / "results" / f"{task}-{arm}.json").read_text(encoding="utf-8"))
            accepted, reason = accepts(result["inferred_schema"], sample)
            rows.append({"task": task, "arm": arm, "public_example_accepted": accepted, "reason": reason,
                         "recorded_valid_inputs": sum(row["valid"] for row in result["records"])})
    dest = HERE / "results" / "posthoc-schema-gate.json"
    if dest.exists():
        raise FileExistsError(dest)
    dest.write_text(json.dumps({"kind": "post_primary_diagnostic", "rows": rows}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(rows, ensure_ascii=False))
