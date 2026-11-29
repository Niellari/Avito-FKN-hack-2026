"""Collect public metadata for a reproducible pool selection from CodeContests."""

import argparse
from collections import Counter
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen


DATASET = "deepmind/code_contests"
REVISION = "802411c3010cb00d1b05bad57ca77365a3c699d6"
OUT = Path(__file__).with_name("source_sample.json")


def row_metadata(item):
    row = item["row"]
    return {
        "row_index": item["row_idx"],
        "name": row["name"],
        "source": row["source"],
        "cf_contest_id": row.get("cf_contest_id"),
        "cf_index": row.get("cf_index"),
        "cf_rating": row.get("cf_rating"),
        "cf_tags": row.get("cf_tags", []),
        "description_chars": len(row.get("description", "")),
        "public_examples": len(row["public_tests"]["input"]),
        "correct_languages": dict(Counter(row["solutions"]["language"])),
        "incorrect_languages": dict(Counter(row["incorrect_solutions"]["language"])),
    }


def fetch(offset, length):
    query = urlencode({"dataset": DATASET, "config": "default", "split": "train",
                       "revision": REVISION, "offset": offset, "length": length})
    with urlopen(f"https://datasets-server.huggingface.co/rows?{query}", timeout=30) as response:
        data = json.load(response)
    return [row_metadata(item) for item in data["rows"]]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("offsets", nargs="+", type=int)
    parser.add_argument("--length", type=int, default=10)
    args = parser.parse_args()
    if not 1 <= args.length <= 10:
        parser.error("length must be between 1 and 10")

    existing = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {
        "dataset": DATASET, "revision": REVISION, "split": "train", "rows": []}
    if existing["revision"] != REVISION:
        parser.error("existing sample uses another revision")
    rows = {row["row_index"]: row for row in existing["rows"]}
    for offset in args.offsets:
        found = fetch(offset, args.length)
        rows.update((row["row_index"], row) for row in found)
        existing["rows"] = [rows[i] for i in sorted(rows)]
        OUT.write_text(json.dumps(existing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"offset={offset} fetched={len(found)} cached={len(rows)}")


if __name__ == "__main__":
    main()
