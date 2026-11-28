"""Compare general mutations and valid random inputs on pinned stdin tasks."""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import time


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from solutions.transfer_mutations.run import edits  # noqa: E402

PROTOCOL = json.loads((HERE / "protocol.json").read_text(encoding="utf-8"))
TASKS = PROTOCOL["frozen_rows"]


def parse(task: str, source: str):
    lines = source.splitlines()
    t = int(lines[0])
    pos = 1
    cases = []
    for _ in range(t):
        if task == "coins":
            cases.append(int(lines[pos]))
            pos += 1
        elif task == "story":
            n = int(lines[pos])
            cases.append(lines[pos + 1:pos + n + 1])
            pos += n + 1
        else:
            n = int(lines[pos])
            cases.append(lines[pos + 1])
            assert len(cases[-1]) == n
            pos += 2
    assert pos == len(lines)
    return cases


def valid(task: str, cases) -> bool:
    if not isinstance(cases, list) or not 1 <= len(cases) <= (5000 if task == "story" else 1000 if task == "permutation" else 10000):
        return False
    if task == "coins":
        return all(type(n) is int and 1 <= n <= 1_000_000_000 for n in cases)
    if task == "story":
        return (sum(len(words) for words in cases) <= 200_000
                and sum(map(len, itertools.chain.from_iterable(cases))) <= 400_000
                and all(type(words) is list and 1 <= len(words) <= 10
                        and all(type(w) is str and 1 <= len(w) <= 20 and set(w) <= set("abcde") for w in words)
                        for words in cases))
    return all(type(s) is str and 1 <= len(s) <= 40 and s.isascii() and s.islower() for s in cases)


def render(task: str, cases) -> str:
    lines = [str(len(cases))]
    for case in cases:
        if task == "coins":
            lines.append(str(case))
        elif task == "story":
            lines.extend([str(len(case)), *case])
        else:
            lines.extend([str(len(case)), case])
    return "\n".join(lines) + "\n"


def story_answer(words: list[str]) -> int:
    best = 0
    for mask in range(1, 1 << len(words)):
        selected = [word for i, word in enumerate(words) if mask & (1 << i)]
        joined = "".join(selected)
        if any(2 * joined.count(letter) > len(joined) for letter in "abcde"):
            best = max(best, len(selected))
    return best


def check(task: str, cases, output: str) -> dict:
    try:
        values = list(map(int, output.split()))
    except ValueError:
        return {"valid_output": False, "correct": False, "reason": "nonnumeric"}
    expected_count = len(cases) * (2 if task == "coins" else 1)
    if len(values) != expected_count:
        return {"valid_output": False, "correct": False, "reason": "output_count"}
    if task == "coins":
        answers = [(c1 >= 0 and c2 >= 0 and c1 + 2 * c2 == n
                    and abs(c1 - c2) == int(n % 3 != 0))
                   for n, c1, c2 in zip(cases, values[::2], values[1::2])]
    elif task == "story":
        answers = [value == story_answer(words) for words, value in zip(cases, values)]
    else:
        answers = [value == sum(a != b for a, b in zip(s, sorted(s)))
                   for s, value in zip(cases, values)]
    return {"valid_output": True, "correct": all(answers), "case_correct": answers}


def mutate(task: str, seed):
    streams = [(i, iter(edits(case))) for i, case in enumerate(seed)]
    seen = {render(task, seed)}
    count = 0
    while streams and count < PROTOCOL["max_mutations"]:
        remaining = []
        for i, stream in streams:
            for label, changed in stream:
                cases = seed.copy()
                cases[i] = changed
                if not valid(task, cases):
                    continue
                data = render(task, cases)
                if data in seen:
                    continue
                seen.add(data)
                count += 1
                yield f"case_{i}_{label}", cases
                remaining.append((i, stream))
                break
            if count >= PROTOCOL["max_mutations"]:
                break
        streams = remaining


def random_cases(task: str, seed, rng: random.Random):
    if task == "coins":
        choices = [1, 2, 3, 4, 5, 10, 31, 32, 999_999_999, 1_000_000_000]
        return [rng.choice(choices) if rng.random() < 0.5 else rng.randint(1, 1_000_000_000) for _ in seed]
    if task == "story":
        return [["".join(rng.choices("abcde", k=len(word))) for word in words] for words in seed]
    return ["".join(rng.choices("abcdefghijklmnopqrstuvwxyz", k=len(s))) for s in seed]


def invoke(path: Path, data: str) -> dict:
    start = time.perf_counter()
    env = {"PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
    if os.name == "nt":
        env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", "C:\\Windows")
    try:
        with tempfile.TemporaryDirectory() as temp:
            p = subprocess.run([sys.executable, "-I", "-S", str(path)], input=data,
                               text=True, encoding="utf-8", capture_output=True,
                               cwd=temp, env=env, timeout=PROTOCOL["timeout_seconds"])
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "seconds": round(time.perf_counter() - start, 4)}
    return {"status": "ok" if p.returncode == 0 else "error",
            "stdout": p.stdout[:10000], "stderr_tail": p.stderr[-400:],
            "seconds": round(time.perf_counter() - start, 4)}


def run(task: str):
    started = time.perf_counter()
    folder = HERE / "upstream" / task
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    seed = parse(task, manifest["public_input"])
    assert valid(task, seed)
    reference = folder / "reference.py"
    checked = folder / "checked.py"
    records = []
    candidates = [("replay", "public_example", seed)]
    candidates.extend(("mutation", label, cases) for label, cases in mutate(task, seed))
    mutation_count = len(candidates) - 1
    rng = random.Random(PROTOCOL["random_seed"] + TASKS[task])
    seen_random = {render(task, seed)}
    while len(seen_random) - 1 < min(mutation_count, PROTOCOL["max_random_inputs"]):
        cases = random_cases(task, seed, rng)
        data = render(task, cases)
        if data not in seen_random:
            assert valid(task, cases)
            seen_random.add(data)
            candidates.append(("random", f"random_{len(seen_random)-1}", cases))
    for arm, label, cases in candidates:
        data = render(task, cases)
        ref = invoke(reference, data)
        ref["check"] = check(task, cases, ref["stdout"]) if ref["status"] == "ok" else None
        result = {"arm": arm, "label": label, "stdin": data, "valid": valid(task, cases),
                  "reference": ref, "oracle_agrees": ref["status"] == "ok" and ref["check"]["correct"]}
        if result["oracle_agrees"]:
            trial = invoke(checked, data)
            trial["check"] = check(task, cases, trial["stdout"]) if trial["status"] == "ok" else None
            result["checked"] = trial
            if trial["status"] != "ok" or not trial["check"]["correct"]:
                repeat = invoke(checked, data)
                repeat["check"] = check(task, cases, repeat["stdout"]) if repeat["status"] == "ok" else None
                result["repeat"] = repeat
                result["confirmed_answer_divergence"] = (trial["status"] == "ok" and repeat["status"] == "ok"
                                                          and not trial["check"]["correct"]
                                                          and repeat["stdout"] == trial["stdout"])
                result["stable_runtime_failure"] = (trial["status"] != "ok" and repeat["status"] == trial["status"])
        records.append(result)
    hashes = {label: hashlib.sha256(path.read_bytes()).hexdigest() for label, path in
              (("protocol", HERE / "protocol.json"), ("runner", HERE / "run.py"),
               ("mutator", HERE.parent / "transfer_mutations" / "run.py"),
               ("reference", reference), ("checked", checked), ("manifest", folder / "manifest.json"))}
    output = {"schema_version": 1, "task": task, "source": "deepmind/code_contests",
              "revision": PROTOCOL["revision"], "row_index": TASKS[task], "source_sha256": hashes,
              "python": sys.version.split()[0], "llm_calls": 0, "llm_tokens": 0,
              "wall_seconds": round(time.perf_counter() - started, 4), "records": records}
    dest = HERE / "results" / f"{task}.json"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary = {"task": task, "wall_seconds": output["wall_seconds"]}
    for arm in ("replay", "mutation", "random"):
        rows = [r for r in records if r["arm"] == arm]
        summary[arm] = {"checks": len(rows), "oracle_agrees": sum(r["oracle_agrees"] for r in rows),
                        "confirmed_answer_divergences": sum(bool(r.get("confirmed_answer_divergence")) for r in rows),
                        "stable_runtime_failures": sum(bool(r.get("stable_runtime_failure")) for r in rows)}
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", choices=sorted(TASKS), required=True)
    run(parser.parse_args().task)
