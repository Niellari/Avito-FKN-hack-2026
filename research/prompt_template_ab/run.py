"""Compare the closed harness prompts on qualified public program pairs."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
import sys
import time


ROOT = Path(__file__).resolve().parents[2]
TRANSFER = ROOT / "research" / "main_transfer"
BASELINE = ROOT / "solutions" / "llm_baseline"
HARNESS = ROOT / "solutions" / "closed_harness"
sys.path[:0] = [str(TRANSFER), str(BASELINE), str(HARNESS)]

from extension_run import CheckedRunner, pair_target  # noqa: E402
from agent import CountertestAgent  # noqa: E402
from api import ApiSettings, OpenAIChatClient  # noqa: E402
from prompting import MAX_INPUT_BYTES, PromptedClient  # noqa: E402


PAIRS = ("1202-132", "1204-138", "1306-17", "1601-147", "1704-123",
         "1708-1", "1908-140", "2003-1038", "2202-100", "2300-10", "2408-127")
OUTPUT = HARNESS / ".runs" / "prompt_template_ab"


def run_pair(pair: str, mode: str, settings: ApiSettings) -> dict:
    task, wrong = map(int, pair.split("-"))
    output = OUTPUT / pair / mode
    output.mkdir(parents=True, exist_ok=True)
    upstream = OpenAIChatClient(settings)
    client = PromptedClient(upstream, output / "raw", pair) if mode == "template" else upstream
    runner = CheckedRunner(output / "cache", timeout_seconds=2.0)
    agent = CountertestAgent(client, runner, output / "model_runs", output / "inputs",
                             {"endpoint": settings.endpoint, "model": settings.model,
                              "mode": mode}, max_candidates_per_call=8,
                             max_input_bytes=MAX_INPUT_BYTES if mode == "template" else 4096,
                             confirmations=2, max_completion_tokens=2048)
    started = time.monotonic()
    try:
        result = agent.search(pair_target(task, wrong), rounds=1)
        summary = {"pair": pair, "mode": mode, "status": result.status,
                   "candidates_checked": result.candidates_checked,
                   "api_calls": result.api_calls, "elapsed_seconds": round(time.monotonic() - started, 2)}
    except Exception as error:
        summary = {"pair": pair, "mode": mode, "status": "error",
                   "error_type": type(error).__name__,
                   "elapsed_seconds": round(time.monotonic() - started, 2)}
    (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--pair", choices=PAIRS)
    parser.add_argument("--mode", choices=("direct", "template"))
    parser.add_argument("--nanogpt-key-stdin", action="store_true")
    args = parser.parse_args()
    if args.nanogpt_key_stdin:
        key = sys.stdin.readline().strip()
        if not key:
            parser.error("NanoGPT key missing on stdin")
        settings = ApiSettings("https://api.nano-gpt.com/api/v1/chat/completions",
                               "qwen/qwen3-coder-next:parasail", key, 30.0, 2)
        del key
    else:
        settings = ApiSettings.from_environment(ROOT)
    if args.all:
        jobs = [(pair, mode) for pair in PAIRS for mode in ("direct", "template")]
        OUTPUT.mkdir(parents=True, exist_ok=True)
        manifest = {"pairs": PAIRS, "modes": ("direct", "template"),
                    "endpoint": settings.endpoint, "model": settings.model,
                    "max_candidates": 8, "max_completion_tokens": 2048, "rounds": 1}
        (OUTPUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures = [pool.submit(run_pair, pair, mode, settings) for pair, mode in jobs]
            for future in as_completed(futures):
                print(json.dumps(future.result()), flush=True)
    elif args.pair and args.mode:
        print(json.dumps(run_pair(args.pair, args.mode, settings)))
    else:
        parser.error("provide --all or both --pair and --mode")


if __name__ == "__main__":
    main()
