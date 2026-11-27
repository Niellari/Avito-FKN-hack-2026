"""Bounded direct-input LLM search, with replay of saved responses."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

from checks import SUPPORTED_PROBLEMS, ValidatingRunner
from agent import CountertestAgent
from api import ApiSettings, Completion, OpenAIChatClient
from core import BaselineError, load_target


ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent


class ReplayClient:
    def __init__(self, content: str) -> None:
        self.content = content

    def complete(self, messages, max_tokens=4096) -> Completion:
        return Completion(self.content, {}, None, 0.0)


def save_public_record(run_dir: Path, workspace: Path) -> Path:
    raw = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    rounds = []
    for item in raw.get("rounds", []):
        response = run_dir / item["response_file"]
        rounds.append({
            "round": item["round"],
            "response_sha256": hashlib.sha256(response.read_bytes()).hexdigest(),
            "elapsed_seconds": item.get("elapsed_seconds"),
            "usage": item.get("usage", {}),
            "candidates": [
                {key: check.get(key) for key in ("candidate", "sha256", "verdict", "detail", "reference_status", "wrong_status")}
                for check in item.get("checks", [])
            ],
        })
    public = {
        "schema_version": 1,
        "run_id": raw["run_id"],
        "pair": raw["pair"],
        "source_hashes": raw["source_hashes"],
        "model": raw.get("api", {}).get("model"),
        "replay": "replay_file" in raw.get("api", {}),
        "actual_api_calls": 0 if "replay_file" in raw.get("api", {}) else len(rounds),
        "seed": None,
        "limits": raw["limits"],
        "rounds": rounds,
        "status": raw["status"],
        "verdict": raw.get("verdict"),
        "candidate_sha256": raw.get("candidate_sha256"),
    }
    output = workspace / "results" / f"search-{raw['run_id']}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(public, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description="Поиск допустимого тестового входа")
    parser.add_argument("--problem", type=int, required=True)
    parser.add_argument("--wrong", type=int, required=True)
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--max-candidates", type=int, default=8)
    parser.add_argument("--max-input-bytes", type=int, default=128 * 1024)
    parser.add_argument("--max-tokens", type=int, default=2048)
    parser.add_argument("--program-timeout", type=float, default=3.0)
    parser.add_argument("--compiler")
    parser.add_argument("--response-file", type=Path, help="повторная проверка без вызова API")
    parser.add_argument("--workspace", type=Path, default=HERE,
                        help="изолированный каталог для журналов и найденных входов")
    args = parser.parse_args()
    if args.problem not in SUPPORTED_PROBLEMS:
        parser.error(f"для задачи {args.problem} нет проверенного валидатора/checker")
    if args.rounds < 1 or args.max_candidates < 1 or args.max_input_bytes < 1:
        parser.error("лимиты должны быть положительными")
    workspace = args.workspace.resolve()
    if not workspace.is_relative_to(ROOT):
        parser.error("workspace должен находиться в репозитории")

    try:
        target = load_target(ROOT / "official" / "problems", args.problem, args.wrong)
        if args.response_file:
            client = ReplayClient(args.response_file.read_text(encoding="utf-8"))
            api_record = {"replay_file": str(args.response_file.resolve())}
            rounds = 1
        else:
            if (workspace / "countertests" / f"{args.problem}-{args.wrong}.in").exists():
                parser.error("для пары уже сохранён тестовый вход; используйте --response-file для replay")
            settings = ApiSettings.from_environment(ROOT)
            client = OpenAIChatClient(settings)
            api_record = settings.public_record()
            rounds = args.rounds
        runner = ValidatingRunner(
            workspace / ".runs" / "cache",
            timeout_seconds=args.program_timeout,
            compiler=args.compiler,
        )
        agent = CountertestAgent(
            client=client,
            runner=runner,
            runs_root=workspace / ".runs",
            countertests_dir=workspace / "countertests",
            api_record=api_record,
            max_candidates_per_call=args.max_candidates,
            max_input_bytes=args.max_input_bytes,
            confirmations=2,
            max_completion_tokens=args.max_tokens,
        )
        result = agent.search(target, rounds=rounds)
        public_record = save_public_record(result.run_dir, workspace)
    except (BaselineError, OSError, ValueError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        return 1
    print(json.dumps({
        "pair": result.pair,
        "status": result.status,
        "api_calls": 0 if args.response_file else result.api_calls,
        "candidates_checked": result.candidates_checked,
        "verdict": result.verdict,
        "countertest": str(result.countertest) if result.countertest else None,
        "run_dir": str(result.run_dir),
        "public_record": str(public_record),
    }, ensure_ascii=False, indent=2))
    return 0 if result.status == "found" else 2


if __name__ == "__main__":
    raise SystemExit(main())
