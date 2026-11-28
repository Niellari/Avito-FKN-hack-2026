"""Postprimary existence control for the combinatorics program pair."""

from __future__ import annotations

import hashlib
import itertools
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from solutions.structured_stdin.run import HERE, evaluate, parse, render  # noqa: E402


def main() -> None:
    dest = HERE / "results" / "combinatorics-positive-control.json"
    if dest.exists():
        raise FileExistsError(dest)
    folder = HERE / "upstream" / "combinatorics"
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    public_cases = parse("combinatorics", manifest["public_input"])
    assert public_cases is not None
    public = {render("combinatorics", public_cases),
              *(render("combinatorics", [case]) for case in public_cases)}
    records = []
    for a, b, c in itertools.product(range(1, 6), repeat=3):
        data = render("combinatorics", [[a, b, c, 0]])
        row = evaluate("combinatorics", data, "full", public, folder)
        records.append(row)
        if row.get("confirmed_answer_divergence"):
            break
    result = {"purpose": "postprimary existence control; no LLM arm receives credit",
              "enumeration": "lexicographic a,b,c in 1..5 with m=0, stop at first confirmed divergence",
              "model_calls": 0, "runner_sha256": hashlib.sha256((HERE / "run.py").read_bytes()).hexdigest(),
              "records": records}
    dest.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"checked": len(records), "valid": sum(r["valid"] for r in records),
                      "found": bool(records[-1].get("confirmed_answer_divergence")),
                      "stdin": records[-1].get("canonical_stdin")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
