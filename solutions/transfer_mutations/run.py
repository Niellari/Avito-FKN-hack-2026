"""Compare seed replay with type-directed mutations on pinned QuixBugs functions."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time


HERE = Path(__file__).resolve().parent
PROTOCOL = json.loads((HERE / "protocol.json").read_text(encoding="utf-8"))
TASKS = {**PROTOCOL["development_tasks"], **PROTOCOL["held_out_tasks"]}
CHILD = """import json,runpy,sys
path,name=sys.argv[1:]
args=json.load(sys.stdin)
value=runpy.run_path(path)[name](*args)
print(json.dumps(value))
"""


def valid(task: str, args: list) -> bool:
    if task == "bitcount":
        return len(args) == 1 and type(args[0]) is int and 0 <= args[0] <= 1_000_000
    if task == "max_sublist_sum":
        return (len(args) == 1 and type(args[0]) is list and len(args[0]) <= 16
                and all(type(x) is int and -10 <= x <= 10 for x in args[0]))
    if task == "find_first_in_sorted":
        return (len(args) == 2 and type(args[0]) is list and len(args[0]) <= 16
                and all(type(x) is int and -10 <= x <= 10 for x in args[0])
                and args[0] == sorted(args[0]) and type(args[1]) is int
                and -10 <= args[1] <= 10)
    if task == "is_valid_parenthesization":
        return len(args) == 1 and type(args[0]) is str and len(args[0]) <= 16 and set(args[0]) <= set("()")
    raise ValueError(task)


def independent_answer(task: str, args: list):
    if task == "bitcount":
        return args[0].bit_count()
    if task == "max_sublist_sum":
        arr = args[0]
        return max([0] + [sum(arr[i:j]) for i in range(len(arr)) for j in range(i + 1, len(arr) + 1)])
    if task == "find_first_in_sorted":
        arr, x = args
        return arr.index(x) if x in arr else -1
    if task == "is_valid_parenthesization":
        depth = 0
        for char in args[0]:
            depth += 1 if char == "(" else -1
            if depth < 0:
                return False
        return depth == 0
    raise ValueError(task)


def edits(value):
    if type(value) is int:
        for name, changed in (("minus_one", value - 1), ("plus_one", value + 1),
                              ("double", 2 * value), ("zero", 0)):
            yield name, changed
    elif type(value) is list:
        for i in range(len(value) - 1):
            changed = value.copy()
            changed[i], changed[i + 1] = changed[i + 1], changed[i]
            yield f"swap_{i}", changed
        if value:
            yield "duplicate_first", [value[0], *value]
            yield "duplicate_last", [*value, value[-1]]
            yield "remove_first", value[1:]
            yield "remove_last", value[:-1]
        yield "concatenate", value + value
        yield "reverse", value[::-1]
        for i, item in enumerate(value):
            for name, replacement in edits(item):
                changed = value.copy()
                changed[i] = replacement
                yield f"item_{i}_{name}", changed
    elif type(value) is str:
        for i in range(len(value) - 1):
            chars = list(value)
            chars[i], chars[i + 1] = chars[i + 1], chars[i]
            yield f"swap_{i}", "".join(chars)
        if value:
            yield "duplicate_first", value[0] + value
            yield "duplicate_last", value + value[-1]
            yield "remove_first", value[1:]
            yield "remove_last", value[:-1]
        yield "concatenate", value + value
        yield "reverse", value[::-1]


def candidates(task: str, seed: list):
    seen = {json.dumps(seed, separators=(",", ":"))}
    yield "seed", seed
    count = 0
    for i, arg in enumerate(seed):
        for name, changed_arg in edits(arg):
            args = seed.copy()
            args[i] = changed_arg
            if task == "find_first_in_sorted" and i == 0 and type(changed_arg) is list:
                args[0] = sorted(changed_arg)
            key = json.dumps(args, separators=(",", ":"))
            if key in seen:
                continue
            seen.add(key)
            yield f"arg_{i}_{name}", args
            count += 1
            if count == 32:
                return


def invoke(task: str, args: list, version: str) -> dict:
    path = HERE / "upstream" / ("correct_python_programs" if version == "reference" else "python_programs") / f"{task}.py"
    start = time.perf_counter()
    try:
        proc = subprocess.run([sys.executable, "-c", CHILD, str(path), task],
                              input=json.dumps(args), text=True, capture_output=True,
                              timeout=0.35, check=False)
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "elapsed_seconds": round(time.perf_counter() - start, 4)}
    result = {"status": "ok" if proc.returncode == 0 else "exception",
              "elapsed_seconds": round(time.perf_counter() - start, 4)}
    if proc.returncode == 0:
        try:
            result["value"] = json.loads(proc.stdout)
        except json.JSONDecodeError:
            result["status"] = "bad_output"
    else:
        result["exception_type"] = proc.stderr.strip().splitlines()[-1].split(":")[0] if proc.stderr.strip() else "unknown"
    return result


def run(task: str) -> dict:
    start = time.perf_counter()
    source = {}
    for version, folder in (("reference", "correct_python_programs"), ("checked", "python_programs")):
        source[version] = hashlib.sha256((HERE / "upstream" / folder / f"{task}.py").read_bytes()).hexdigest()
    seed = TASKS[task]["seed_args"]
    rows = []
    for label, args in candidates(task, seed):
        row = {"operation": label, "args": args, "valid": valid(task, args)}
        if row["valid"]:
            expected = independent_answer(task, args)
            reference = invoke(task, args, "reference")
            row["reference"] = reference
            row["oracle_agrees"] = reference["status"] == "ok" and reference["value"] == expected
            if row["oracle_agrees"]:
                first = invoke(task, args, "checked")
                row["checked"] = first
                if first["status"] == "ok" and first["value"] != expected:
                    second = invoke(task, args, "checked")
                    row["repeat"] = second
                    row["confirmed_divergence"] = second["status"] == "ok" and second["value"] == first["value"]
                elif first["status"] != "ok":
                    second = invoke(task, args, "checked")
                    row["repeat"] = second
                    row["stable_failure_signal"] = second["status"] == first["status"]
        rows.append(row)
    output = {"schema_version": 1, "task": task,
              "split": "development" if task in PROTOCOL["development_tasks"] else "held_out",
              "source_revision": PROTOCOL["source_revision"], "source_sha256": source,
              "protocol_sha256": hashlib.sha256((HERE / "protocol.json").read_bytes()).hexdigest(),
              "runner_sha256": hashlib.sha256((HERE / "run.py").read_bytes()).hexdigest(),
              "python": sys.version.split()[0], "timeout_seconds": 0.35,
              "llm_calls": 0, "llm_tokens": 0,
              "wall_seconds": round(time.perf_counter() - start, 4), "rows": rows}
    dest = HERE / "results" / f"{task}.json"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary = {"task": task, "candidates": len(rows), "valid": sum(r["valid"] for r in rows),
               "replay_confirmed": bool(rows[0].get("confirmed_divergence")),
               "mutation_confirmed": any(r.get("confirmed_divergence") for r in rows[1:]),
               "failure_signals": sum(bool(r.get("stable_failure_signal")) for r in rows),
               "wall_seconds": output["wall_seconds"]}
    print(json.dumps(summary, ensure_ascii=False))
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", choices=sorted(TASKS), required=True)
    run(parser.parse_args().task)
