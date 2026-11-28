"""Evaluate unambiguous case-to-stdin repairs on saved #19 responses."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from solutions.retrieval_search.run import HERE, PROTOCOL, evaluate, parse, render  # noqa: E402


def complete_prefix_strings(response: str):
    match = re.search(r'"inputs"\s*:\s*\[', response)
    if not match:
        return []
    decoder = json.JSONDecoder()
    pos, items = match.end(), []
    while len(items) < PROTOCOL["model"]["max_candidates"]:
        while pos < len(response) and response[pos] in " \r\n\t,":
            pos += 1
        if pos >= len(response) or response[pos] == "]":
            break
        try:
            item, pos = decoder.raw_decode(response, pos)
        except json.JSONDecodeError:
            break
        if type(item) is not str:
            break
        items.append(item)
    return items


def normalize(task: str, value: object):
    if type(value) is not str:
        return None, "not_string"
    if task == "min_mex":
        if re.fullmatch(r"[01]{1,100000}", value.strip()):
            return "1\n" + value.strip() + "\n", "bare_binary_case"
        return None, "not_bare_binary_case"
    lines = value.splitlines()
    if len(lines) == 2 and lines[0].isdigit() and int(lines[0]) == len(lines[1]):
        return "1\n" + lines[0] + "\n" + lines[1] + "\n", "missing_case_count"
    if (len(lines) == 3 and lines[0].isdigit() and lines[1].isdigit()
            and int(lines[0]) == int(lines[1]) == len(lines[2])):
        return "1\n" + lines[1] + "\n" + lines[2] + "\n", "duplicate_length_as_case_count"
    return None, "not_unambiguous_single_case"


def run(task: str) -> None:
    folder = HERE / "upstream" / task
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    public_cases = parse(task, manifest["public_input"])
    assert public_cases is not None
    public = {render(task, public_cases), *(render(task, [case]) for case in public_cases)}
    for arm in PROTOCOL["arms"]:
        source = HERE / "results" / f"{task}-{arm}.json"
        dest = HERE / "results" / f"{task}-{arm}-format-diagnostic.json"
        if dest.exists():
            raise FileExistsError(dest)
        primary = json.loads(source.read_text(encoding="utf-8"))
        original = [row["stdin"] for row in primary["rows"] if not row["valid"]]
        prefix = complete_prefix_strings(primary["response"]) if primary["parse_error"] else []
        candidates = [(value, "primary_invalid") for value in original]
        candidates.extend((value, "complete_prefix_from_truncated_json") for value in prefix)
        records, seen = [], set()
        for value, provenance in candidates:
            normalized, reason = normalize(task, value)
            record = {"source_value": value, "provenance": provenance, "normalization": reason}
            if normalized is None:
                record["valid"] = False
            else:
                parsed = parse(task, normalized)
                if parsed is not None and render(task, parsed) in seen:
                    record.update(valid=True, duplicate_in_diagnostic=True, canonical_stdin=render(task, parsed))
                else:
                    record["evaluation"] = evaluate(task, normalized, public, folder)
                    record["valid"] = record["evaluation"]["valid"]
                    if record["valid"]:
                        seen.add(record["evaluation"]["canonical_stdin"])
            records.append(record)
        result = {"schema_version": 1, "task": task, "arm": arm,
                  "primary_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                  "diagnostic_protocol_sha256": hashlib.sha256((HERE / "diagnostic_protocol.json").read_bytes()).hexdigest(),
                  "diagnostic_code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  "new_model_calls": 0, "records": records}
        dest.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"task": task, "arm": arm, "source_items": len(candidates),
                          "valid": sum(bool(r["valid"]) for r in records),
                          "oracle_agrees": sum(r.get("evaluation", {}).get("reference", {}).get("oracle_agrees", False) for r in records),
                          "confirmed_answer_divergences": sum(bool(r.get("evaluation", {}).get("confirmed_answer_divergence")) for r in records)},
                         ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", choices=["memory", "min_mex"], required=True)
    run(parser.parse_args().task)
