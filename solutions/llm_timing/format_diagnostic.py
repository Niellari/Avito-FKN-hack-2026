"""Post hoc analysis of missing outer argument wrappers in two model responses."""

from __future__ import annotations

import hashlib
import json

from run import HERE, check


def main() -> None:
    records = []
    for task in ("next_palindrome", "lis"):
        source = HERE / "results" / f"{task}-early_model.json"
        original = source.read_bytes()
        primary = json.loads(original)
        values = [("wrap_one_list_argument", [row["args"]]) for row in primary["rows"]]
        rows = check(task, values)
        records.append({"task": task, "source_file": source.name,
                        "source_sha256": hashlib.sha256(original).hexdigest(),
                        "post_hoc_transform": "wrap each parsed candidate in one positional-arguments list",
                        "rows": rows})
    destination = HERE / "results" / "posthoc-argument-wrapper.json"
    destination.write_text(json.dumps({"post_hoc": True, "not_primary_score": True, "records": records},
                                      ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for record in records:
        print(record["task"], "valid", sum(row["valid"] for row in record["rows"]),
              "confirmed", sum(bool(row.get("confirmed_divergence")) for row in record["rows"]))


if __name__ == "__main__":
    main()
