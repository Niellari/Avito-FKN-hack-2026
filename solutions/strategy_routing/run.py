"""Paired fixed-allocation and LLM-routing comparison on pinned stdin tasks."""

from __future__ import annotations

import argparse
from dataclasses import replace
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

PROTOCOL = json.loads((HERE / "protocol.json").read_text(encoding="utf-8"))
TASKS = PROTOCOL["frozen_rows"]
STRATEGIES = PROTOCOL["strategies"]


def parse(task: str, data: str):
    lines = data.splitlines()
    try:
        t = int(lines[0])
        if not 1 <= t <= (1000 if task == "subarrays" else 10000):
            return None
        pos, cases = 1, []
        for _ in range(t):
            if task == "pizza":
                n = int(lines[pos])
                if not 1 <= n <= 10**16:
                    return None
                cases.append(n)
                pos += 1
            elif task == "coins_rows":
                m = int(lines[pos])
                top = list(map(int, lines[pos + 1].split()))
                bottom = list(map(int, lines[pos + 2].split()))
                if not 1 <= m <= 100_000 or len(top) != m or len(bottom) != m:
                    return None
                if any(not 1 <= x <= 10_000 for x in top + bottom):
                    return None
                cases.append([top, bottom])
                pos += 3
            else:
                n, k = map(int, lines[pos].split())
                arr = list(map(int, lines[pos + 1].split()))
                if not 1 <= k <= n <= 100_000 or len(arr) != n or len(set(arr)) != n:
                    return None
                if any(abs(x) > 10**9 for x in arr):
                    return None
                cases.append([k, arr])
                pos += 2
        if pos != len(lines):
            return None
        if task == "coins_rows" and sum(len(c[0]) for c in cases) > 100_000:
            return None
        if task == "subarrays" and sum(len(c[1]) for c in cases) > 300_000:
            return None
        return cases
    except (IndexError, ValueError, TypeError):
        return None


def render(task: str, case) -> str:
    if task == "pizza":
        return f"1\n{case}\n"
    if task == "coins_rows":
        top, bottom = case
        return f"1\n{len(top)}\n{' '.join(map(str, top))}\n{' '.join(map(str, bottom))}\n"
    k, arr = case
    return f"1\n{len(arr)} {k}\n{' '.join(map(str, arr))}\n"


def pizza_answer(n: int) -> int:
    return 5 * max(3, (n + 1) // 2)


def coin_rows_answer(rows: list[list[int]]) -> int:
    top, bottom = rows
    m = len(top)
    best = None
    for alice_down in range(m):
        visited = {(0, j) for j in range(alice_down + 1)} | {(1, j) for j in range(alice_down, m)}
        worst = 0
        for bob_down in range(m):
            path = [(0, j) for j in range(bob_down + 1)] + [(1, j) for j in range(bob_down, m)]
            worst = max(worst, sum(rows[i][j] for i, j in path if (i, j) not in visited))
        best = worst if best is None else min(best, worst)
    return best


def subarrays_answer(case) -> str:
    k, arr = case
    target = sorted(arr)
    for cuts in itertools.combinations(range(1, len(arr)), k - 1):
        bounds = (0, *cuts, len(arr))
        pieces = [arr[bounds[i]:bounds[i + 1]] for i in range(len(bounds) - 1)]
        if list(itertools.chain.from_iterable(sorted(pieces, key=lambda part: part[0]))) == target:
            return "YES"
    return "NO"


def oracle_agrees(task: str, cases, output: str) -> bool:
    tokens = output.upper().split()
    if len(tokens) != len(cases):
        return False
    if task == "subarrays":
        return tokens == [subarrays_answer(case) for case in cases]
    try:
        numbers = list(map(int, tokens))
    except ValueError:
        return False
    expected = ([pizza_answer(n) for n in cases] if task == "pizza"
                else [coin_rows_answer(rows) for rows in cases])
    return numbers == expected


def make_case(task: str, strategy: str, j: int, seeds: list, rng: random.Random):
    if task == "pizza":
        if strategy == "boundary":
            return j + 1
        if strategy == "mutation":
            base = seeds[j % len(seeds)]
            delta = (j // len(seeds) + 1) * (-1 if j % 2 else 1)
            return max(1, min(10**16, base + delta))
        if strategy == "random":
            return rng.choice([1, 2, 6, 7, 10**16]) if rng.random() < 0.25 else rng.randint(1, 10**16)
        return 10**16 - j if j % 2 else 10**12 + j
    if task == "coins_rows":
        if strategy == "boundary":
            m = 1 + j % 8
            high = j // 8 % 2 == 0
            hi, lo = 10_000 - j // 16, 1 + j // 16
            top = [hi if (i + j) % 2 == high else lo for i in range(m)]
            bottom = [lo if (i + j) % 2 == high else hi for i in range(m)]
            return [top, bottom]
        if strategy == "mutation":
            top, bottom = seeds[j % len(seeds)]
            rows = [top.copy(), bottom.copy()]
            row = (j // len(seeds)) % 2
            pos = (j // (2 * len(seeds))) % len(rows[row])
            delta = (j // (2 * len(seeds) * len(rows[row])) + 1) * (-1 if j % 2 else 1)
            rows[row][pos] = max(1, min(10_000, rows[row][pos] + delta))
            return rows
        if strategy == "random":
            m = rng.randint(1, 8)
            values = lambda: rng.choice([1, 10_000]) if rng.random() < 0.2 else rng.randint(1, 10_000)
            return [[values() for _ in range(m)] for _ in range(2)]
        m = 10 + j % 11
        return [[1 + ((i * (j + 1) + row * 997) % 10_000) for i in range(m)] for row in range(2)]
    if strategy == "boundary":
        n = 1 + j % 8
        k = [1, n, max(1, n // 2), max(1, n - 1)][j // 8 % 4]
        arr = list(range(n))
        if j % 3 == 1:
            arr.reverse()
        elif j % 3 == 2:
            arr = arr[1:] + arr[:1]
        return [k, arr]
    if strategy == "mutation":
        k, values = seeds[j % len(seeds)]
        arr = [x + j // len(seeds) + 1 for x in values]
        if len(arr) > 1 and j % 4 == 0:
            arr[0], arr[-1] = arr[-1], arr[0]
        return [max(1, min(len(arr), k + (j % 3) - 1)), arr]
    if strategy == "random":
        n = rng.randint(1, 8)
        return [rng.randint(1, n), rng.sample(range(-20, 21), n)]
    n = 8 + j % 2
    arr = list(range(n))
    rng.shuffle(arr)
    arr = [x + 1000 * (j + 1) for x in arr]
    return [1 + j % n, arr]


def pools(task: str, seeds: list, public_input: str) -> dict[str, list[dict]]:
    seen = {public_input, *(render(task, case) for case in seeds)}
    output = {}
    for strategy in STRATEGIES:
        rng = random.Random(PROTOCOL["random_seed"] + TASKS[task] * 10 + STRATEGIES.index(strategy))
        rows = []
        for j in range(5000):
            case = make_case(task, strategy, j, seeds, rng)
            data = render(task, case)
            if data in seen or parse(task, data) is None:
                continue
            seen.add(data)
            rows.append({"label": f"{strategy}_{j}", "stdin": data})
            if len(rows) == 32:
                break
        if len(rows) != 32:
            raise RuntimeError(f"Only {len(rows)} unique {strategy} candidates for {task}")
        output[strategy] = rows
    return output


def evaluate(task: str, data: str, folder: Path) -> dict:
    cases = parse(task, data)
    assert cases is not None
    reference = invoke(folder / "reference.py", data)
    reference["oracle_agrees"] = reference["status"] == "ok" and oracle_agrees(task, cases, reference["stdout"])
    result = {"stdin": data, "valid": True, "reference": reference}
    if reference["oracle_agrees"]:
        checked = invoke(folder / "checked.py", data)
        checked["correct"] = checked["status"] == "ok" and oracle_agrees(task, cases, checked["stdout"])
        result["checked"] = checked
        if checked["status"] != "ok" or not checked["correct"]:
            repeat = invoke(folder / "checked.py", data)
            result["repeat"] = repeat
            result["confirmed_answer_divergence"] = (checked["status"] == "ok" and repeat["status"] == "ok"
                                                      and not checked["correct"] and checked["stdout"] == repeat["stdout"])
            result["stable_runtime_failure"] = (checked["status"] != "ok" and repeat["status"] == checked["status"])
    return result


def select_messages(task: str, manifest: dict, folder: Path, probes: dict[str, dict]) -> list[dict[str, str]]:
    observations = [{"strategy": strategy, "valid": row["valid"],
                     "reference": row["reference"]["stdout"] if row["reference"]["status"] == "ok" else row["reference"]["status"],
                     "checked": row.get("checked", {}).get("stdout", row.get("checked", {}).get("status")),
                     "confirmed_answer_divergence": bool(row.get("confirmed_answer_divergence"))}
                    for strategy, row in probes.items()]
    strategies = ("boundary: small or limit-adjacent valid values; mutation: one valid edit of a public-example case; "
                  "random: fresh valid values; scale: larger but still oracle-checkable valid values.")
    prompt = (f"Task {task}: {manifest['name']}\n{manifest['description']}\n"
              f"Reference program:\n{(folder / 'reference.py').read_text(encoding='utf-8')}\n"
              f"Checked program:\n{(folder / 'checked.py').read_text(encoding='utf-8')}\n"
              f"Available strategies: {strategies}\nActual one-input probe outcomes: "
              f"{json.dumps(observations, ensure_ascii=False)}\n"
              'Choose exactly one strategy for the next 28 valid inputs. Return only JSON '
              '{"strategy":"boundary|mutation|random|scale","reason":"short reason"}.')
    return [{"role": "system", "content": "Choose a portable input-generation strategy to find answer divergences. Use the observed outcomes, not hidden tests."},
            {"role": "user", "content": prompt}]


def parse_choice(content: str) -> tuple[str | None, str | None, str | None]:
    raw = content.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw).strip()
    try:
        value = json.loads(raw)
        if type(value) is not dict or value.get("strategy") not in STRATEGIES:
            raise ValueError("unknown strategy")
        return value["strategy"], str(value.get("reason", ""))[:500], None
    except (json.JSONDecodeError, ValueError) as error:
        return None, None, f"{type(error).__name__}: {str(error)[:200]}"


def run(task: str) -> None:
    started = time.perf_counter()
    dest = HERE / "results" / f"{task}.json"
    if dest.exists():
        raise FileExistsError(f"Existing result; inspect before rerun: {dest}")
    folder = HERE / "upstream" / task
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    seeds = parse(task, manifest["public_input"])
    assert seeds is not None and oracle_agrees(task, seeds, manifest["public_output"])
    candidates = pools(task, seeds, manifest["public_input"])
    hashes = {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in
              (("protocol", HERE / "protocol.json"), ("runner", HERE / "run.py"),
               ("manifest", folder / "manifest.json"), ("reference", folder / "reference.py"),
               ("checked", folder / "checked.py"))}
    pre_path = HERE / "results" / f"{task}-preprobes.json"
    if pre_path.exists():
        pre = json.loads(pre_path.read_text(encoding="utf-8"))
        if pre["source_sha256"] != hashes or pre["candidate_pools"] != candidates:
            raise RuntimeError("Preprobes were made with different source or candidate pool")
        probes = pre["probes"]
    else:
        probes = {strategy: evaluate(task, candidates[strategy][0]["stdin"], folder) for strategy in STRATEGIES}
        pre_path.parent.mkdir(exist_ok=True)
        pre_path.write_text(json.dumps({"task": task, "source_sha256": hashes, "candidate_pools": candidates,
                                        "probes": probes}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    cache = {row["stdin"]: row for row in probes.values()}
    settings = replace(ApiSettings.from_environment(ROOT), timeout_seconds=30.0, max_attempts=1)
    completion = OpenAIChatClient(settings).complete(select_messages(task, manifest, folder, probes),
                                                      max_tokens=PROTOCOL["budget"]["max_completion_tokens"],
                                                      temperature=0)
    choice, reason, parse_error = parse_choice(completion.content)
    def checked_rows(keys):
        rows = []
        for strategy, index in keys:
            entry = candidates[strategy][index]
            data = entry["stdin"]
            if data not in cache:
                cache[data] = evaluate(task, data, folder)
            rows.append({"strategy": strategy, "index": index, "label": entry["label"], "result": cache[data]})
        return rows
    common = [(strategy, 0) for strategy in STRATEGIES]
    fixed_keys = common + [(strategy, i) for i in range(1, 8) for strategy in STRATEGIES]
    routed_keys = common + ([(choice, i) for i in range(1, 29)] if choice else fixed_keys[4:])
    fixed = checked_rows(fixed_keys)
    routed = checked_rows(routed_keys)
    output = {"schema_version": 1, "task": task, "revision": PROTOCOL["revision"],
              "row_index": TASKS[task], "source_sha256": hashes, "candidate_pools": candidates,
              "probes": probes, "api": settings.public_record(), "request_id": completion.request_id,
              "usage": completion.usage, "api_seconds": completion.elapsed_seconds,
              "model_response": completion.content, "choice": choice, "reason": reason,
              "parse_error": parse_error, "fallback_to_fixed": choice is None,
              "fixed": fixed, "routed": routed, "unique_program_checks": len(cache),
              "wall_seconds": round(time.perf_counter() - started, 4)}
    dest.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary = {"task": task, "choice": choice, "parse_error": parse_error,
               "checks_per_arm": [len(fixed), len(routed)], "unique_program_checks": len(cache),
               "oracle_agrees": sum(row["reference"]["oracle_agrees"] for row in cache.values()),
               "fixed_confirmed_inputs": sum(bool(row["result"].get("confirmed_answer_divergence")) for row in fixed),
               "routed_confirmed_inputs": sum(bool(row["result"].get("confirmed_answer_divergence")) for row in routed),
               "usage": completion.usage.get("total_tokens"), "wall_seconds": output["wall_seconds"]}
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", choices=sorted(TASKS), required=True)
    run(parser.parse_args().task)
