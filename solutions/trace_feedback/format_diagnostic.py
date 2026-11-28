"""Evaluate stored bare-array responses from trace arms without another model call."""

from __future__ import annotations

import argparse
import hashlib
import json
import re

from run import HERE, evaluate, parse, render


def run(task: str):
    dest = HERE / "results" / f"{task}-trace-format-diagnostic.json"
    if dest.exists():
        raise FileExistsError(dest)
    primary_path = HERE / "results" / f"{task}-trace.json"
    primary = json.loads(primary_path.read_text(encoding="utf-8"))
    raw = primary["response"].strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw).strip()
    values = json.loads(raw)
    if type(values) is not list or any(type(value) is not str for value in values):
        raise ValueError("stored response is not a JSON string array")
    if len(values) > 12:
        raise ValueError("stored response exceeds primary candidate limit")
    folder = HERE / "upstream" / task
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    public_cases = parse(task, manifest["public_input"])
    assert public_cases is not None
    public = {render(task, public_cases), *(render(task, [case]) for case in public_cases)}
    rows, seen = [], set()
    for value in values:
        cases = parse(task, value)
        if cases is not None:
            canonical = render(task, cases)
            if canonical in seen:
                rows.append({"stdin": value, "canonical_stdin": canonical,
                             "valid": True, "duplicate_in_arm": True})
                continue
        row = evaluate(task, value, public, folder)
        if row["valid"]:
            seen.add(row["canonical_stdin"])
        rows.append(row)
    output = {"schema_version": 1, "kind": "post_primary_format_diagnostic", "task": task,
              "primary_sha256": hashlib.sha256(primary_path.read_bytes()).hexdigest(),
              "source_sha256": {"protocol": hashlib.sha256((HERE / "format_diagnostic.json").read_bytes()).hexdigest(),
                                "runner": hashlib.sha256((HERE / "format_diagnostic.py").read_bytes()).hexdigest()},
              "llm_calls": 0, "llm_tokens": 0, "rows": rows}
    dest.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"task": task, "candidates": len(rows), "valid": sum(r["valid"] for r in rows),
                      "oracle_agrees": sum(r.get("reference", {}).get("oracle_agrees", False) for r in rows),
                      "confirmed_answer_divergences": sum(bool(r.get("confirmed_answer_divergence")) for r in rows)}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", choices=("mocha_math", "dislike_threes", "opposite"), required=True)
    run(parser.parse_args().task)
