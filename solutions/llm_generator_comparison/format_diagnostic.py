"""Post hoc check of fenced JSON responses; never changes primary results."""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path

from run import HERE, independent_answer, invoke, parse_candidates, valid


def evaluate(task: str, values: list) -> list[dict]:
    rows = []
    for args in values:
        row = {"args": args, "valid": valid(task, args)}
        if row["valid"]:
            expected = independent_answer(task, args)
            reference = invoke(task, args, True)
            row["oracle_agrees"] = reference["status"] == "ok" and reference["value"] == expected
            if row["oracle_agrees"]:
                first = invoke(task, args, False)
                row["checked"] = first
                if first["status"] == "ok" and first["value"] != expected:
                    second = invoke(task, args, False)
                    row["confirmed_divergence"] = second["status"] == "ok" and second["value"] == first["value"]
        rows.append(row)
    return rows


def main() -> None:
    records = []
    for path in sorted((HERE / "results").glob("*-restricted_python_generator.json")):
        original = path.read_bytes()
        source = json.loads(original)
        content = source["response"]
        if not (source["parse_error"] and content.startswith("```json\n") and content.endswith("\n```")):
            continue
        values, error = parse_candidates(content[len("```json\n"):-len("\n```")], source["arm"])
        rows = evaluate(source["task"], values)
        records.append({"source_file": path.name, "source_sha256": hashlib.sha256(original).hexdigest(),
                        "normalization": "remove one exact leading ```json\\n and trailing \\n```",
                        "parse_error_after": error, "rows": rows})
    path = HERE / "results" / "kth-ready_inputs.json"
    original = path.read_bytes()
    source = json.loads(original)
    content = source["response"]
    prefix = '{"inputs": '
    if source["parse_error"] and content.startswith(prefix) and content.endswith("}"):
        values = ast.literal_eval("[" + content[len(prefix):-1] + "]")
        records.append({"source_file": path.name, "source_sha256": hashlib.sha256(original).hexdigest(),
                        "normalization": "post hoc insert missing outer list brackets around inputs value",
                        "parse_error_after": None, "rows": evaluate(source["task"], values)})
    destination = HERE / "results" / "posthoc-format-diagnostic.json"
    destination.write_text(json.dumps({"post_hoc": True, "not_primary_score": True, "records": records},
                                      ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for record in records:
        print(record["source_file"], "candidates", len(record["rows"]),
              "valid", sum(row["valid"] for row in record["rows"]),
              "confirmed", sum(bool(row.get("confirmed_divergence")) for row in record["rows"]),
              "parse_error", record["parse_error_after"])


if __name__ == "__main__":
    main()
