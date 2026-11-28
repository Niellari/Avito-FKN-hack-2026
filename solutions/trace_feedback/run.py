"""Compare output-only and bounded-trace LLM feedback on pinned Python stdin pairs."""

from __future__ import annotations

import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import re
import sys
import time


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "solutions" / "llm_baseline"))
from api import ApiSettings, OpenAIChatClient  # noqa: E402

sys.path.insert(0, str(ROOT))
from solutions.stdin_transfer.run import invoke  # noqa: E402

PROTOCOL = json.loads((HERE / "protocol.json").read_text(encoding="utf-8"))
TASKS = PROTOCOL["frozen_rows"]


def parse(task: str, data: str):
    lines = data.splitlines()
    try:
        t = int(lines[0])
        if not 1 <= t <= (100 if task != "opposite" else 10000):
            return None
        pos, cases = 1, []
        for _ in range(t):
            if task == "mocha_math":
                n = int(lines[pos])
                arr = list(map(int, lines[pos + 1].split()))
                if not 1 <= n <= 100 or len(arr) != n or any(not 0 <= x <= 10**9 for x in arr):
                    return None
                cases.append(arr)
                pos += 2
            elif task == "dislike_threes":
                k = int(lines[pos])
                if not 1 <= k <= 1000:
                    return None
                cases.append(k)
                pos += 1
            else:
                values = list(map(int, lines[pos].split()))
                if len(values) != 3 or len(set(values)) != 3 or any(not 1 <= x <= 10**8 for x in values):
                    return None
                cases.append(values)
                pos += 1
        return cases if pos == len(lines) else None
    except (IndexError, ValueError, TypeError):
        return None


def render(task: str, cases) -> str:
    lines = [str(len(cases))]
    for case in cases:
        if task == "mocha_math":
            lines.extend([str(len(case)), " ".join(map(str, case))])
        elif task == "dislike_threes":
            lines.append(str(case))
        else:
            lines.append(" ".join(map(str, case)))
    return "\n".join(lines) + "\n"


LIKED = [n for n in range(1, 2000) if n % 3 != 0 and n % 10 != 3][:1000]
assert len(LIKED) == 1000


def oracle_agrees(task: str, cases, output: str) -> bool:
    try:
        values = list(map(int, output.split()))
    except ValueError:
        return False
    if len(values) != len(cases):
        return False
    if task == "mocha_math":
        expected = []
        for arr in cases:
            answer = arr[0]
            for value in arr[1:]:
                answer &= value
            expected.append(answer)
    elif task == "dislike_threes":
        expected = [LIKED[k - 1] for k in cases]
    else:
        expected = []
        for a, b, c in cases:
            half = abs(a - b)
            n = 2 * half
            expected.append(-1 if max(a, b, c) > n else (c - 1 + half) % n + 1)
    return values == expected


def trace_summary(seed: dict) -> str:
    entries = {}
    for label in ("reference", "checked"):
        trace = seed["entries"][label]["trace"]
        entries[label] = {"line_hits": trace["line_hits"], "last_scalar_locals": trace["last_locals"],
                          "truncated": trace["truncated"]}
    return json.dumps(entries, ensure_ascii=False, separators=(",", ":"))[:5000]


def messages(task: str, arm: str, manifest: dict, seed: dict, folder: Path) -> list[dict[str, str]]:
    reference = (folder / "reference.py").read_text(encoding="utf-8")
    checked = (folder / "checked.py").read_text(encoding="utf-8")
    content = (f"Task: {manifest['name']}\n{manifest['description']}\n"
               f"Reference program:\n{reference}\nChecked program:\n{checked}\n"
               f"Known public input:\n{seed['public_input']}\n"
               f"Reference output:\n{seed['entries']['reference']['ordinary']['stdout']}\n"
               f"Checked output:\n{seed['entries']['checked']['ordinary']['stdout']}\n"
               "Both outputs are correct on this public input. Propose up to 12 different NEW valid full stdin strings "
               "that may make their answers differ. Exclude the public example and its individual cases.")
    if arm == "trace":
        content += "\nBounded line execution feedback on that same public input: " + trace_summary(seed)
    content += '\nReturn only JSON {"inputs":["full stdin string", ...]} without explanations.'
    return [{"role": "system", "content": "Generate valid test inputs to compare two programs. Follow the stated stdin constraints and JSON format."},
            {"role": "user", "content": content}]


def parse_inputs(content: str):
    raw = content.strip()
    fenced = raw.startswith("```")
    if fenced:
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw).strip()
    try:
        value = json.loads(raw)
        bare_array = type(value) is list
        inputs_value = value if bare_array else value.get("inputs") if type(value) is dict else None
        if type(inputs_value) is not list:
            raise ValueError("expected inputs array")
        inputs = []
        object_items = 0
        for item in inputs_value[:PROTOCOL["model"]["max_candidates"]]:
            if type(item) is dict and type(item.get("stdin")) is str:
                item = item["stdin"]
                object_items += 1
            inputs.append(item)
        return inputs, None, {"markdown_fence_removed": fenced, "bare_array_accepted": bare_array,
                              "object_items_unwrapped": object_items}
    except (json.JSONDecodeError, ValueError) as error:
        return [], f"{type(error).__name__}: {str(error)[:200]}", {"markdown_fence_removed": fenced}


def evaluate(task: str, text: object, public: set[str], folder: Path) -> dict:
    row = {"stdin": text, "valid": False}
    if type(text) is not str or len(text) > 10000:
        row["reason"] = "not_a_short_string"
        return row
    cases = parse(task, text)
    if cases is None:
        row["reason"] = "invalid_stdin"
        return row
    canonical = render(task, cases)
    if canonical in public:
        row["reason"] = "public_input_or_case"
        return row
    row["valid"] = True
    row["canonical_stdin"] = canonical
    ref = invoke(folder / "reference.py", canonical)
    ref["oracle_agrees"] = ref["status"] == "ok" and oracle_agrees(task, cases, ref["stdout"])
    row["reference"] = ref
    if ref["oracle_agrees"]:
        checked = invoke(folder / "checked.py", canonical)
        checked["correct"] = checked["status"] == "ok" and oracle_agrees(task, cases, checked["stdout"])
        row["checked"] = checked
        if checked["status"] != "ok" or not checked["correct"]:
            repeat = invoke(folder / "checked.py", canonical)
            row["repeat"] = repeat
            row["confirmed_answer_divergence"] = (checked["status"] == "ok" and repeat["status"] == "ok"
                                                  and not checked["correct"] and repeat["stdout"] == checked["stdout"])
            row["stable_runtime_failure"] = checked["status"] != "ok" and repeat["status"] == checked["status"]
    return row


def run(task: str, arm: str) -> None:
    dest = HERE / "results" / f"{task}-{arm}.json"
    if dest.exists():
        raise FileExistsError(f"Existing result; inspect before rerun: {dest}")
    started = time.perf_counter()
    folder = HERE / "upstream" / task
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    seed_path = HERE / "results" / f"{task}-seed-trace.json"
    seed = json.loads(seed_path.read_text(encoding="utf-8"))
    cases = parse(task, seed["public_input"])
    assert cases is not None and oracle_agrees(task, cases, seed["public_output"])
    public = {render(task, cases), *(render(task, [case]) for case in cases)}
    hashes = {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in
              (("protocol", HERE / "protocol.json"), ("runner", HERE / "run.py"),
               ("seed_trace", seed_path), ("manifest", folder / "manifest.json"),
               ("reference", folder / "reference.py"), ("checked", folder / "checked.py"))}
    settings = replace(ApiSettings.from_environment(ROOT), timeout_seconds=30.0, max_attempts=1)
    completion = OpenAIChatClient(settings).complete(messages(task, arm, manifest, seed, folder),
                                                      max_tokens=PROTOCOL["model"]["max_completion_tokens"],
                                                      temperature=0)
    inputs, parse_error, normalization = parse_inputs(completion.content)
    rows = []
    seen = set()
    for value in inputs:
        if type(value) is str:
            parsed = parse(task, value)
            if parsed is not None:
                canonical = render(task, parsed)
                if canonical in seen:
                    rows.append({"stdin": value, "canonical_stdin": canonical,
                                 "valid": True, "duplicate_in_arm": True})
                    continue
        row = evaluate(task, value, public, folder)
        if row["valid"]:
            seen.add(row["canonical_stdin"])
        rows.append(row)
    output = {"schema_version": 1, "task": task, "arm": arm, "revision": PROTOCOL["revision"],
              "row_index": TASKS[task], "source_sha256": hashes,
              "api": settings.public_record(), "request_id": completion.request_id,
              "usage": completion.usage, "api_seconds": completion.elapsed_seconds,
              "response": completion.content, "parse_error": parse_error,
              "normalization": normalization, "rows": rows,
              "wall_seconds": round(time.perf_counter() - started, 4)}
    dest.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"task": task, "arm": arm, "candidates": len(rows),
                      "valid": sum(r["valid"] for r in rows),
                      "oracle_agrees": sum(r.get("reference", {}).get("oracle_agrees", False) for r in rows),
                      "confirmed_answer_divergences": sum(bool(r.get("confirmed_answer_divergence")) for r in rows),
                      "parse_error": parse_error, "usage": completion.usage.get("total_tokens"),
                      "wall_seconds": output["wall_seconds"]}, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", choices=sorted(TASKS), required=True)
    parser.add_argument("--arm", choices=PROTOCOL["arms"], required=True)
    args = parser.parse_args()
    run(args.task, args.arm)
