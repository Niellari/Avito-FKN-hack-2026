"""Post-primary evaluation of frozen candidate pools without new model calls."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import time

from run import HERE, STRATEGIES, evaluate


def run(task: str):
    dest = HERE / "results" / f"{task}-pool-diagnostic.json"
    if dest.exists():
        raise FileExistsError(dest)
    started = time.perf_counter()
    primary_path = HERE / "results" / f"{task}.json"
    primary = json.loads(primary_path.read_text(encoding="utf-8"))
    cache = {row["result"]["stdin"]: row["result"] for arm in ("fixed", "routed") for row in primary[arm]}
    folder = HERE / "upstream" / task
    rows = {}
    for strategy in STRATEGIES:
        values = []
        for index, entry in enumerate(primary["candidate_pools"][strategy]):
            data = entry["stdin"]
            if data not in cache:
                cache[data] = evaluate(task, data, folder)
            values.append({"index": index, "label": entry["label"], "result": cache[data]})
        rows[strategy] = values
    output = {"schema_version": 1, "kind": "post_primary_pool_diagnostic", "task": task,
              "primary_sha256": hashlib.sha256(primary_path.read_bytes()).hexdigest(),
              "source_sha256": {"diagnostic": hashlib.sha256((HERE / "pool_diagnostic.json").read_bytes()).hexdigest(),
                                "runner": hashlib.sha256((HERE / "pool_diagnostic.py").read_bytes()).hexdigest()},
              "new_program_checks": len(cache) - primary["unique_program_checks"],
              "llm_calls": 0, "llm_tokens": 0,
              "wall_seconds": round(time.perf_counter() - started, 4), "rows": rows}
    dest.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"task": task, "new_program_checks": output["new_program_checks"],
                      "confirmed_inputs": {s: sum(bool(r["result"].get("confirmed_answer_divergence")) for r in rows[s])
                                           for s in STRATEGIES},
                      "wall_seconds": output["wall_seconds"]}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", choices=("pizza", "coins_rows", "subarrays"), required=True)
    run(parser.parse_args().task)
