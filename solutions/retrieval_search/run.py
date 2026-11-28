"""Compare four context modes on new public stdin program pairs."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import replace
import hashlib
import json
import math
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
CARDS = json.loads((HERE / "cards.json").read_text(encoding="utf-8"))
TRAINING_PATHS = {
    "pizza": ROOT / "solutions" / "strategy_routing" / "upstream" / "pizza" / "manifest.json",
    "subarrays": ROOT / "solutions" / "strategy_routing" / "upstream" / "subarrays" / "manifest.json",
    "dislike_threes": ROOT / "solutions" / "trace_feedback" / "upstream" / "dislike_threes" / "manifest.json",
    "opposite": ROOT / "solutions" / "trace_feedback" / "upstream" / "opposite" / "manifest.json",
}


def parse(task: str, data: str):
    lines = data.splitlines()
    try:
        t = int(lines[0])
        if not 1 <= t <= (1000 if task == "memory" else 10000):
            return None
        pos, cases = 1, []
        for _ in range(t):
            if task == "miracle":
                values = list(map(int, lines[pos].split()))
                if len(values) != 2 or not 1 <= values[0] <= values[1] <= 10**9:
                    return None
                cases.append(values)
                pos += 1
            elif task == "memory":
                k = int(lines[pos])
                s = lines[pos + 1]
                if not 1 <= k <= 50 or len(s) != k or not set(s) <= set("123456789") or minimum_length(s) is None:
                    return None
                cases.append(s)
                pos += 2
            else:
                s = lines[pos]
                if not 1 <= len(s) <= 100000 or not set(s) <= {"0", "1"}:
                    return None
                cases.append(s)
                pos += 1
        if pos != len(lines):
            return None
        if task == "memory" and sum(map(len, cases)) > 10000:
            return None
        if task == "min_mex" and sum(map(len, cases)) > 100000:
            return None
        return cases
    except (IndexError, ValueError, TypeError):
        return None


def render(task: str, cases) -> str:
    lines = [str(len(cases))]
    for case in cases:
        if task == "miracle":
            lines.append(f"{case[0]} {case[1]}")
        elif task == "memory":
            lines.extend([str(len(case)), case])
        else:
            lines.append(case)
    return "\n".join(lines) + "\n"


def nonprime(n: int) -> bool:
    if n == 1:
        return True
    return any(n % d == 0 for d in range(2, math.isqrt(n) + 1))


def minimum_length(s: str):
    if any(nonprime(int(d)) for d in s):
        return 1
    if any(nonprime(int(s[i] + s[j])) for i in range(len(s)) for j in range(i + 1, len(s))):
        return 2
    return None


def check_output(task: str, cases, output: str) -> bool:
    tokens = output.split()
    if task == "memory":
        if len(tokens) != 2 * len(cases):
            return False
        for s, k_raw, answer in zip(cases, tokens[::2], tokens[1::2]):
            try:
                k = int(k_raw)
            except ValueError:
                return False
            chars = iter(s)
            if (k != minimum_length(s) or len(answer) != k or not answer.isdigit()
                    or "0" in answer or not all(char in chars for char in answer)
                    or not nonprime(int(answer))):
                return False
        return True
    try:
        values = list(map(int, tokens))
    except ValueError:
        return False
    if len(values) != len(cases):
        return False
    if task == "miracle":
        return all(v == min(r - l, (r - 1) // 2) for (l, r), v in zip(cases, values))
    return all(v == min(2, sum(s[i] == "0" and (i == 0 or s[i - 1] == "1")
                                    for i in range(len(s)))) for s, v in zip(cases, values))


def tokens(text: str) -> Counter[str]:
    return Counter(re.findall(r"[a-z0-9]+", text.lower()))


def retrieve(manifest: dict):
    docs = {name: json.loads(path.read_text(encoding="utf-8")) for name, path in TRAINING_PATHS.items()}
    assert all(docs[name]["row_index"] == PROTOCOL["training_rows"][name] for name in docs)
    assert all(docs[name]["row_index"] not in PROTOCOL["frozen_rows"].values() for name in docs)
    doc_counts = {name: tokens(doc["name"] + " " + doc["description"]) for name, doc in docs.items()}
    query = tokens(manifest["name"] + " " + manifest["description"])
    df = Counter(word for counts in doc_counts.values() for word in counts)
    weight = lambda word: math.log((len(docs) + 1) / (df[word] + 1)) + 1
    qnorm = math.sqrt(sum((count * weight(word)) ** 2 for word, count in query.items()))
    scores = {}
    for name, counts in doc_counts.items():
        norm = math.sqrt(sum((count * weight(word)) ** 2 for word, count in counts.items()))
        scores[name] = sum(query[word] * count * weight(word) ** 2 for word, count in counts.items()) / (qnorm * norm)
    similar = max(sorted(scores), key=lambda name: scores[name])
    alternatives = sorted(set(docs) - {similar})
    choice = hashlib.sha256((manifest["name"] + str(PROTOCOL["retrieval"]["random_seed"])).encode()).digest()[0]
    random_name = alternatives[choice % len(alternatives)]
    return docs, scores, similar, random_name


def context(task: str, arm: str, manifest: dict):
    docs, scores, similar, random_name = retrieve(manifest)
    name = random_name if arm == "random" else similar
    if arm == "none":
        return "", {"scores": scores, "selected": None}
    nwords = PROTOCOL["retrieval"]["context_words"]
    source = CARDS[name] if arm == "mechanism" else docs[name]["name"] + " " + docs[name]["description"]
    words = source.split()[:nwords]
    return " ".join(words), {"scores": scores, "selected": name, "context_words": len(words)}


def messages(task: str, arm: str, manifest: dict, folder: Path):
    extra, selection = context(task, arm, manifest)
    reference = (folder / "reference.py").read_text(encoding="utf-8")
    checked = (folder / "checked.py").read_text(encoding="utf-8")
    content = (f"Task: {manifest['name']}\n{manifest['description']}\n"
               f"Reference program:\n{reference}\nChecked program:\n{checked}\n"
               f"Known public input:\n{manifest['public_input']}\n"
               f"Reference public output:\n{manifest['public_output']}\n")
    if extra:
        label = "Verified training-task mechanism" if arm == "mechanism" else "Public description of a different training task"
        content += f"{label}:\n{extra}\n"
    content += ("Propose up to 12 different NEW valid full stdin strings likely to make the checked answer semantically wrong. "
                "Exclude the public example and its individual cases. Some tasks allow multiple correct outputs. "
                'Return only JSON {"inputs":["full stdin string", ...]} without explanations.')
    return ([{"role": "system", "content": "Generate valid test inputs to compare two programs. Follow the stated stdin constraints and JSON format."},
             {"role": "user", "content": content}], selection)


def parse_inputs(content: str):
    raw = content.strip()
    fenced = raw.startswith("```")
    if fenced:
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw).strip()
    try:
        value = json.loads(raw)
        bare = type(value) is list
        items = value if bare else value.get("inputs") if type(value) is dict else None
        if type(items) is not list:
            raise ValueError("expected inputs array")
        return items[:PROTOCOL["model"]["max_candidates"]], None, {"fence_removed": fenced, "bare_array": bare}
    except (json.JSONDecodeError, ValueError) as error:
        return [], f"{type(error).__name__}: {str(error)[:200]}", {"fence_removed": fenced}


def evaluate(task: str, value: object, public: set[str], folder: Path) -> dict:
    result = {"stdin": value, "valid": False}
    if type(value) is not str or len(value) > 10000:
        result["reason"] = "not_a_short_string"
        return result
    cases = parse(task, value)
    if cases is None:
        result["reason"] = "invalid_stdin"
        return result
    canonical = render(task, cases)
    if canonical in public:
        result["reason"] = "public_input_or_case"
        return result
    result.update(valid=True, canonical_stdin=canonical)
    ref = invoke(folder / "reference.py", canonical)
    ref["oracle_agrees"] = ref["status"] == "ok" and check_output(task, cases, ref["stdout"])
    result["reference"] = ref
    if ref["oracle_agrees"]:
        checked = invoke(folder / "checked.py", canonical)
        checked["correct"] = checked["status"] == "ok" and check_output(task, cases, checked["stdout"])
        result["checked"] = checked
        if not checked["correct"]:
            repeat = invoke(folder / "checked.py", canonical)
            result["repeat"] = repeat
            result["confirmed_answer_divergence"] = (checked["status"] == "ok" and repeat["status"] == "ok"
                                                      and repeat["stdout"] == checked["stdout"])
            result["stable_runtime_failure"] = checked["status"] != "ok" and repeat["status"] == checked["status"]
    return result


def run(task: str, arm: str) -> None:
    dest = HERE / "results" / f"{task}-{arm}.json"
    if dest.exists():
        raise FileExistsError(f"Existing result; inspect before rerun: {dest}")
    started = time.perf_counter()
    folder = HERE / "upstream" / task
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["row_index"] == PROTOCOL["frozen_rows"][task]
    cases = parse(task, manifest["public_input"])
    assert cases is not None and check_output(task, cases, manifest["public_output"])
    public = {render(task, cases), *(render(task, [case]) for case in cases)}
    hashes = {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in
              (("protocol", HERE / "protocol.json"), ("cards", HERE / "cards.json"),
               ("runner", HERE / "run.py"), ("manifest", folder / "manifest.json"),
               ("reference", folder / "reference.py"), ("checked", folder / "checked.py"),
               *((f"training_{name}", path) for name, path in TRAINING_PATHS.items()))}
    prompt, selection = messages(task, arm, manifest, folder)
    settings = replace(ApiSettings.from_environment(ROOT), timeout_seconds=30.0, max_attempts=1)
    completion = OpenAIChatClient(settings).complete(prompt, max_tokens=PROTOCOL["model"]["max_completion_tokens"],
                                                      temperature=0)
    inputs, parse_error, normalization = parse_inputs(completion.content)
    rows, seen = [], set()
    for value in inputs:
        if type(value) is str:
            parsed = parse(task, value)
            if parsed is not None:
                canonical = render(task, parsed)
                if canonical in seen:
                    rows.append({"stdin": value, "valid": True, "canonical_stdin": canonical, "duplicate_in_arm": True})
                    continue
        row = evaluate(task, value, public, folder)
        if row["valid"]:
            seen.add(row["canonical_stdin"])
        rows.append(row)
    output = {"schema_version": 1, "task": task, "arm": arm, "revision": PROTOCOL["revision"],
              "row_index": PROTOCOL["frozen_rows"][task], "source_sha256": hashes,
              "retrieval": selection, "prompt": prompt, "api": settings.public_record(),
              "request_id": completion.request_id, "usage": completion.usage,
              "api_seconds": completion.elapsed_seconds, "response": completion.content,
              "parse_error": parse_error, "normalization": normalization, "rows": rows,
              "wall_seconds": round(time.perf_counter() - started, 4)}
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"task": task, "arm": arm, "candidates": len(rows),
                      "valid": sum(r["valid"] for r in rows),
                      "oracle_agrees": sum(r.get("reference", {}).get("oracle_agrees", False) for r in rows),
                      "confirmed_answer_divergences": sum(bool(r.get("confirmed_answer_divergence")) for r in rows),
                      "parse_error": parse_error, "tokens": completion.usage.get("total_tokens"),
                      "wall_seconds": output["wall_seconds"]}, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", choices=sorted(PROTOCOL["frozen_rows"]), required=True)
    parser.add_argument("--arm", choices=PROTOCOL["arms"], required=True)
    args = parser.parse_args()
    run(args.task, args.arm)
