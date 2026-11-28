"""Check saved full-stdin strings nested in an unrequested input key."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from solutions.structured_stdin.run import HERE, evaluate, parse, render  # noqa: E402


def main() -> None:
    source = HERE / "results" / "dragon-full.json"
    dest = HERE / "results" / "dragon-full-format-diagnostic.json"
    if dest.exists():
        raise FileExistsError(dest)
    primary = json.loads(source.read_text(encoding="utf-8"))
    folder = HERE / "upstream" / "dragon"
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    public_cases = parse("dragon", manifest["public_input"])
    assert public_cases is not None
    public = {render("dragon", public_cases)}
    records = []
    for row in primary["rows"]:
        value = row["candidate"]
        record = {"source_candidate": value, "unwrapped": False}
        if not row["valid"] and type(value) is dict and set(value) == {"input"} and type(value["input"]) is str:
            record["unwrapped"] = True
            record["evaluation"] = evaluate("dragon", value["input"], "full", public, folder)
        records.append(record)
    result = {"schema_version": 1, "purpose": "postprimary format diagnosis, not primary arm credit",
              "primary_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
              "protocol_sha256": hashlib.sha256((HERE / "diagnostic_protocol.json").read_bytes()).hexdigest(),
              "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "new_model_calls": 0, "records": records}
    dest.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    rows = [r["evaluation"] for r in records if "evaluation" in r]
    print(json.dumps({"unwrapped": len(rows), "valid": sum(r["valid"] for r in rows),
                      "oracle_agrees": sum(r.get("reference", {}).get("oracle_agrees", False) for r in rows),
                      "confirmed_answer_divergences": sum(bool(r.get("confirmed_answer_divergence")) for r in rows)},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
