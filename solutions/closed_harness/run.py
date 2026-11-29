"""Bounded closed-task search and submission through an external client.py."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
import uuid
import zipfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "solutions" / "llm_baseline"))

from agent import CountertestAgent, SYSTEM_PROMPT as LEGACY_SYSTEM_PROMPT  # noqa: E402
from api import ApiSettings, Completion, DEFAULT_ENDPOINT, DEFAULT_MODEL, OpenAIChatClient  # noqa: E402
from core import BaselineError, CandidateCheck, ProgramRunner, load_target  # noqa: E402
from prompting import MAX_INPUT_BYTES, SYSTEM_PROMPT, PromptedClient  # noqa: E402
from role_agents import ANALYST_PROMPT, REPAIR_PROMPT, RoleClient  # noqa: E402


CPP_FLAGS = ("-std=c++17", "-O2", "-pipe", "-fmax-errors=3")
TASK_SECONDS = 300
CLIENT_SECONDS = 45


class ContestRunner(ProgramRunner):
    def __init__(self, cache_dir: Path, python: str, compiler: str | None):
        super().__init__(cache_dir, timeout_seconds=2.0, compiler=compiler)
        self.python = python

    def prepare(self, source: Path) -> list[str]:
        if source.suffix.lower() == ".py":
            return [self.python, "-B", str(source)]
        return super().prepare(source)

    def _compile_cpp(self, source: Path) -> Path:
        if not self.compiler or Path(self.compiler).name.lower() not in {"g++", "g++.exe"}:
            raise BaselineError("Для C++ требуется g++")
        digest = hashlib.sha256(source.read_bytes() + self._compiler_identity() +
                                " ".join(CPP_FLAGS).encode()).hexdigest()[:16]
        executable = self.cache_dir / f"{source.stem}-{digest}"
        if executable.is_file():
            return executable
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        temporary = executable.with_name(executable.name + ".tmp")
        result = subprocess.run([self.compiler, *CPP_FLAGS, str(source), "-o", str(temporary)],
                                capture_output=True, timeout=45, check=False)
        if result.returncode:
            raise BaselineError(f"Компиляция {source.name} завершилась с кодом {result.returncode}")
        temporary.replace(executable)
        return executable

    def check(self, target, test_input: bytes) -> CandidateCheck:
        check = super().check(target, test_input)
        if check.verdict == "TLE" or check.reference.truncated_stdout or (check.wrong and check.wrong.truncated_stdout):
            return CandidateCheck("UNCONFIRMED", False, check.reference, check.wrong,
                                  "Локальное время или усечённый вывод не подтверждают результат")
        return check


class ReplayClient:
    def __init__(self, response: str):
        self.response = response

    def complete(self, messages, max_tokens):
        return Completion(self.response, {}, None, 0.0)


def task_dirs(source: Path, destination: Path) -> dict[int, Path]:
    if source.is_file():
        if not zipfile.is_zipfile(source):
            raise BaselineError("Входной файл должен быть ZIP с каталогами задач")
        destination.mkdir(parents=True)
        total_size = 0
        with zipfile.ZipFile(source) as archive:
            for info in archive.infolist():
                path = Path(info.filename.replace("\\", "/"))
                if path.is_absolute() or ".." in path.parts or info.file_size > 20_000_000:
                    raise BaselineError("Недопустимый путь или размер файла в архиве")
                if (info.external_attr >> 16) & 0o170000 == 0o120000:
                    raise BaselineError("Ссылки в архиве не поддерживаются")
                total_size += info.file_size
                if total_size > 100_000_000:
                    raise BaselineError("Архив превышает предел распаковки")
                target = destination.joinpath(*path.parts)
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(info) as src, target.open("wb") as out:
                        shutil.copyfileobj(src, out)
        source = destination
    if not source.is_dir():
        raise BaselineError("Каталог задач не найден")
    statements = list(source.rglob("statement.md"))
    if not statements:
        raise BaselineError("Не найдены statement.md: example.zip — образец результата, не архив задач")
    found = {}
    for statement in statements:
        folder = statement.parent
        if not folder.name.isdigit():
            raise BaselineError(f"Ожидался числовой каталог задачи: {folder}")
        task = int(folder.name)
        if task in found:
            raise BaselineError(f"Повтор номера задачи {task}")
        found[task] = folder
    return found


def model_client(replay: Path | None, pair: str, attempts: int = 2):
    if replay is not None:
        path = replay / f"{pair}.txt"
        return ReplayClient(path.read_text(encoding="utf-8")) if path.is_file() else None
    key = os.environ.get("HACK_TOKEN", "").strip()
    token_file = ROOT / ".secrets" / "participant.token"
    if not key and token_file.is_file():
        key = token_file.read_text(encoding="utf-8").strip()
    if not key:
        raise BaselineError("Ключ API организаторов не найден в HACK_TOKEN или локальном хранилище")
    return OpenAIChatClient(ApiSettings(DEFAULT_ENDPOINT, DEFAULT_MODEL, key, 30.0, attempts))


def load_token() -> None:
    if os.environ.get("HACK_TOKEN", "").strip():
        return
    token_file = ROOT / ".secrets" / "participant.token"
    if token_file.is_file():
        os.environ["HACK_TOKEN"] = token_file.read_text(encoding="utf-8").strip()


def worker(args) -> int:
    root, run_dir = Path(args.root), Path(args.run_dir)
    replay = Path(args.replay_dir) if args.replay_dir else None
    os.environ["PYTHONINTMAXSTRDIGITS"] = "0"
    os.environ["LANG"] = "C.UTF-8"
    summary = {}
    def search_pair(wrong: int) -> tuple[str, str]:
        pair = f"{args.task}-{wrong}"
        try:
            target = load_target(root, args.task, wrong)
            client = model_client(replay, pair, 1 if args.prompt_mode == "roles" else 2)
            if client is None:
                return pair, "no_replay_response"
            if args.prompt_mode == "roles":
                client = RoleClient(client, run_dir / "raw_model", pair, replay=replay is not None)
            elif args.prompt_mode == "template":
                client = PromptedClient(client, run_dir / "raw_model", pair)
            prompt = (SYSTEM_PROMPT + ANALYST_PROMPT + REPAIR_PROMPT
                      if args.prompt_mode == "roles" else
                      SYSTEM_PROMPT if args.prompt_mode == "template" else LEGACY_SYSTEM_PROMPT)
            runner = ContestRunner(run_dir / f"cache_{pair}", args.python, args.compiler)
            agent = CountertestAgent(client, runner, run_dir / "model_runs",
                                     run_dir / "countertests", {"endpoint": DEFAULT_ENDPOINT,
                                     "model": DEFAULT_MODEL, "replay": replay is not None,
                                     "prompt_mode": args.prompt_mode,
                                     "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest()},
                                     max_candidates_per_call=8,
                                     max_input_bytes=MAX_INPUT_BYTES if args.prompt_mode != "direct" else 4096,
                                     confirmations=2, max_completion_tokens=2048)
            result = agent.search(target, rounds=2 if args.prompt_mode == "roles" else 1)
            return pair, result.status
        except (BaselineError, OSError, ValueError, subprocess.TimeoutExpired) as error:
            return pair, f"error:{type(error).__name__}"
    if args.prompt_mode == "roles":
        with ThreadPoolExecutor(max_workers=args.parallel_pairs) as pool:
            futures = [pool.submit(search_pair, wrong) for wrong in range(1, 6)]
            for future in as_completed(futures):
                pair, status = future.result()
                summary[pair] = status
                (run_dir / "task-status.json").write_text(
                    json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    else:
        for wrong in range(1, 6):
            pair, status = search_pair(wrong)
            summary[pair] = status
            (run_dir / "task-status.json").write_text(
                json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return 0


def stop_tree(process: subprocess.Popen) -> None:
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=5, check=False)
        except (OSError, subprocess.TimeoutExpired):
            pass
        if process.poll() is None:
            process.kill()
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait(timeout=5)


def bounded_call(command: list[str], seconds: float, stdout: Path, stderr: Path) -> tuple[int | None, bool]:
    kwargs = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    with stdout.open("wb") as out, stderr.open("wb") as err:
        process = subprocess.Popen(command, stdout=out, stderr=err, **kwargs)
        try:
            return process.wait(timeout=max(1, seconds)), False
        except subprocess.TimeoutExpired:
            stop_tree(process)
            return None, True


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Закрытый поиск и отправка через client.py")
    parser.add_argument("--input", type=Path, required=True, help="Каталог одной задачи, нескольких задач или ZIP")
    parser.add_argument("--task", type=int, action="append", help="Номер задачи; повторите для нескольких")
    parser.add_argument("--client", type=Path, default=Path("client.py"),
                        help="Выданный организаторами client.py (по умолчанию ./client.py)")
    parser.add_argument("--replay-dir", type=Path, help="Локальные ответы модели <пара>.txt для проверки без API")
    parser.add_argument("--prompt-mode", choices=("roles", "template", "direct"), default="roles")
    parser.add_argument("--parallel-pairs", type=int, default=3)
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--compiler", default=shutil.which("g++"))
    parser.add_argument("client_args", nargs=argparse.REMAINDER,
                        help="При необходимости: аргументы после -- с {archive}")
    args = parser.parse_args(argv)
    if not 1 <= args.parallel_pairs <= 5:
        parser.error("--parallel-pairs должен быть от 1 до 5")
    client_args = args.client_args[1:] if args.client_args[:1] == ["--"] else args.client_args
    client_args = client_args or ["submit", "{archive}", "--key", "{key}"]
    if not args.client.is_file() or "{archive}" not in client_args:
        parser.error("Нужен существующий client.py; аргументы должны содержать {archive}")
    load_token()
    if args.replay_dir is None and not os.environ.get("HACK_TOKEN", "").strip():
        parser.error("Ключ не найден: задайте HACK_TOKEN или выполните python contest.py configure")
    started = time.monotonic()
    run_dir = HERE / ".runs" / uuid.uuid4().hex
    run_dir.mkdir(parents=True)
    try:
        folders = task_dirs(args.input.resolve(), run_dir / "materials")
        tasks = args.task or sorted(folders)
        if not tasks or len(tasks) != len(set(tasks)) or any(task not in folders for task in tasks):
            raise BaselineError("Запрошены отсутствующие или повторные задачи")
        total_seconds = 345 if len(tasks) == 1 else 1740
        deadline = started + total_seconds
        task_results = {}
        for task in tasks:
            remaining = deadline - time.monotonic() - CLIENT_SECONDS
            if remaining <= 0:
                task_results[str(task)] = "global_time_limit"
                break
            task_dir = run_dir / f"task_{task}"
            task_dir.mkdir()
            command = [args.python, "-B", str(Path(__file__).resolve()), "_worker",
                       "--root", str(folders[task].parent), "--task", str(task),
                       "--run-dir", str(task_dir), "--python", args.python]
            command += ["--prompt-mode", args.prompt_mode, "--parallel-pairs", str(args.parallel_pairs)]
            if args.compiler:
                command += ["--compiler", args.compiler]
            if args.replay_dir:
                command += ["--replay-dir", str(args.replay_dir.resolve())]
            code, timed_out = bounded_call(command, min(TASK_SECONDS, remaining),
                                           task_dir / "worker.stdout", task_dir / "worker.stderr")
            task_results[str(task)] = "time_limit" if timed_out else f"exit:{code}"
        candidates = sorted(run_dir.glob("task_*/countertests/*.in"))
        if not candidates:
            raise BaselineError("Не найдено входов для отправки; client.py не вызван")
        archive_path = run_dir / "submission.zip"
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for candidate in candidates:
                entry = zipfile.ZipInfo(candidate.name, (1980, 1, 1, 0, 0, 0))
                entry.compress_type = zipfile.ZIP_DEFLATED
                entry.create_system = 3
                entry.external_attr = 0o644 << 16
                archive.writestr(entry, candidate.read_bytes())
        archive_hash = hashlib.sha256(archive_path.read_bytes()).hexdigest()
        remaining = min(CLIENT_SECONDS, deadline - time.monotonic())
        if remaining <= 0:
            raise BaselineError("Не осталось времени для client.py")
        command = [args.python, "-B", str(args.client.resolve()),
                   *[str(archive_path) if arg == "{archive}" else archive_hash if arg == "{key}"
                     else arg for arg in client_args]]
        code, timed_out = bounded_call(command, remaining,
                                       run_dir / "client.stdout", run_dir / "client.stderr")
        pair_status = {}
        for task in tasks:
            status_file = run_dir / f"task_{task}" / "task-status.json"
            if status_file.is_file():
                pair_status.update(json.loads(status_file.read_text(encoding="utf-8")))
        result = {"tasks": tasks, "task_results": task_results, "pair_status": pair_status,
                  "candidates": len(candidates), "archive": str(archive_path),
                  "archive_sha256": archive_hash, "idempotency_key": archive_hash,
                  "client_exit": code, "client_timeout": timed_out,
                  "elapsed_seconds": round(time.monotonic() - started, 2),
                  "official_acceptance_verified": False}
        (run_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False))
        return 0 if code == 0 and not timed_out else 2
    except (BaselineError, OSError, ValueError, zipfile.BadZipFile) as error:
        print(f"Запуск остановлен: {error}", file=sys.stderr)
        print(f"Локальное состояние: {run_dir}", file=sys.stderr)
        return 1


def worker_main(argv) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--task", type=int, required=True)
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--python", required=True)
    parser.add_argument("--compiler")
    parser.add_argument("--replay-dir")
    parser.add_argument("--prompt-mode", choices=("roles", "template", "direct"), required=True)
    parser.add_argument("--parallel-pairs", type=int, required=True)
    return worker(parser.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(worker_main(sys.argv[2:]) if sys.argv[1:2] == ["_worker"] else main())
