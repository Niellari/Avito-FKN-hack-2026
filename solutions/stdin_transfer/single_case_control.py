"""Post-primary diagnostic: randomize one component of the public example."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import random
import time

from run import HERE, TASKS, check, invoke, parse, render, valid


DIAGNOSTIC = json.loads((HERE / "single_case_control.json").read_text(encoding="utf-8"))


def alter(task: str, seed: list, index: int, rng: random.Random) -> list:
    cases = seed.copy()
    if task == "coins":
        boundaries = [1, 2, 3, 4, 5, 10, 31, 32, 999_999_999, 1_000_000_000]
        cases[index] = rng.choice(boundaries) if rng.random() < 0.5 else rng.randint(1, 1_000_000_000)
    elif task == "story":
        words = cases[index].copy()
        word_index = rng.randrange(len(words))
        words[word_index] = "".join(rng.choices("abcde", k=len(words[word_index])))
        cases[index] = words
    else:
        cases[index] = "".join(rng.choices("abcdefghijklmnopqrstuvwxyz", k=len(cases[index])))
    return cases


def run(task: str):
    started = time.perf_counter()
    folder = HERE / "upstream" / task
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    seed = parse(task, manifest["public_input"])
    primary_path = HERE / "results" / f"{task}.json"
    primary = json.loads(primary_path.read_text(encoding="utf-8"))
    mutations = [row for row in primary["records"] if row["arm"] == "mutation"]
    seen = {manifest["public_input"], *(row["stdin"] for row in mutations)}
    rng = random.Random(DIAGNOSTIC["random_seed"] + TASKS[task])
    records = []
    for number in range(len(mutations)):
        case_index = number % len(seed)
        for _ in range(1000):
            cases = alter(task, seed, case_index, rng)
            data = render(task, cases)
            if valid(task, cases) and data not in seen:
                seen.add(data)
                break
        else:
            raise RuntimeError(f"Could not find new valid input #{number + 1}")
        ref = invoke(folder / "reference.py", data)
        ref["check"] = check(task, cases, ref["stdout"]) if ref["status"] == "ok" else None
        row = {"stdin": data, "case_index": case_index, "valid": True, "reference": ref,
               "oracle_agrees": ref["status"] == "ok" and ref["check"]["correct"]}
        if row["oracle_agrees"]:
            trial = invoke(folder / "checked.py", data)
            trial["check"] = check(task, cases, trial["stdout"]) if trial["status"] == "ok" else None
            row["checked"] = trial
            if trial["status"] != "ok" or not trial["check"]["correct"]:
                repeat = invoke(folder / "checked.py", data)
                repeat["check"] = check(task, cases, repeat["stdout"]) if repeat["status"] == "ok" else None
                row["repeat"] = repeat
                row["confirmed_answer_divergence"] = (trial["status"] == "ok" and repeat["status"] == "ok"
                                                      and not trial["check"]["correct"]
                                                      and trial["stdout"] == repeat["stdout"])
                row["stable_runtime_failure"] = (trial["status"] != "ok" and trial["status"] == repeat["status"])
        records.append(row)
    hashes = {label: hashlib.sha256(path.read_bytes()).hexdigest() for label, path in
              (("diagnostic", HERE / "single_case_control.json"), ("runner", HERE / "single_case_control.py"),
               ("primary", primary_path), ("reference", folder / "reference.py"), ("checked", folder / "checked.py"))}
    output = {"schema_version": 1, "task": task, "kind": "post_primary_single_case_diagnostic",
              "revision": primary["revision"], "source_sha256": hashes,
              "llm_calls": 0, "llm_tokens": 0,
              "wall_seconds": round(time.perf_counter() - started, 4), "records": records}
    dest = HERE / "results" / f"{task}-single-case.json"
    dest.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"task": task, "checks": len(records),
                      "oracle_agrees": sum(r["oracle_agrees"] for r in records),
                      "confirmed_answer_divergences": sum(bool(r.get("confirmed_answer_divergence")) for r in records),
                      "stable_runtime_failures": sum(bool(r.get("stable_runtime_failure")) for r in records),
                      "wall_seconds": output["wall_seconds"]}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", choices=sorted(TASKS), required=True)
    run(parser.parse_args().task)
