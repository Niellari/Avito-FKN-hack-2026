"""One-call comparison of ready inputs and bounded model-written generators."""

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
    "gcd": "Two nonnegative integers from 0 to 100, not both zero.",
    "levenshtein": "Two strings of length at most 6 over alphabet a,b,c.",
    "kth": "Nonempty list of at most 10 integers in [-10,10], and rank k with 0 <= k < len(list).",
    "sieve": "One positive integer upper bound from 1 to 50.",
}
PUBLIC_EXAMPLES = {"gcd": [[35, 21]], "levenshtein": [["electron", "neutron"]]}


def valid(task: str, args: object) -> bool:
    if type(args) is not list:
        return False
    if task == "gcd":
        return (len(args) == 2 and all(type(x) is int and 0 <= x <= 100 for x in args)
                and any(args))
    if task == "levenshtein":
        return (len(args) == 2 and all(type(x) is str and len(x) <= 6
                                       and set(x) <= set("abc") for x in args))
    if task == "kth":
        return (len(args) == 2 and type(args[0]) is list and 1 <= len(args[0]) <= 10
                and all(type(x) is int and -10 <= x <= 10 for x in args[0])
                and type(args[1]) is int and 0 <= args[1] < len(args[0]))
    if task == "sieve":
        return len(args) == 1 and type(args[0]) is int and 1 <= args[0] <= 50
    raise ValueError(task)


def independent_answer(task: str, args: list):
    if task == "gcd":
        return math.gcd(*args)
    if task == "levenshtein":
        left, right = args
        row = list(range(len(right) + 1))
        for i, char in enumerate(left, 1):
            next_row = [i]
            for j, other in enumerate(right, 1):
                next_row.append(min(row[j] + 1, next_row[-1] + 1, row[j - 1] + (char != other)))
            row = next_row
        return row[-1]
    if task == "kth":
        return sorted(args[0])[args[1]]
    if task == "sieve":
        return [n for n in range(2, args[0] + 1)
                if all(n % d for d in range(2, math.isqrt(n) + 1))]
    raise ValueError(task)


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


def prompt(task: str, arm: str) -> list[dict[str, str]]:
    checked = (HERE / "upstream" / "python_programs" / f"{task}.py").read_text(encoding="utf-8")
    reference = (HERE / "upstream" / "correct_python_programs" / f"{task}.py").read_text(encoding="utf-8")
    base = (f"Задача {task}. Допустимые аргументы: {CONTRACTS[task]}\n"
            f"Эталон:\n{reference}\nПроверяемая программа:\n{checked}\n"
            "Предложи разные допустимые тестовые входы, на которых ответы могут разойтись. "
            "Каждый вход — JSON-массив позиционных аргументов функции. Не используй публичные примеры из описания. "
            "Верни только один JSON-объект без Markdown. Максимум 12 входов.")
    if arm == "ready_inputs":
        format_rule = 'Формат: {"inputs": [[аргументы], ...]}. Запиши готовые конкретные входы.'
    else:
        format_rule = ('Формат: {"code": "def generate():\\n    ..."}. '
                       'Функция generate() должна yield-ить массивы аргументов. '
                       'Разрешены только for/range (до 100 шагов), if, присваивание простому имени, '
                       'целые и строковые литералы, списки/кортежи, +, -, *, %, сравнения, '
                       'вызовы range/abs/min/max. Нельзя использовать import, обращения к атрибутам, '
                       'индексацию, comprehension и другие вызовы.')
    return [{"role": "system", "content": "Ты строишь допустимые тестовые входы. Соблюдай формат JSON и ограничения задачи."},
            {"role": "user", "content": base + "\n" + format_rule}]


def parse_candidates(content: str, arm: str) -> tuple[list, str | None]:
    try:
        payload = json.loads(content)
        if type(payload) is not dict:
            raise ValueError("expected JSON object")
        if arm == "ready_inputs":
            values = payload["inputs"]
            if type(values) is not list:
                raise ValueError("inputs must be a list")
            return values[:12], None
        code = payload["code"]
        if type(code) is not str:
            raise ValueError("code must be a string")
        proc = subprocess.run([sys.executable, "-I", "-S", str(HERE / "safe_generator.py")],
                              input=code, text=True, capture_output=True, timeout=2, check=False)
        if proc.returncode:
            raise ValueError(proc.stderr.strip().splitlines()[-1] if proc.stderr.strip() else "generator failed")
        values = json.loads(proc.stdout)
        if type(values) is not list:
            raise ValueError("generator did not produce a list")
        return values[:12], None
    except (KeyError, ValueError, subprocess.TimeoutExpired, json.JSONDecodeError) as error:
        return [], f"{type(error).__name__}: {str(error)[:200]}"


def run(task: str, arm: str) -> None:
    start = time.perf_counter()
    source_hashes = {}
    for folder in ("python_programs", "correct_python_programs"):
        source_hashes[folder] = hashlib.sha256((HERE / "upstream" / folder / f"{task}.py").read_bytes()).hexdigest()
    messages = prompt(task, arm)
    settings = ApiSettings.from_environment(ROOT)
    completion = OpenAIChatClient(settings).complete(messages, max_tokens=1024, temperature=0)
    candidates, parse_error = parse_candidates(completion.content, arm)
    rows = []
    seen = set()
    for args in candidates:
        key = json.dumps(args, ensure_ascii=False, sort_keys=True)
        if key in seen:
            continue
        seen.add(key)
        row = {"args": args, "valid": valid(task, args), "public_example": args in PUBLIC_EXAMPLES.get(task, [])}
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
                    row["stable_nonanswer_signal"] = (first["status"] != "ok" and second["status"] == first["status"])
        rows.append(row)
    result = {"schema_version": 1, "task": task, "arm": arm,
              "protocol_sha256": hashlib.sha256((HERE / "protocol.json").read_bytes()).hexdigest(),
              "runner_sha256": hashlib.sha256((HERE / "run.py").read_bytes()).hexdigest(),
              "safe_generator_sha256": hashlib.sha256((HERE / "safe_generator.py").read_bytes()).hexdigest(),
              "source_hashes": source_hashes, "source_revision": PROTOCOL["source_revision"],
              "api": settings.public_record(), "request_id": completion.request_id,
              "usage": completion.usage, "api_seconds": completion.elapsed_seconds,
              "response": completion.content, "parse_error": parse_error,
              "wall_seconds": round(time.perf_counter() - start, 4), "rows": rows}
    dest = HERE / "results" / f"{task}-{arm}.json"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"task": task, "arm": arm, "returned": len(candidates), "valid": sum(r["valid"] for r in rows),
                      "confirmed_pair": any(r.get("confirmed_divergence") for r in rows),
                      "parse_error": parse_error, "api_seconds": result["api_seconds"],
                      "wall_seconds": result["wall_seconds"]}, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", choices=PROTOCOL["tasks"], required=True)
    parser.add_argument("--arm", choices=PROTOCOL["arms"], required=True)
    args = parser.parse_args()
    run(args.task, args.arm)
