"""Freeze public CodeContests pairs for the stdin contract comparison."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import urllib.request


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from solutions.stdin_transfer.prepare import public_run, safe_source  # noqa: E402
from solutions.structured_stdin.run import check_output, parse  # noqa: E402

PROTOCOL = json.loads((HERE / "protocol.json").read_text(encoding="utf-8"))


def prepare(task: str) -> None:
    index = PROTOCOL["frozen_rows"][task]
    url = ("https://datasets-server.huggingface.co/rows?dataset=deepmind/code_contests"
           f"&config=default&split=valid&offset={index}&length=1&revision={PROTOCOL['revision']}")
    with urllib.request.urlopen(url, timeout=25) as response:
        row = json.load(response)["rows"][0]["row"]
    public_input = row["public_tests"]["input"][0]
    cases = parse(task, public_input)
    assert cases is not None
    assert check_output(task, cases, row["public_tests"]["output"][0])
    selected, audit = {}, {}
    for key, label in (("solutions", "reference"), ("incorrect_solutions", "checked")):
        candidates = sorted((len(source), i, source) for i, (source, language) in
                            enumerate(zip(row[key]["solution"], row[key]["language"])) if language == 3)
        tested = 0
        for _, i, source in candidates:
            if not safe_source(source):
                continue
            tested += 1
            output = public_run(source, public_input)
            if output["status"] == "ok" and check_output(task, cases, output["stdout"]):
                selected[label] = source
                audit[label] = {"upstream_index": i, "safe_candidates_tested": tested,
                                "sha256": hashlib.sha256(source.encode()).hexdigest(), "public_semantic_pass": True}
                break
            if tested >= 150:
                break
        if label not in selected:
            raise RuntimeError(f"No {label} passing public example in first {tested} safe programs")
    dest = HERE / "upstream" / task
    dest.mkdir(parents=True, exist_ok=False)
    for label, source in selected.items():
        (dest / f"{label}.py").write_text(source, encoding="utf-8")
    manifest = {"dataset": PROTOCOL["dataset"], "revision": PROTOCOL["revision"], "split": "valid",
                "row_index": index, "name": row["name"], "source": row["source"], "license": "cc-by-4.0",
                "description": row["description"], "public_input": public_input,
                "public_output": row["public_tests"]["output"][0], "selected": audit,
                "private_or_generated_tests_used": False}
    (dest / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"task": task, "row": index, "selected": audit}, ensure_ascii=False))


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in PROTOCOL["frozen_rows"]:
        raise SystemExit("usage: prepare.py balanced|combinatorics|dragon")
    prepare(sys.argv[1])
