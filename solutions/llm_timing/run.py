"""Compare an early model call with a call after a fixed local search stalls."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import time


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "solutions" / "llm_baseline"))
from api import ApiSettings, OpenAIChatClient  # noqa: E402


PROTOCOL = json.loads((HERE / "protocol.json").read_text(encoding="utf-8"))
CHILD = """import json,runpy,sys
path,name=sys.argv[1:]
args=json.load(sys.stdin)
value=runpy.run_path(path)[name](*args)
print(json.dumps(value))
"""
CONTRACTS = {
    "next_palindrome": "One array of 1-5 base-10 digits, first digit nonzero, representing a palindrome.",
    "lcs_length": "Two strings of length at most 8 over alphabet a,b,c; output longest common contiguous substring length.",
    "lis": "One array of at most 10 distinct integers in [-10,10]; output LIS length.",
    "get_factors": "One integer from 1 to 1000; output sorted prime factors with multiplicity.",
}
PUBLIC_EXAMPLES = {"next_palindrome": [[[1, 4, 9, 4, 1]]],
                   "lcs_length": [["witch", "sandwich"], ["meow", "homeowner"]],
                   "lis": [[[4, 1, 5, 3, 7, 6, 2]]],
                   "get_factors": [[1], [100], [101]]}


def valid(task: str, args: object) -> bool:
    if type(args) is not list or len(args) != (2 if task == "lcs_length" else 1):
        return False
    if task == "next_palindrome":
        value = args[0]
        return (type(value) is list and 1 <= len(value) <= 5 and value[0] != 0
                and all(type(x) is int and 0 <= x <= 9 for x in value)
                and value == value[::-1])
    if task == "lcs_length":
        return all(type(x) is str and len(x) <= 8 and set(x) <= set("abc") for x in args)
    if task == "lis":
        value = args[0]
        return (type(value) is list and len(value) <= 10
                and all(type(x) is int and -10 <= x <= 10 for x in value)
                and len(set(value)) == len(value))
    if task == "get_factors":
        return type(args[0]) is int and 1 <= args[0] <= 1000
    raise ValueError(task)


def independent_answer(task: str, args: list):
    if task == "next_palindrome":
        n = int("".join(map(str, args[0]))) + 1
        while str(n) != str(n)[::-1]:
            n += 1
        return [int(char) for char in str(n)]
    if task == "lcs_length":
        left, right = args
        return max([0] + [j - i for i in range(len(left))
                          for j in range(i + 1, len(left) + 1) if left[i:j] in right])
    if task == "lis":
        arr = args[0]
        dp = [1] * len(arr)
        for i in range(len(arr)):
            dp[i] = 1 + max([dp[j] for j in range(i) if arr[j] < arr[i]] or [0])
        return max(dp, default=0)
    if task == "get_factors":
        n = args[0]
        factors = []
        d = 2
        while d * d <= n:
            while n % d == 0:
                factors.append(d)
                n //= d
            d += 1
        if n > 1:
            factors.append(n)
        return factors
    raise ValueError(task)


def edits(value):
    if type(value) is int:
        for name, changed in (("minus_one", value - 1), ("plus_one", value + 1),
                              ("double", 2 * value), ("zero", 0)):
            yield name, changed
    elif type(value) is str:
        if value:
            yield "duplicate_first", value[0] + value
            yield "duplicate_last", value + value[-1]
            yield "remove_first", value[1:]
            yield "remove_last", value[:-1]
        yield "concatenate", value + value
        yield "reverse", value[::-1]
        for i in range(len(value) - 1):
            chars = list(value)
            chars[i], chars[i + 1] = chars[i + 1], chars[i]
            yield f"swap_{i}", "".join(chars)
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
            for name, changed_item in edits(item):
                changed = value.copy()
                changed[i] = changed_item
                yield f"item_{i}_{name}", changed


def local_candidates(task: str):
    seed = PROTOCOL["seeds"][task]
    seen = {json.dumps(seed, separators=(",", ":"))}
    yield "seed", seed
    count = 0
    for i, arg in enumerate(seed):
        for name, changed in edits(arg):
            args = seed.copy()
            args[i] = changed
            if task == "next_palindrome" and i == 0 and type(changed) is list:
                args[0] = changed[:]
                for j in range(len(changed) // 2):
                    args[0][-j - 1] = args[0][j]
            key = json.dumps(args, separators=(",", ":"))
            if key in seen:
                continue
            seen.add(key)
            yield f"arg_{i}_{name}", args
            count += 1
            if count == 11:
                return


def invoke(task: str, args: list, reference: bool) -> dict:
    folder = "correct_python_programs" if reference else "python_programs"
    path = HERE / "upstream" / folder / f"{task}.py"
    start = time.perf_counter()
    try:
        proc = subprocess.run([sys.executable, "-I", "-S", "-c", CHILD, str(path), task],
                              input=json.dumps(args), text=True, capture_output=True,
                              timeout=0.5, check=False)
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


def check(task: str, candidates: list[tuple[str, object]]) -> list[dict]:
    seen = set()
    rows = []
    for origin, args in candidates:
        key = json.dumps(args, ensure_ascii=False, sort_keys=True)
        if key in seen:
            continue
        seen.add(key)
        row = {"origin": origin, "args": args, "valid": valid(task, args),
               "public_example": args in PUBLIC_EXAMPLES[task]}
        if row["valid"] and not row["public_example"]:
            expected = independent_answer(task, args)
            reference = invoke(task, args, True)
            row["reference"] = reference
            row["oracle_agrees"] = reference["status"] == "ok" and reference["value"] == expected
            if row["oracle_agrees"]:
                first = invoke(task, args, False)
                row["checked"] = first
                if first["status"] != "ok" or first["value"] != expected:
                    second = invoke(task, args, False)
                    row["repeat"] = second
                    row["confirmed_divergence"] = (first["status"] == second["status"] == "ok"
                                                   and first["value"] == second["value"])
                    row["stable_nonanswer_signal"] = (first["status"] != "ok" and first["status"] == second["status"])
        rows.append(row)
    return rows


def feedback(rows: list[dict]) -> str:
    observations = []
    for row in rows:
        record = {"args": row["args"], "valid": row["valid"]}
        if row.get("oracle_agrees"):
            record["reference"] = row["reference"]["value"]
            record["checked"] = row["checked"].get("value") if row["checked"]["status"] == "ok" else row["checked"]["status"]
        observations.append(record)
    return json.dumps(observations, ensure_ascii=False, separators=(",", ":"))[:2500]


def messages(task: str, stage: str, local_rows: list[dict] | None) -> list[dict[str, str]]:
    checked = (HERE / "upstream" / "python_programs" / f"{task}.py").read_text(encoding="utf-8")
    reference = (HERE / "upstream" / "correct_python_programs" / f"{task}.py").read_text(encoding="utf-8")
    content = (f"Задача {task}. Допустимые аргументы: {CONTRACTS[task]}\n"
               f"Эталон:\n{reference}\nПроверяемая программа:\n{checked}\n"
               "Предложи до 12 разных допустимых тестовых входов, на которых ответы могут разойтись. "
               "Каждый вход — JSON-массив позиционных аргументов. Не повторяй публичные примеры. "
               'Верни только JSON-объект {"inputs": [[аргументы], ...]} без Markdown.')
    if stage == "late_model_if_local_failed":
        content += "\nДешёвый локальный поиск не нашёл расхождения ответов. Его фактические результаты: " + feedback(local_rows or [])
    return [{"role": "system", "content": "Ты строишь допустимые тестовые входы для сравнения ответов двух программ. Соблюдай JSON и ограничения."},
            {"role": "user", "content": content}]


def parse_inputs(content: str) -> tuple[list, str | None, bool]:
    fenced = content.startswith("```json\n") and content.endswith("\n```")
    if fenced:
        content = content[len("```json\n"):-len("\n```")]
    try:
        value = json.loads(content)
        if type(value) is not dict or type(value.get("inputs")) is not list:
            raise ValueError("expected inputs array")
        return value["inputs"][:12], None, fenced
    except (json.JSONDecodeError, ValueError) as error:
        return [], f"{type(error).__name__}: {str(error)[:200]}", fenced


def run(task: str, stage: str) -> None:
    dest = HERE / "results" / f"{task}-{stage}.json"
    if dest.exists():
        raise FileExistsError(f"existing stage result; inspect before any rerun: {dest}")
    start = time.perf_counter()
    source_hashes = {folder: hashlib.sha256((HERE / "upstream" / folder / f"{task}.py").read_bytes()).hexdigest()
                     for folder in ("python_programs", "correct_python_programs")}
    result = {"schema_version": 1, "task": task, "stage": stage,
              "source_revision": PROTOCOL["source_revision"], "source_hashes": source_hashes,
              "protocol_sha256": hashlib.sha256((HERE / "protocol.json").read_bytes()).hexdigest(),
              "runner_sha256": hashlib.sha256((HERE / "run.py").read_bytes()).hexdigest()}
    if stage == "local_search":
        result["rows"] = check(task, list(local_candidates(task)))
        result["usage"] = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    else:
        local_path = HERE / "results" / f"{task}-local_search.json"
        local_rows = None
        if stage == "late_model_if_local_failed":
            local_rows = json.loads(local_path.read_text(encoding="utf-8"))["rows"]
            if any(row.get("confirmed_divergence") for row in local_rows):
                result.update({"skipped": "local_search_found_pair", "rows": [],
                               "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}})
        if "skipped" not in result:
            settings = ApiSettings.from_environment(ROOT)
            completion = OpenAIChatClient(settings).complete(messages(task, stage, local_rows),
                                                              max_tokens=1024, temperature=0)
            values, error, normalized = parse_inputs(completion.content)
            result.update({"api": settings.public_record(), "request_id": completion.request_id,
                           "usage": completion.usage, "api_seconds": completion.elapsed_seconds,
                           "response": completion.content, "parse_error": error,
                           "markdown_fence_removed": normalized,
                           "rows": check(task, [("model", value) for value in values])})
    result["wall_seconds"] = round(time.perf_counter() - start, 4)
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"task": task, "stage": stage, "skipped": result.get("skipped"),
                      "candidates": len(result["rows"]),
                      "valid": sum(row["valid"] for row in result["rows"]),
                      "confirmed_pair": any(row.get("confirmed_divergence") for row in result["rows"]),
                      "parse_error": result.get("parse_error"), "wall_seconds": result["wall_seconds"]},
                     ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", choices=PROTOCOL["tasks"], required=True)
    parser.add_argument("--stage", choices=PROTOCOL["per_task_stages"], required=True)
    args = parser.parse_args()
    run(args.task, args.stage)
