"""Compare direct full stdin with deterministic rendering of structured cases."""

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


def parse(task: str, data: str):
    lines = data.splitlines()
    try:
        if task == "dragon":
            n = int(lines[0])
            heroes = list(map(int, lines[1].split()))
            m = int(lines[2])
            dragons = [list(map(int, line.split())) for line in lines[3:]]
            if (not 2 <= n <= 200000 or len(heroes) != n or any(not 1 <= a <= 10**12 for a in heroes)
                    or not 1 <= m <= 200000 or len(dragons) != m
                    or any(len(row) != 2 or not 1 <= row[0] <= 10**12 or not 1 <= row[1] <= 10**18 for row in dragons)):
                return None
            return heroes, dragons
        t = int(lines[0])
        if not 1 <= t <= (1000 if task == "balanced" else 10000):
            return None
        pos, cases = 1, []
        for _ in range(t):
            if task == "balanced":
                n = int(lines[pos])
                s = lines[pos + 1]
                if not 1 <= n <= 50 or len(s) != n or not set(s) <= {"a", "b"}:
                    return None
                cases.append(s)
                pos += 2
            else:
                row = list(map(int, lines[pos].split()))
                if (len(row) != 4 or any(not 1 <= a <= 10**8 for a in row[:3])
                        or not 0 <= row[3] <= 10**8):
                    return None
                cases.append(row)
                pos += 1
        return cases if pos == len(lines) else None
    except (IndexError, ValueError, TypeError):
        return None


def render(task: str, cases) -> str:
    if task == "dragon":
        heroes, dragons = cases
        return (f"{len(heroes)}\n" + " ".join(map(str, heroes)) + f"\n{len(dragons)}\n"
                + "".join(f"{x} {y}\n" for x, y in dragons))
    lines = [str(len(cases))]
    for case in cases:
        if task == "balanced":
            lines.extend([str(len(case)), case])
        else:
            lines.append(" ".join(map(str, case)))
    return "\n".join(lines) + "\n"


def render_structured(task: str, value: object) -> str | None:
    if type(value) is not dict:
        return None
    if task == "dragon":
        heroes, dragons = value.get("heroes"), value.get("dragons")
        if (type(heroes) is not list or not 2 <= len(heroes) <= 30 or
                any(type(x) is not int for x in heroes) or type(dragons) is not list or
                not 1 <= len(dragons) <= 30 or any(type(row) is not list or len(row) != 2 or
                                                  any(type(x) is not int for x in row) for row in dragons)):
            return None
        return render(task, (heroes, dragons))
    cases = value.get("cases")
    if type(cases) is not list or not 1 <= len(cases) <= 3:
        return None
    if task == "balanced":
        if any(type(s) is not str for s in cases):
            return None
    elif any(type(row) is not list or len(row) != 4 or any(type(x) is not int for x in row) for row in cases):
        return None
    return render(task, cases)


def homework_possible(a: int, b: int, c: int, m: int) -> bool:
    total = a + b + c
    minimum = max(0, 2 * max(a, b, c) - total - 1)
    return minimum <= m <= total - 3


def check_output(task: str, cases, output: str) -> bool:
    values = output.split()
    if task == "balanced":
        if len(values) != 2 * len(cases):
            return False
        try:
            pairs = [(int(a), int(b)) for a, b in zip(values[::2], values[1::2])]
        except ValueError:
            return False
        for s, (l, r) in zip(cases, pairs):
            if (l, r) == (-1, -1):
                if any(s[i] != s[i - 1] for i in range(1, len(s))):
                    return False
            elif not 1 <= l <= r <= len(s) or s[l - 1:r].count("a") * 2 != r - l + 1:
                return False
        return True
    if task == "combinatorics":
        return len(values) == len(cases) and all(
            value.upper() == ("YES" if homework_possible(*case) else "NO") for case, value in zip(cases, values))
    heroes, dragons = cases
    if len(values) != len(dragons):
        return False
    try:
        given = list(map(int, values))
    except ValueError:
        return False
    total = sum(heroes)
    expected = [min(max(0, x - a) + max(0, y - (total - a)) for a in heroes) for x, y in dragons]
    return given == expected


def messages(task: str, arm: str, manifest: dict, folder: Path):
    reference = (folder / "reference.py").read_text(encoding="utf-8")
    checked = (folder / "checked.py").read_text(encoding="utf-8")
    content = (f"Task: {manifest['name']}\n{manifest['description']}\n"
               f"Reference program:\n{reference}\nChecked program:\n{checked}\n"
               f"Known public stdin:\n{manifest['public_input']}\nPublic output:\n{manifest['public_output']}\n"
               "Propose up to 12 different NEW valid inputs that may make the checked answer semantically wrong. "
               "Exclude the public example and its individual cases. Use 1-3 cases per candidate when the task has t cases. "
               "For dragon use 2-30 heroes and 1-30 dragons. Some tasks allow multiple correct outputs.\n")
    if arm == "full":
        content += 'Return only JSON {"inputs":["complete stdin including all count and length lines", ...]}; each string must run directly.'
    elif task == "balanced":
        content += 'Return only JSON {"inputs":[{"cases":["abba", "aabb"]}, ...]}. Each object is ONE candidate; provide just case strings. A local renderer inserts t and n lines.'
    elif task == "combinatorics":
        content += 'Return only JSON {"inputs":[{"cases":[[2,2,1,0],[1,1,1,1]]}, ...]}. Each object is ONE candidate; each inner list is [a,b,c,m]. A local renderer inserts t and lines.'
    else:
        content += 'Return only JSON {"inputs":[{"heroes":[3,6,2,3],"dragons":[[3,12],[7,9]]}, ...]}. Each object is ONE candidate; a local renderer inserts n, m and lines.'
    return [{"role": "system", "content": "Generate valid test cases for two programs. Follow the stated constraints and requested JSON contract."},
            {"role": "user", "content": content}]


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


def evaluate(task: str, value: object, arm: str, public: set[str], folder: Path) -> dict:
    row = {"candidate": value, "valid": False}
    if arm == "full" and type(value) is dict and set(value) == {"input"} and type(value["input"]) is str:
        text = value["input"]
        row["normalization"] = "single_input_field"
    else:
        text = value if arm == "full" else render_structured(task, value)
    if type(text) is not str or len(text) > 10000:
        row["reason"] = "not_a_short_renderable_input"
        return row
    cases = parse(task, text)
    if cases is None:
        row["reason"] = "invalid_stdin"
        return row
    canonical = render(task, cases)
    if canonical in public:
        row["reason"] = "public_input_or_case"
        return row
    row.update(valid=True, canonical_stdin=canonical)
    reference = invoke(folder / "reference.py", canonical)
    reference["oracle_agrees"] = reference["status"] == "ok" and check_output(task, cases, reference["stdout"])
    row["reference"] = reference
    if reference["oracle_agrees"]:
        checked = invoke(folder / "checked.py", canonical)
        checked["correct"] = checked["status"] == "ok" and check_output(task, cases, checked["stdout"])
        row["checked"] = checked
        if not checked["correct"]:
            repeat = invoke(folder / "checked.py", canonical)
            row["repeat"] = repeat
            row["confirmed_answer_divergence"] = (checked["status"] == "ok" and repeat["status"] == "ok"
                                                  and checked["stdout"] == repeat["stdout"])
            row["stable_runtime_failure"] = checked["status"] != "ok" and checked["status"] == repeat["status"]
    return row


def run(task: str, arm: str) -> None:
    dest = HERE / "results" / f"{task}-{arm}.json"
    if dest.exists():
        raise FileExistsError(dest)
    started = time.perf_counter()
    folder = HERE / "upstream" / task
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["row_index"] == PROTOCOL["frozen_rows"][task]
    cases = parse(task, manifest["public_input"])
    assert cases is not None and check_output(task, cases, manifest["public_output"])
    public = {render(task, cases)}
    if task != "dragon":
        public.update(render(task, [case]) for case in cases)
    hashes = {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in
              (("protocol", HERE / "protocol.json"), ("runner", HERE / "run.py"),
               ("manifest", folder / "manifest.json"), ("reference", folder / "reference.py"),
               ("checked", folder / "checked.py"))}
    prompt = messages(task, arm, manifest, folder)
    settings = replace(ApiSettings.from_environment(ROOT), timeout_seconds=30.0, max_attempts=1)
    completion = OpenAIChatClient(settings).complete(prompt, max_tokens=PROTOCOL["model"]["max_completion_tokens"],
                                                      temperature=0)
    inputs, parse_error, normalization = parse_inputs(completion.content)
    rows, seen = [], set()
    for value in inputs:
        row = evaluate(task, value, arm, public, folder)
        if row["valid"]:
            if row["canonical_stdin"] in seen:
                row["duplicate_in_arm"] = True
            seen.add(row["canonical_stdin"])
        rows.append(row)
    result = {"schema_version": 1, "task": task, "arm": arm, "revision": PROTOCOL["revision"],
              "row_index": PROTOCOL["frozen_rows"][task], "source_sha256": hashes,
              "prompt": prompt, "api": settings.public_record(), "request_id": completion.request_id,
              "usage": completion.usage, "api_seconds": completion.elapsed_seconds,
              "response": completion.content, "parse_error": parse_error,
              "normalization": normalization, "rows": rows,
              "wall_seconds": round(time.perf_counter() - started, 4)}
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"task": task, "arm": arm, "candidates": len(rows),
                      "valid": sum(r["valid"] for r in rows),
                      "oracle_agrees": sum(r.get("reference", {}).get("oracle_agrees", False) for r in rows),
                      "confirmed_answer_divergences": sum(bool(r.get("confirmed_answer_divergence")) for r in rows),
                      "parse_error": parse_error, "tokens": completion.usage.get("total_tokens"),
                      "wall_seconds": result["wall_seconds"]}, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", choices=sorted(PROTOCOL["frozen_rows"]), required=True)
    parser.add_argument("--arm", choices=PROTOCOL["arms"], required=True)
    args = parser.parse_args()
    run(args.task, args.arm)
