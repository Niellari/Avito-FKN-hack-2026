#!/usr/bin/env python3
"""Submit a verified countertest archive, wait for the verdict, and record it."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import getpass
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
import zipfile


ROOT = Path(__file__).resolve().parent
TOKEN_FILE = ROOT / ".secrets" / "participant.token"
STATE_DIR = ROOT / ".secrets" / "submissions"
OFFICIAL_PROBLEMS = ROOT / "official" / "problems"
OFFICIAL_ARCHIVE_URL = "https://hack-contest.hse-hack-club.ru/tasks/archive.zip"
SERVER = os.environ.get("HACK_SERVER", "https://hack-contest.hse-hack-club.ru").rstrip("/")
ACTIVE_STATUSES = {"queued", "pending", "processing", "checking", "running"}
TERMINAL_STATUSES = {
    "completed",
    "complete",
    "done",
    "finished",
    "failed",
    "error",
    "rejected",
    "cancelled",
    "canceled",
}


class ContestError(RuntimeError):
    pass


@dataclass(frozen=True)
class SubmissionWorkspace:
    root: Path
    countertests: Path
    archive: Path
    results: Path
    verifier: Path

    @property
    def label(self) -> str:
        return self.root.relative_to(ROOT).as_posix()


def resolve_workspace(value: str | None = None) -> SubmissionWorkspace:
    if not value or value == "baseline":
        path = ROOT / "baseline"
    else:
        candidate = Path(value)
        path = candidate if candidate.is_absolute() else ROOT / candidate
    path = path.resolve()
    try:
        path.relative_to(ROOT.resolve())
    except ValueError as error:
        raise ContestError("Submission workspace must be inside the repository") from error
    return SubmissionWorkspace(
        root=path,
        countertests=path / "countertests",
        archive=path / "submission.zip",
        results=path / "results",
        verifier=path / "verify.py",
    )


def state_file(workspace: SubmissionWorkspace) -> Path:
    suffix = hashlib.sha256(workspace.label.encode()).hexdigest()[:12]
    return STATE_DIR / f"{suffix}.json"


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def archive_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_archive(path: Path, countertests: Path) -> list[str]:
    if not path.is_file():
        raise ContestError(f"Archive not found: {path}")
    if path.stat().st_size > 15 * 1024 * 1024:
        raise ContestError("Archive exceeds the platform limit of 15 MiB")

    with zipfile.ZipFile(path) as archive:
        bad = archive.testzip()
        if bad:
            raise ContestError(f"Corrupt ZIP entry: {bad}")
        names = archive.namelist()
        if not names:
            raise ContestError("Archive is empty")
        if len(names) != len(set(names)):
            raise ContestError("Archive contains duplicate entries")
        if any("/" in name or "\\" in name for name in names):
            raise ContestError("All .in files must be stored at the ZIP root")
        invalid = [name for name in names if not re.fullmatch(r"\d+-\d+\.in", name)]
        if invalid:
            raise ContestError(f"Invalid countertest names: {', '.join(invalid)}")
        empty = [name for name in names if not archive.read(name)]
        if empty:
            raise ContestError(f"Empty countertests: {', '.join(empty)}")
        sources = {source.name: source.read_bytes() for source in countertests.glob("*.in")}
        archive_is_stale = sorted(names) != sorted(sources) or any(
            archive.read(name) != sources[name] for name in names
        )
        if archive_is_stale:
            try:
                workspace = countertests.parent.relative_to(ROOT).as_posix()
                rebuild = f'python contest.py prepare --workspace "{workspace}"'
            except ValueError:
                rebuild = "rebuild submission.zip from the current countertests"
            raise ContestError(
                f"Archive is out of sync with {countertests}. Run: {rebuild}"
            )
    return sorted(names)


def build_archive(workspace: SubmissionWorkspace) -> list[str]:
    sources = sorted(workspace.countertests.glob("*.in"))
    if not sources:
        raise ContestError(f"Countertests not found: {workspace.countertests}")
    workspace.root.mkdir(parents=True, exist_ok=True)
    temporary = workspace.archive.with_suffix(workspace.archive.suffix + ".tmp")
    with zipfile.ZipFile(temporary, "w") as archive:
        for source in sources:
            entry = zipfile.ZipInfo(source.name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, source.read_bytes())
    temporary.replace(workspace.archive)
    return [source.name for source in sources]


def run_verifier(workspace: SubmissionWorkspace) -> None:
    if not workspace.verifier.is_file():
        raise ContestError(
            f"Verifier not found: {workspace.verifier}. "
            "Add a verifier that exits non-zero for an invalid countertest before submission."
        )
    subprocess.run([sys.executable, str(workspace.verifier)], cwd=ROOT, check=True)


def setup_official() -> None:
    if OFFICIAL_PROBLEMS.is_dir() and any(OFFICIAL_PROBLEMS.iterdir()):
        print(f"Official problems already exist: {OFFICIAL_PROBLEMS.relative_to(ROOT)}")
        return
    try:
        with urllib.request.urlopen(OFFICIAL_ARCHIVE_URL, timeout=30) as response:
            payload = response.read()
    except urllib.error.URLError as error:
        raise ContestError(
            f"Не удалось скачать официальный архив: {OFFICIAL_ARCHIVE_URL}"
        ) from error
    temporary = Path(tempfile.mkdtemp(prefix="problems-", dir=ROOT / "official"))
    try:
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            for entry in archive.infolist():
                target = Path(entry.filename)
                if target.is_absolute() or ".." in target.parts:
                    raise ContestError(f"Unsafe path in official archive: {entry.filename}")
            archive.extractall(temporary)
        if OFFICIAL_PROBLEMS.is_dir():
            OFFICIAL_PROBLEMS.rmdir()
        temporary.replace(OFFICIAL_PROBLEMS)
    except Exception:
        shutil.rmtree(temporary, ignore_errors=True)
        raise
    print(f"Official problems prepared: {OFFICIAL_PROBLEMS.relative_to(ROOT)}")


def token_value() -> str:
    value = os.environ.get("HACK_TOKEN", "").strip()
    if not value and TOKEN_FILE.is_file():
        value = TOKEN_FILE.read_text(encoding="utf-8").strip()
    return value


def require_token() -> None:
    if not token_value():
        raise ContestError(
            "Доступ к платформе не настроен. Найдите 'Ключ доступа' в письме "
            "организаторов и выполните: python contest.py configure. "
            "Вставка скрыта, ключ останется в .secrets/ и не попадёт в Git. "
            "Вход через Playwright или браузер для API не требуется."
        )


def run_client(*args: str, allow_error: bool = False) -> dict:
    require_token()
    token = token_value()
    command = args[0]
    headers = {"Authorization": f"Bearer {token}"}
    payload = None
    if command == "progress":
        path = "/progress"
    elif command == "status":
        path = f"/submissions/{args[1]}"
    elif command == "submit":
        source = Path(args[1])
        idempotency_key = args[3] if len(args) == 4 and args[2] == "--key" else str(uuid.uuid4())
        payload = source.read_bytes()
        headers.update(
            {
                "Content-Type": "application/octet-stream",
                "X-Filename": source.name,
                "Idempotency-Key": idempotency_key,
            }
        )
        path = "/submissions"
    else:
        raise ContestError(f"Unsupported API command: {command}")

    request = urllib.request.Request(f"{SERVER}/api/v1{path}", data=payload, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        try:
            response = json.loads(error.read())
        except ValueError:
            response = {"error": {"code": "HTTP_ERROR", "http_status": error.code}}
        if allow_error:
            return response
        raise ContestError(json.dumps(response, ensure_ascii=False)) from error
    except urllib.error.URLError as error:
        raise ContestError("Could not connect securely to the contest API") from error


def nested_value(data: object, keys: set[str]) -> object | None:
    if isinstance(data, dict):
        for key, value in data.items():
            if key.lower() in keys:
                return value
        for value in data.values():
            found = nested_value(value, keys)
            if found is not None:
                return found
    elif isinstance(data, list):
        for value in data:
            found = nested_value(value, keys)
            if found is not None:
                return found
    return None


def submission_id(data: dict) -> str:
    value = nested_value(data, {"submission_id", "id"})
    if not isinstance(value, str) or not value:
        raise ContestError(f"Submission response has no ID: {json.dumps(data, ensure_ascii=False)}")
    return value


def status_name(data: dict) -> str | None:
    value = nested_value(data, {"status", "state"})
    return value.lower() if isinstance(value, str) else None


def is_terminal(data: dict) -> bool:
    status = status_name(data)
    if status in TERMINAL_STATUSES:
        return True
    if status in ACTIVE_STATUSES:
        return False
    return nested_value(data, {"completed_at", "finished_at", "checked_at"}) is not None


def score_summary(data: dict) -> dict[str, int]:
    aliases = {
        "new_hacks": {"new_hacks", "newly_hacked", "new_solutions_hacked", "score_delta"},
        "total_hacks": {"total_hacks", "total_solutions_hacked", "hacked_total", "score"},
    }
    summary = {}
    for label, keys in aliases.items():
        value = nested_value(data, keys)
        if isinstance(value, int):
            summary[label] = value
    results = data.get("results")
    if isinstance(results, dict):
        summary["total_hacks"] = sum(value == "HACKED" for value in results.values())
    return summary


def configure() -> None:
    token = getpass.getpass("Ключ доступа команды: ").strip()
    if not token:
        raise ContestError("Token is empty")
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_FILE.write_text(token + "\n", encoding="utf-8")
    try:
        TOKEN_FILE.chmod(0o600)
    except OSError:
        pass
    print(f"Token saved outside Git: {TOKEN_FILE.relative_to(ROOT)}")


def preflight(workspace: SubmissionWorkspace) -> dict:
    names = validate_archive(workspace.archive, workspace.countertests)
    run_verifier(workspace)
    info = {
        "workspace": workspace.label,
        "archive": workspace.archive.relative_to(ROOT).as_posix(),
        "sha256": archive_sha256(workspace.archive),
        "countertests": names,
    }
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return info


def save_result(
    workspace: SubmissionWorkspace, sid: str, archive: dict, response: dict
) -> Path:
    record = {
        "schema_version": 1,
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "archive": archive,
        "submission_id": sid,
        "summary": score_summary(response),
        "response": response,
    }
    path = workspace.results / f"{sid}.json"
    write_json(path, record)
    return path


def save_progress(workspace: SubmissionWorkspace, response: dict) -> Path:
    path = workspace.results / "progress.json"
    existing = load_json(path)
    if existing.get("response") == response:
        return path
    record = {
        "schema_version": 1,
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "summary": score_summary(response),
        "response": response,
    }
    write_json(path, record)
    return path


def git(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=check
    )


def commit_result(
    workspace: SubmissionWorkspace, path: Path, sid: str, push: bool
) -> str | None:
    if git("rev-parse", "--is-inside-work-tree", check=False).returncode:
        git("init", "-b", "main")
    # Result commits stay scoped so concurrent project documentation is never swept in.
    git("add", workspace.label)
    if not git("diff", "--cached", "--quiet", check=False).returncode:
        return None
    summary = json.loads(path.read_text(encoding="utf-8")).get("summary", {})
    score = summary.get("total_hacks", summary.get("new_hacks", "unknown"))
    git("commit", "-m", f"Record contest result {sid}: {score} hacks")
    commit = git("rev-parse", "HEAD").stdout.strip()
    if push:
        remote = git("remote", "get-url", "origin", check=False)
        if remote.returncode:
            raise ContestError(f"Commit {commit} created, but Git remote 'origin' is not configured")
        git("push", "-u", "origin", "HEAD")
    return commit


def submit(
    workspace: SubmissionWorkspace,
    timeout: int,
    poll_interval: int,
    force: bool,
    push: bool,
) -> None:
    build_archive(workspace)
    archive = preflight(workspace)
    require_token()
    progress = run_client("progress")
    target_ids = [Path(name).stem for name in archive["countertests"]]
    results = progress.get("results", {})
    if not force and isinstance(results, dict) and all(
        results.get(target) == "HACKED" for target in target_ids
    ):
        path = save_progress(workspace, progress)
        commit = commit_result(workspace, path, "progress", push)
        print(
            json.dumps(
                {
                    "result": str(path.relative_to(ROOT)),
                    "commit": commit,
                    "already_hacked": target_ids,
                    **score_summary(progress),
                },
                ensure_ascii=False,
            )
        )
        return
    submission_state_file = state_file(workspace)
    state = load_json(submission_state_file)
    sid = None

    if not force and state.get("archive_sha256") == archive["sha256"]:
        candidate = state.get("submission_id")
        if isinstance(candidate, str):
            current = run_client("status", candidate, allow_error=True)
            if not nested_value(current, {"error"}):
                sid = candidate
                print(f"Resuming submission {sid}; identical archive will not be uploaded again.")

    if sid is None:
        idem_key = str(uuid.uuid4())
        response = run_client("submit", str(workspace.archive), "--key", idem_key)
        sid = submission_id(response)
        state = {
            "archive_sha256": archive["sha256"],
            "submission_id": sid,
            "idempotency_key": idem_key,
            "submitted_at": datetime.now(timezone.utc).isoformat(),
        }
        write_json(submission_state_file, state)
        print(f"Submitted {sid}")

    deadline = time.monotonic() + timeout
    while True:
        response = run_client("status", sid)
        status = status_name(response) or "unknown"
        summary = score_summary(response)
        print(f"{datetime.now().astimezone().isoformat(timespec='seconds')} status={status} {summary}")
        if is_terminal(response):
            break
        if time.monotonic() >= deadline:
            raise ContestError(
                f"Submission {sid} is still {status}; rerun the same command to resume polling"
            )
        time.sleep(poll_interval)

    path = save_result(workspace, sid, archive, response)
    commit = commit_result(workspace, path, sid, push)
    print(json.dumps({"result": str(path.relative_to(ROOT)), "commit": commit, **score_summary(response)}, ensure_ascii=False))


def snapshot(workspace: SubmissionWorkspace, push: bool) -> None:
    response = run_client("progress")
    path = save_progress(workspace, response)
    commit = commit_result(workspace, path, "progress", push)
    print(
        json.dumps(
            {
                "result": str(path.relative_to(ROOT)),
                "commit": commit,
                **score_summary(response),
            },
            ensure_ascii=False,
        )
    )


def discover_workspaces() -> dict:
    candidates = [resolve_workspace()]
    solutions = ROOT / "solutions"
    if solutions.is_dir():
        candidates.extend(
            resolve_workspace(str(path.relative_to(ROOT)))
            for path in sorted(solutions.iterdir())
            if path.is_dir() and path.name != "_template" and (path / "countertests").is_dir()
        )

    status = git("status", "--porcelain", check=False)
    changed_paths = [line[3:].replace("\\", "/") for line in status.stdout.splitlines()]
    workspaces = []
    for workspace in candidates:
        countertests = sorted(workspace.countertests.glob("*.in"))
        label = workspace.label
        workspaces.append(
            {
                "workspace": label,
                "countertests": len(countertests),
                "verifier": workspace.verifier.is_file(),
                "archive": workspace.archive.is_file(),
                "results": workspace.results.is_dir(),
                "changed": any(path == label or path.startswith(label + "/") for path in changed_paths),
            }
        )
    ready = [item for item in workspaces if item["countertests"] and item["verifier"]]
    changed_ready = [item for item in ready if item["changed"]]
    recommended = changed_ready[0]["workspace"] if len(changed_ready) == 1 else None
    return {"workspaces": workspaces, "recommended": recommended}


def doctor(workspace: SubmissionWorkspace) -> dict:
    countertests = sorted(workspace.countertests.glob("*.in"))
    token = bool(token_value())
    api_ok = False
    api_error = None
    if token:
        try:
            response = run_client("progress", allow_error=True)
            api_ok = isinstance(response.get("results"), dict)
            if not api_ok:
                api_error = response.get("error", response)
        except ContestError as error:
            api_error = str(error)

    target_ok = False
    target_path = ROOT / "github-target.json"
    if target_path.is_file():
        try:
            target = load_json(target_path)
            target_ok = (
                bool(target.get("repository"))
                and bool(target.get("branch"))
                and isinstance(target.get("path_prefix"), str)
            )
        except (OSError, ValueError):
            target_ok = False

    checks = {
        "python_3_10_plus": sys.version_info >= (3, 10),
        "workspace_exists": workspace.root.is_dir(),
        "countertests": len(countertests),
        "verifier": workspace.verifier.is_file(),
        "official_problems": OFFICIAL_PROBLEMS.is_dir() and any(OFFICIAL_PROBLEMS.iterdir()),
        "token": token,
        "api": api_ok,
        "github_target": target_ok,
    }
    actions = []
    if not checks["workspace_exists"]:
        actions.append(
            f"Создайте вариант из solutions/_template в {workspace.label} или укажите существующий --workspace."
        )
    if not checks["countertests"]:
        actions.append(
            f"Запустите эксперимент и сохраните готовые файлы <задача>-<решение>.in в {workspace.label}/countertests/."
        )
    if not checks["verifier"]:
        actions.append(
            f"Добавьте {workspace.label}/verify.py: он должен завершаться ненулевым кодом для недопустимого или не взламывающего теста."
        )
    if not checks["official_problems"]:
        actions.append("Подготовьте локальные задачи: python contest.py setup-official")
    if not checks["token"]:
        actions.append(
            "Найдите 'Ключ доступа' в письме организаторов, затем выполните python contest.py configure и вставьте ключ. "
            "Playwright/вход в браузер не нужен. Если ключ доступен только через ЛК, войдите вручную на "
            "https://hack-contest.hse-hack-club.ru/, после чего сообщите Codex, что вход выполнен."
        )
    elif not checks["api"]:
        actions.append(
            "Сохранённый ключ не принят или API недоступен. Повторите python contest.py configure с ключом команды; "
            f"диагностика API: {api_error}"
        )
    if not checks["github_target"]:
        actions.append(
            "Для публикации настройте github-target.json или подключите GitHub-коннектор с правом записи; отправку на платформу это не блокирует."
        )

    required = (
        "python_3_10_plus",
        "workspace_exists",
        "verifier",
        "official_problems",
        "token",
        "api",
    )
    ready = all(checks[key] for key in required) and bool(checks["countertests"])
    return {
        "workspace": workspace.label,
        "ready_to_submit": ready,
        "ready_to_publish": target_ok,
        "checks": checks,
        "actions": actions,
    }


def print_doctor(report: dict) -> None:
    state = "ГОТОВО" if report["ready_to_submit"] else "НУЖНО ДЕЙСТВИЕ"
    print(f"{state}: {report['workspace']}")
    for name, value in report["checks"].items():
        shown = value if name == "countertests" else ("OK" if value else "НЕТ")
        print(f"  {name}: {shown}")
    for index, action in enumerate(report["actions"], start=1):
        print(f"  {index}. {action}")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("configure")
    sub.add_parser("setup-official")
    discover_parser = sub.add_parser("discover")
    discover_parser.add_argument("--json", action="store_true")
    doctor_parser = sub.add_parser("doctor")
    doctor_parser.add_argument("--workspace", default="baseline")
    doctor_parser.add_argument("--json", action="store_true")
    prepare_parser = sub.add_parser("prepare")
    prepare_parser.add_argument("--workspace", default="baseline")
    preflight_parser = sub.add_parser("preflight")
    preflight_parser.add_argument("--workspace", default="baseline")
    sub.add_parser("progress")
    snapshot_parser = sub.add_parser("snapshot")
    snapshot_parser.add_argument("--workspace", default="baseline")
    snapshot_parser.add_argument("--push", action="store_true")
    submit_parser = sub.add_parser("submit")
    submit_parser.add_argument("--workspace", default="baseline")
    submit_parser.add_argument("--timeout", type=int, default=300)
    submit_parser.add_argument("--poll-interval", type=int, default=5)
    submit_parser.add_argument("--force", action="store_true")
    submit_parser.add_argument("--push", action="store_true")
    args = parser.parse_args()

    try:
        if args.command == "configure":
            configure()
        elif args.command == "setup-official":
            setup_official()
        elif args.command == "discover":
            report = discover_workspaces()
            if args.json:
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                for item in report["workspaces"]:
                    print(
                        f"{item['workspace']}: countertests={item['countertests']} "
                        f"verifier={item['verifier']} changed={item['changed']}"
                    )
                if report["recommended"]:
                    print(f"Recommended: {report['recommended']}")
        elif args.command == "doctor":
            report = doctor(resolve_workspace(args.workspace))
            if args.json:
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                print_doctor(report)
            return 0 if report["ready_to_submit"] else 2
        elif args.command == "prepare":
            workspace = resolve_workspace(args.workspace)
            build_archive(workspace)
            preflight(workspace)
        elif args.command == "preflight":
            preflight(resolve_workspace(args.workspace))
        elif args.command == "progress":
            print(json.dumps(run_client("progress"), ensure_ascii=False, indent=2))
        elif args.command == "snapshot":
            snapshot(resolve_workspace(args.workspace), args.push)
        else:
            submit(
                resolve_workspace(args.workspace),
                args.timeout,
                args.poll_interval,
                args.force,
                args.push,
            )
    except (ContestError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
