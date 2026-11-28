#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from agent import CountertestAgent
from api import ApiSettings, Completion, OpenAIChatClient
from core import BaselineError, ProgramRunner, load_target


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PROBLEMS = ROOT / "official" / "problems"
RUNS = HERE / ".runs"
COUNTERTESTS = HERE / "countertests"


def _json_print(value: object) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def _settings() -> ApiSettings:
    return ApiSettings.from_environment(ROOT)


def build_agent(args: argparse.Namespace) -> CountertestAgent:
    settings = _settings()
    runner = ProgramRunner(
        cache_dir=RUNS / "cache",
        timeout_seconds=args.program_timeout,
        max_output_bytes=args.max_output_bytes,
        compiler=args.compiler,
    )
    return CountertestAgent(
        client=OpenAIChatClient(settings),
        runner=runner,
        runs_root=RUNS,
        countertests_dir=COUNTERTESTS,
        api_record=settings.public_record(),
        max_candidates_per_call=args.max_candidates,
        max_input_bytes=args.max_input_bytes,
        confirmations=args.confirmations,
        max_completion_tokens=args.max_tokens,
    )


def doctor(args: argparse.Namespace) -> int:
    errors = []
    warnings = []
    task_dirs = sorted(path for path in PROBLEMS.glob("*") if path.is_dir())
    if not task_dirs:
        errors.append(f"Official problems not found: {PROBLEMS}")
    try:
        settings = _settings()
        api = settings.public_record()
    except BaselineError as error:
        errors.append(str(error))
        api = None

    runner = ProgramRunner(RUNS / "cache", compiler=args.compiler)
    cpp_sources = list(PROBLEMS.glob("*/*.cpp"))
    if cpp_sources and not runner.compiler:
        warnings.append(
            "C++ targets are unavailable until g++/clang++ is installed or --compiler is set"
        )
    _json_print(
        {
            "ready_for_python": not errors,
            "ready_for_cpp": not errors and (not cpp_sources or bool(runner.compiler)),
            "problems": len(task_dirs),
            "api": api,
            "compiler": runner.compiler,
            "errors": errors,
            "warnings": warnings,
        }
    )
    return 1 if errors else 0


def probe(_: argparse.Namespace) -> int:
    settings = _settings()
    completion = OpenAIChatClient(settings).complete(
        [
            {
                "role": "system",
                "content": "Верни только JSON без Markdown: {\"status\":\"ok\"}",
            },
            {"role": "user", "content": "Проверка соединения."},
        ],
        max_tokens=64,
        temperature=0.0,
    )
    _json_print(
        {
            "api": settings.public_record(),
            "request_id": completion.request_id,
            "elapsed_seconds": completion.elapsed_seconds,
            "usage": completion.usage,
            "content": completion.content,
        }
    )
    return 0


def search(args: argparse.Namespace) -> int:
    target = load_target(PROBLEMS, args.problem, args.wrong)
    result = build_agent(args).search(target, rounds=args.rounds)
    _json_print(
        {
            "pair": result.pair,
            "status": result.status,
            "api_calls": result.api_calls,
            "candidates_checked": result.candidates_checked,
            "verdict": result.verdict,
            "countertest": str(result.countertest) if result.countertest else None,
            "run_dir": str(result.run_dir),
        }
    )
    return 0 if result.status == "found" else 2


class ReplayClient:
    def __init__(self, content: str, source: Path) -> None:
        self.content = content
        self.source = source

    def complete(self, messages, max_tokens=4096) -> Completion:
        return Completion(
            content=self.content,
            usage={},
            request_id=None,
            elapsed_seconds=0.0,
        )


def replay(args: argparse.Namespace) -> int:
    response_file = Path(args.response_file).resolve()
    content = response_file.read_text(encoding="utf-8")
    target = load_target(PROBLEMS, args.problem, args.wrong)
    runner = ProgramRunner(
        cache_dir=RUNS / "cache",
        timeout_seconds=args.program_timeout,
        max_output_bytes=args.max_output_bytes,
        compiler=args.compiler,
    )
    agent = CountertestAgent(
        client=ReplayClient(content, response_file),
        runner=runner,
        runs_root=RUNS,
        countertests_dir=COUNTERTESTS,
        api_record={"replay_file": str(response_file)},
        max_candidates_per_call=args.max_candidates,
        max_input_bytes=args.max_input_bytes,
        confirmations=args.confirmations,
        max_completion_tokens=args.max_tokens,
    )
    result = agent.search(target, rounds=1)
    _json_print(
        {
            "pair": result.pair,
            "status": result.status,
            "candidates_checked": result.candidates_checked,
            "verdict": result.verdict,
            "countertest": str(result.countertest) if result.countertest else None,
            "run_dir": str(result.run_dir),
        }
    )
    return 0 if result.status == "found" else 2


def _known_hacked_pairs() -> set[str]:
    path = ROOT / "baseline" / "results" / "progress.json"
    if not path.is_file():
        return set()
    payload = json.loads(path.read_text(encoding="utf-8"))
    results = payload.get("results", payload)
    if not isinstance(results, dict):
        return set()
    return {pair for pair, status in results.items() if status == "HACKED"}


def _parse_pairs(values: list[str] | None) -> list[tuple[int, int]]:
    if not values:
        values = [f"{problem}-{wrong}" for problem in range(1, 11) for wrong in range(1, 6)]
    pairs = []
    for value in values:
        try:
            problem, wrong = (int(part) for part in value.split("-", 1))
        except (ValueError, TypeError) as error:
            raise BaselineError(f"Invalid pair: {value}; expected <problem>-<wrong>") from error
        pairs.append((problem, wrong))
    return pairs


def sweep(args: argparse.Namespace) -> int:
    hacked = _known_hacked_pairs()
    targets = []
    for problem, wrong in _parse_pairs(args.target):
        target = load_target(PROBLEMS, problem, wrong)
        if target.pair in hacked or (COUNTERTESTS / f"{target.pair}.in").exists():
            continue
        targets.append(target)
    targets.sort(
        key=lambda target: (
            target.reference.suffix.lower() != ".py"
            or target.wrong.suffix.lower() != ".py",
            target.problem_id,
            target.wrong_id,
        )
    )

    agent = build_agent(args)
    remaining = args.max_api_calls
    outcomes = []
    for target in targets:
        if remaining <= 0:
            break
        rounds = min(args.rounds_per_pair, remaining)
        try:
            result = agent.search(target, rounds=rounds)
        except BaselineError as error:
            outcomes.append({"pair": target.pair, "status": "skipped", "error": str(error)})
            continue
        remaining -= result.api_calls
        outcomes.append(
            {
                "pair": result.pair,
                "status": result.status,
                "api_calls": result.api_calls,
                "candidates_checked": result.candidates_checked,
                "verdict": result.verdict,
                "countertest": str(result.countertest) if result.countertest else None,
                "run_dir": str(result.run_dir),
            }
        )
    _json_print(
        {
            "outcomes": outcomes,
            "api_calls_used": args.max_api_calls - remaining,
            "api_calls_remaining": remaining,
        }
    )
    return 0 if any(item["status"] == "found" for item in outcomes) else 2


def add_runner_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--program-timeout", type=float, default=3.0)
    parser.add_argument("--compiler")
    parser.add_argument("--max-output-bytes", type=int, default=256 * 1024)
    parser.add_argument("--max-input-bytes", type=int, default=128 * 1024)
    parser.add_argument("--max-candidates", type=int, default=16)
    parser.add_argument("--confirmations", type=int, default=2)
    parser.add_argument("--max-tokens", type=int, default=3072)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="LLM-assisted search for reproducible countertests"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    doctor_parser = subparsers.add_parser("doctor")
    doctor_parser.add_argument("--compiler")
    doctor_parser.set_defaults(handler=doctor)

    probe_parser = subparsers.add_parser("probe")
    probe_parser.set_defaults(handler=probe)

    local_parser = subparsers.add_parser(
        "local-agent", help="Скиллы и JSON-инструменты; результаты сохраняются только локально"
    )
    local_parser.add_argument("--problem", type=int, required=True)
    local_parser.add_argument("--wrong", type=int, required=True)
    local_parser.add_argument("--task-dir", help="По умолчанию tasks/task_<номер>")
    local_parser.add_argument("--instructions-file", help="Дополнительный локальный промпт UTF-8")
    mode = local_parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--replay", help="JSON-массив ответов; полностью без сети")
    mode.add_argument("--model-api", action="store_true", help="Обращаться только к API модели")
    local_parser.add_argument("--max-turns", type=int, default=12)
    local_parser.add_argument("--max-tokens", type=int, default=3072)
    local_parser.add_argument("--program-timeout", type=float, default=2.0)
    local_parser.add_argument("--max-input-bytes", type=int, default=128 * 1024)
    from local_agent import command as local_command
    local_parser.set_defaults(handler=local_command)

    task_parser = subparsers.add_parser(
        "task-agent", help="Самостоятельно обработать все проверяемые программы локальной задачи"
    )
    task_parser.add_argument("--task-dir", required=True)
    task_mode = task_parser.add_mutually_exclusive_group(required=True)
    task_mode.add_argument("--model-api", action="store_true")
    task_mode.add_argument("--replay-dir", help="Каталог JSON-ответов <задача>-<программа>.json")
    task_mode.add_argument("--inspect", action="store_true", help="Показать комплект без API и запусков")
    task_parser.add_argument("--resume", help="Каталог предыдущего запуска .runs/tasks/<id>")
    task_parser.add_argument("--max-model-calls", type=int, default=30)
    task_parser.add_argument("--turns-per-program", type=int, default=12)
    task_parser.add_argument("--max-tokens", type=int, default=3072)
    task_parser.add_argument("--program-timeout", type=float, default=2.0)
    from task_agent import command as task_command
    task_parser.set_defaults(handler=task_command)

    search_parser = subparsers.add_parser("search")
    search_parser.add_argument("--problem", type=int, required=True)
    search_parser.add_argument("--wrong", type=int, required=True)
    search_parser.add_argument("--rounds", type=int, default=3)
    add_runner_options(search_parser)
    search_parser.set_defaults(handler=search)

    replay_parser = subparsers.add_parser(
        "replay", help="Recheck candidates from a saved model response without an API call"
    )
    replay_parser.add_argument("--problem", type=int, required=True)
    replay_parser.add_argument("--wrong", type=int, required=True)
    replay_parser.add_argument("--response-file", required=True)
    add_runner_options(replay_parser)
    replay_parser.set_defaults(handler=replay)

    sweep_parser = subparsers.add_parser("sweep")
    sweep_parser.add_argument(
        "--target", action="append", help="Pair <problem>-<wrong>; repeat as needed"
    )
    sweep_parser.add_argument("--rounds-per-pair", type=int, default=2)
    sweep_parser.add_argument("--max-api-calls", type=int, default=10)
    add_runner_options(sweep_parser)
    sweep_parser.set_defaults(handler=sweep)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        return args.handler(args)
    except (BaselineError, OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

