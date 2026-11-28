"""Verify bounded seed traces against ordinary execution and the independent oracle."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from run import HERE, TASKS, oracle_agrees, parse

sys.path.insert(0, str(HERE.parents[1]))
from solutions.stdin_transfer.run import invoke  # noqa: E402


def traced(path: Path, data: str) -> dict:
    env = {"PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
    if os.name == "nt":
        env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", "C:\\Windows")
    started = time.perf_counter()
    try:
        with tempfile.TemporaryDirectory() as temp:
            process = subprocess.run([sys.executable, "-I", "-S", str(HERE / "trace_child.py"), str(path)],
                                     input=data, text=True, encoding="utf-8", capture_output=True,
                                     cwd=temp, env=env, timeout=2.0)
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "seconds": round(time.perf_counter() - started, 4)}
    if process.returncode:
        return {"status": "child_error", "stderr_tail": process.stderr[-400:],
                "seconds": round(time.perf_counter() - started, 4)}
    try:
        result = json.loads(process.stdout)
    except json.JSONDecodeError:
        return {"status": "invalid_trace", "stdout_tail": process.stdout[-400:],
                "seconds": round(time.perf_counter() - started, 4)}
    result["seconds"] = round(time.perf_counter() - started, 4)
    return result


def prepare(task: str) -> None:
    dest = HERE / "results" / f"{task}-seed-trace.json"
    if dest.exists():
        raise FileExistsError(dest)
    folder = HERE / "upstream" / task
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    data = manifest["public_input"]
    cases = parse(task, data)
    assert cases is not None and oracle_agrees(task, cases, manifest["public_output"])
    entries = {}
    for label in ("reference", "checked"):
        path = folder / f"{label}.py"
        ordinary = invoke(path, data)
        trace = traced(path, data)
        if ordinary["status"] != "ok" or trace["status"] != "ok" or trace["stdout"] != ordinary["stdout"]:
            raise RuntimeError(f"Traced and ordinary execution differ for {task}/{label}")
        if not oracle_agrees(task, cases, ordinary["stdout"]):
            raise RuntimeError(f"Public example oracle mismatch for {task}/{label}")
        entries[label] = {"ordinary": ordinary, "trace": trace}
    output = {"schema_version": 1, "task": task, "row_index": TASKS[task],
              "public_input": data, "public_output": manifest["public_output"],
              "source_sha256": {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in
                                (("trace_child", HERE / "trace_child.py"), ("prepare_trace", HERE / "prepare_trace.py"),
                                 ("reference", folder / "reference.py"), ("checked", folder / "checked.py"),
                                 ("manifest", folder / "manifest.json"))},
              "entries": entries}
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"task": task, "events": {k: v["trace"]["events"] for k, v in entries.items()},
                      "truncated": {k: v["trace"]["truncated"] for k, v in entries.items()},
                      "ordinary_matches_trace": True}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", choices=sorted(TASKS), required=True)
    prepare(parser.parse_args().task)
