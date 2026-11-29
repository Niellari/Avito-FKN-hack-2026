"""Run the unchanged main agent on the five new official tasks."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import time


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "solutions" / "llm_baseline"))
sys.path.insert(0, str(ROOT))

from agent import CountertestAgent  # noqa: E402
from api import ApiSettings, OpenAIChatClient  # noqa: E402
from core import CandidateCheck, Execution, ProblemTarget  # noqa: E402
from baseline.checks import ValidatingRunner  # noqa: E402
from validation import InvalidInput, parse, valid_output  # noqa: E402


PROBLEMS = ROOT / "official" / "onsite" / "problems"
ENDPOINT = "https://api.nano-gpt.com/api/v1/chat/completions"
MODEL = "qwen/qwen3-coder-next:parasail"
BUDGET = {"rounds": 3, "max_candidates": 8, "max_input_bytes": 2048,
          "max_tokens": 3072, "confirmations": 2, "timeout_seconds": 2.0}


def target(task: int, wrong: int) -> ProblemTarget:
    folder = PROBLEMS / str(task)
    reference = next(folder.glob(f"{task}-correct.*"))
    program = next(folder.glob(f"{task}-{wrong}.*"))
    return ProblemTarget(task, wrong, folder / "statement.md", reference, program)


class OnsiteRunner(ValidatingRunner):
    def _compile_cpp(self, source: Path) -> Path:
        if self.compiler and Path(self.compiler).name.lower() == "cl.exe":
            # GCC accepts a transitive <string> include missing in some source files.
            private = self.cache_dir / "msvc_sources"
            private.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256(source.read_bytes()).hexdigest()[:16]
            patched = private / f"{source.stem}-{digest}.cpp"
            code = source.read_bytes()
            if source.name == "2-5.cpp":
                # Parenthesized aggregate initialization is C++20 syntax.
                old = b"DFS component(graph, visited);"
                if code.count(old) != 1:
                    raise RuntimeError("неожиданная версия 2-5.cpp")
                code = code.replace(old, b"DFS component{graph, visited};")
            code = b"#include <string>\n" + code
            if not patched.exists() or patched.read_bytes() != code:
                patched.write_bytes(code)
            source = patched
        return super()._compile_cpp(source)

    def check(self, pair: ProblemTarget, data: bytes) -> CandidateCheck:
        try:
            parsed = parse(pair.problem_id, data)
        except InvalidInput as error:
            return CandidateCheck("INVALID_INPUT", False,
                                  Execution("not_run", None, b"", b"", 0.0), None, str(error))
        reference = self.run(pair.reference, data)
        if reference.status != "ok" or reference.truncated_stdout:
            return CandidateCheck("REFERENCE_ERROR", False, reference, None,
                                  "эталон не завершился корректно")
        if not valid_output(pair.problem_id, parsed, reference.stdout, reference.stdout):
            return CandidateCheck("CHECKER_ERROR", False, reference, None,
                                  "эталон не прошёл независимую проверку")
        wrong = self.run(pair.wrong, data)
        if wrong.status == "timeout":
            return CandidateCheck("LOCAL_TIMEOUT", False, reference, wrong,
                                  "локальный wall-clock timeout не подтверждает исход платформы")
        if wrong.truncated_stdout or wrong.truncated_stderr:
            return CandidateCheck("OUTPUT_LIMIT", False, reference, wrong, "вывод обрезан")
        if wrong.status == "runtime_error":
            return CandidateCheck("RE", True, reference, wrong,
                                  "ошибка исполнения на допустимом входе")
        different = not valid_output(pair.problem_id, parsed, wrong.stdout, reference.stdout)
        return CandidateCheck("WA" if different else "SAME", different, reference, wrong,
                              "неверный ответ" if different else "допустимый ответ")


def record_path(pair: str) -> Path:
    return HERE / "results" / f"{pair}.json"


def search(pair: ProblemTarget, rounds: int) -> dict:
    output = record_path(pair.pair)
    if output.exists():
        return {"pair": pair.pair, "status": "already_recorded"}
    key = os.environ.get("LLM_API_KEY", "").strip()
    if not key:
        raise RuntimeError("ключ модели не передан; используйте run_nano.ps1")
    runner = OnsiteRunner(HERE / ".runs" / "cache", timeout_seconds=BUDGET["timeout_seconds"])
    client = OpenAIChatClient(ApiSettings(ENDPOINT, MODEL, key, 50.0, 2))
    agent = CountertestAgent(client, runner, HERE / ".runs" / "main",
                             HERE / "countertests", {"endpoint": ENDPOINT, "model": MODEL},
                             max_candidates_per_call=BUDGET["max_candidates"],
                             max_input_bytes=BUDGET["max_input_bytes"],
                             confirmations=BUDGET["confirmations"],
                             max_completion_tokens=BUDGET["max_tokens"])
    started = time.perf_counter()
    result = agent.search(pair, rounds=rounds)
    journal = json.loads((result.run_dir / "run.json").read_text(encoding="utf-8"))
    record = {
        "pair": pair.pair, "status": result.status, "verdict": result.verdict,
        "started_at": journal["started_at"], "finished_at": datetime.now(timezone.utc).isoformat(),
        "source_hashes": pair.source_hashes(),
        "archive_sha256": "308ddaa221bc36500466c684b2777c13d9c2fda9ac0b0ec286eb90b6b04f3922",
        "model": MODEL, "endpoint": ENDPOINT, "budget": {**BUDGET, "rounds": rounds},
        "api_calls": result.api_calls, "candidates_checked": result.candidates_checked,
        "wall_seconds": time.perf_counter() - started,
        "usage": [item.get("usage", {}) for item in journal["rounds"]],
        "rounds": [{"parse_error": item.get("parse_error"),
                    "checks": [{k: check.get(k) for k in ("sha256", "verdict", "reference_status", "wrong_status")}
                               for check in item["checks"]]}
                   for item in journal["rounds"]],
        "input_sha256": hashlib.sha256(result.countertest.read_bytes()).hexdigest()
        if result.countertest else None,
        "local_journal": str(result.run_dir.relative_to(HERE)),
    }
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {k: record[k] for k in ("pair", "status", "verdict", "api_calls", "candidates_checked", "wall_seconds")}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pair", nargs="*", help="пары вида 1-1; по умолчанию все")
    parser.add_argument("--rounds", type=int, default=BUDGET["rounds"])
    args = parser.parse_args()
    pairs = args.pair or [f"{task}-{wrong}" for task in range(1, 6) for wrong in range(1, 6)]
    for name in pairs:
        task, wrong = map(int, name.split("-"))
        result = search(target(task, wrong), args.rounds)
        print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
