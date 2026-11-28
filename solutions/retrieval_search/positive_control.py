"""Postprimary brute control: is the memory pair distinguishable at all?"""

from __future__ import annotations

import hashlib
import itertools
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from solutions.retrieval_search.run import HERE, evaluate, parse, render  # noqa: E402


def main() -> None:
    dest = HERE / "results" / "memory-positive-control.json"
    if dest.exists():
        raise FileExistsError(dest)
    folder = HERE / "upstream" / "memory"
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    public_cases = parse("memory", manifest["public_input"])
    assert public_cases is not None
    public = {render("memory", public_cases), *(render("memory", [case]) for case in public_cases)}
    records = []
    for digits in itertools.product("123456789", repeat=2):
        candidate = render("memory", ["".join(digits)])
        row = evaluate("memory", candidate, public, folder)
        records.append(row)
        if row.get("confirmed_answer_divergence"):
            break
    result = {"purpose": "postprimary existence control; no LLM arm receives credit",
              "enumeration": "lexicographic two-digit strings over 1..9, stop at first confirmed divergence",
              "model_calls": 0, "runner_sha256": hashlib.sha256((HERE / "run.py").read_bytes()).hexdigest(),
              "records": records}
    dest.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"checked": len(records), "valid": sum(r["valid"] for r in records),
                      "found": bool(records[-1].get("confirmed_answer_divergence")),
                      "input": records[-1].get("canonical_stdin")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
