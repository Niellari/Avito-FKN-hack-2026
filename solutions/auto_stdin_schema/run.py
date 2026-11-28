"""Evaluate model-inferred stdin schemas against frozen manual schemas."""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
from pathlib import Path
import random
import re
import sys
import time


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "solutions" / "llm_baseline"))
from api import ApiSettings, OpenAIChatClient  # noqa: E402

sys.path.insert(0, str(ROOT))
from solutions.stdin_transfer.run import invoke  # noqa: E402
from schema_gate import accepts  # noqa: E402

PROTOCOL = json.loads((HERE / "protocol.json").read_text(encoding="utf-8"))
TASKS = PROTOCOL["frozen_rows"]


def manual_parse(task: str, data: str):
    lines = data.splitlines()
    try:
        t = int(lines[0])
        if not 1 <= t <= PROTOCOL["manual_schema"][task]["max_cases"]:
            return None
        pos, cases = 1, []
        for _ in range(t):
            if task == "digits":
                n = int(lines[pos])
                if not 1 <= n <= 1_000_000_000:
                    return None
                cases.append(n)
                pos += 1
            elif task == "penalty":
                s = lines[pos]
                if len(s) != 10 or not set(s) <= set("01?"):
                    return None
                cases.append(s)
                pos += 1
            else:
                n = int(lines[pos])
                arr = list(map(int, lines[pos + 1].split()))
                if not 2 <= n <= 100_000 or len(arr) != n or any(not 1 <= x <= 1_000_000 for x in arr):
                    return None
                cases.append(arr)
                pos += 2
        if pos != len(lines) or (task == "cherry" and sum(map(len, cases)) > 300_000):
            return None
        return cases
    except (IndexError, ValueError, TypeError):
        return None


def penalty_answer(s: str) -> int:
    unknown = [i for i, char in enumerate(s) if char == "?"]
    best = 10
    for bits in itertools.product("01", repeat=len(unknown)):
        chars = list(s)
        for i, char in zip(unknown, bits):
            chars[i] = char
        goals = [0, 0]
        for i, char in enumerate(chars):
            goals[i % 2] += char == "1"
            left = [5 - (i + 2) // 2, 5 - (i + 1) // 2]
            if goals[0] > goals[1] + left[1] or goals[1] > goals[0] + left[0]:
                best = min(best, i + 1)
                break
    return best


def cherry_answer(arr: list[int]) -> int:
    return max(max(arr[i:j]) * min(arr[i:j]) for i in range(len(arr))
               for j in range(i + 2, len(arr) + 1))


def independent_check(task: str, cases, output: str) -> bool:
    try:
        values = list(map(int, output.split()))
    except ValueError:
        return False
    if len(values) != len(cases):
        return False
    if task == "digits":
        expected = [(n + 1) // 10 for n in cases]
    elif task == "penalty":
        expected = [penalty_answer(s) for s in cases]
    else:
        expected = [cherry_answer(arr) for arr in cases]
    return values == expected


def parse_schema(content: str):
    normalized = content.strip()
    if normalized.startswith("```"):
        normalized = re.sub(r"^```(?:json)?\s*|\s*```$", "", normalized).strip()
    try:
        schema = json.loads(normalized)
        if type(schema) is not dict or type(schema.get("max_cases")) is not int or type(schema.get("case")) is not dict:
            raise ValueError("expected max_cases and case object")
        if not 1 <= schema["max_cases"] <= 10000:
            raise ValueError("max_cases out of supported range")
        case = schema["case"]
        kind = case.get("type")
        if kind == "int":
            if type(case.get("min")) is not int or type(case.get("max")) is not int or not 0 <= case["min"] <= case["max"] <= 10**10:
                raise ValueError("invalid integer range")
        elif kind == "fixed_string":
            if type(case.get("length")) is not int or not 1 <= case["length"] <= 40 or type(case.get("alphabet")) is not str or not 1 <= len(case["alphabet"]) <= 30:
                raise ValueError("invalid string specification")
        elif kind == "counted_int_list":
            keys = ("min_length", "max_length", "min_value", "max_value")
            if any(type(case.get(k)) is not int for k in keys):
                raise ValueError("invalid list bounds")
            if not 1 <= case["min_length"] <= case["max_length"] <= 100_000 or not 0 <= case["min_value"] <= case["max_value"] <= 10**10:
                raise ValueError("invalid list range")
        else:
            raise ValueError("unsupported case type")
        return schema, None
    except (json.JSONDecodeError, ValueError) as error:
        return None, f"{type(error).__name__}: {str(error)[:200]}"


def make_input(schema: dict, t: int, rng: random.Random) -> str:
    case = schema["case"]
    if t > schema["max_cases"]:
        raise ValueError("public case count exceeds inferred maximum")
    lines = [str(t)]
    for _ in range(t):
        if case["type"] == "int":
            low, high = case["min"], case["max"]
            choices = [low, min(high, low + 1), max(low, high - 1), high]
            lines.append(str(rng.choice(choices) if rng.random() < 0.5 else rng.randint(low, high)))
        elif case["type"] == "fixed_string":
            lines.append("".join(rng.choices(case["alphabet"], k=case["length"])))
        else:
            low = case["min_length"]
            high = min(case["max_length"], PROTOCOL["generation"]["max_generated_list_length"])
            if low > high:
                raise ValueError("inferred list minimum exceeds run cap")
            n = rng.randint(low, high)
            a, b = case["min_value"], case["max_value"]
            values = [rng.choice([a, b, rng.randint(a, b)]) for _ in range(n)]
            lines.extend([str(n), " ".join(map(str, values))])
    return "\n".join(lines) + "\n"


def messages(manifest: dict) -> list[dict[str, str]]:
    grammar = ('Return ONLY a JSON object with "max_cases" (integer) and "case". '
               'The case object must be one of: '
               '{"type":"int","min":integer,"max":integer}; '
               '{"type":"fixed_string","length":integer,"alphabet":"characters"}; '
               '{"type":"counted_int_list","min_length":integer,"max_length":integer,"min_value":integer,"max_value":integer}. '
               'For counted_int_list, the stdin case is a length line followed by one line of integers. '
               'Use exactly the stated input bounds; alphabet must be the literal set of allowed characters. '
               'Do not include output fields, explanations or Markdown.')
    prompt = (f"Problem: {manifest['name']}\n{manifest['description']}\n"
              f"Public input example:\n{manifest['public_input']}\n{grammar}")
    return [{"role": "system", "content": "Infer the valid standard-input structure from the problem statement. Return machine-readable JSON only."},
            {"role": "user", "content": prompt}]


def run(task: str, arm: str):
    dest = HERE / "results" / f"{task}-{arm}.json"
    if dest.exists():
        raise FileExistsError(f"Existing result; inspect before rerun: {dest}")
    started = time.perf_counter()
    folder = HERE / "upstream" / task
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    example = manual_parse(task, manifest["public_input"])
    assert example is not None and independent_check(task, example, manifest["public_output"])
    result = {"schema_version": 1, "task": task, "arm": arm, "revision": PROTOCOL["revision"],
              "row_index": TASKS[task], "example_oracle_agrees": True,
              "source_sha256": {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in
                                (("protocol", HERE / "protocol.json"), ("runner", HERE / "run.py"),
                                 ("manifest", folder / "manifest.json"),
                                 ("reference", folder / "reference.py"), ("checked", folder / "checked.py"))}}
    if arm == "model":
        settings = ApiSettings.from_environment(ROOT)
        completion = OpenAIChatClient(settings).complete(messages(manifest), max_tokens=PROTOCOL["model"]["max_completion_tokens"], temperature=0)
        schema, error = parse_schema(completion.content)
        result.update({"api": settings.public_record(), "request_id": completion.request_id,
                       "usage": completion.usage, "api_seconds": completion.elapsed_seconds,
                       "response": completion.content, "parse_error": error})
    else:
        schema = PROTOCOL["manual_schema"][task]
        result["usage"] = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    result["inferred_schema"] = schema
    result["matches_manual_schema"] = schema == PROTOCOL["manual_schema"][task]
    records = []
    if schema is not None:
        accepted, reason = accepts(schema, manifest["public_input"])
        result["public_example_gate"] = {"accepted": accepted, "reason": reason}
        if not accepted:
            result["generation_error"] = f"schema_rejects_public_example: {reason}"
    if schema is not None and result["public_example_gate"]["accepted"]:
        rng = random.Random(PROTOCOL["generation"]["seed"] + TASKS[task])
        seen = {manifest["public_input"]}
        attempts = 0
        while len(records) < PROTOCOL["generation"]["per_task_inputs"] and attempts < 1000:
            attempts += 1
            try:
                data = make_input(schema, len(example), rng)
            except ValueError as error:
                result["generation_error"] = str(error)
                break
            if data in seen:
                continue
            seen.add(data)
            cases = manual_parse(task, data)
            row = {"stdin": data, "valid": cases is not None}
            if cases is not None:
                ref = invoke(folder / "reference.py", data)
                ref["oracle_agrees"] = ref["status"] == "ok" and independent_check(task, cases, ref["stdout"])
                row["reference"] = ref
                if ref["oracle_agrees"]:
                    checked = invoke(folder / "checked.py", data)
                    checked["correct"] = checked["status"] == "ok" and independent_check(task, cases, checked["stdout"])
                    row["checked"] = checked
                    if checked["status"] != "ok" or not checked["correct"]:
                        repeat = invoke(folder / "checked.py", data)
                        row["repeat"] = repeat
                        row["confirmed_answer_divergence"] = (checked["status"] == "ok" and repeat["status"] == "ok"
                                                              and not checked["correct"]
                                                              and checked["stdout"] == repeat["stdout"])
                        row["stable_runtime_failure"] = checked["status"] != "ok" and repeat["status"] == checked["status"]
            records.append(row)
    result["records"] = records
    result["wall_seconds"] = round(time.perf_counter() - started, 4)
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"task": task, "arm": arm, "schema": schema, "parse_error": result.get("parse_error"),
                      "generation_error": result.get("generation_error"), "checks": len(records),
                      "valid": sum(r["valid"] for r in records),
                      "oracle_agrees": sum(r.get("reference", {}).get("oracle_agrees", False) for r in records),
                      "confirmed_answer_divergences": sum(bool(r.get("confirmed_answer_divergence")) for r in records),
                      "wall_seconds": result["wall_seconds"]}, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", choices=sorted(TASKS), required=True)
    parser.add_argument("--arm", choices=("manual", "model"), required=True)
    args = parser.parse_args()
    run(args.task, args.arm)
