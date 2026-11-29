"""Exercise archive input, candidate checking, ZIP writing, and client invocation."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile


HERE = Path(__file__).resolve().parent


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--official-client", type=Path,
                        help="Проверить выданный client.py с перехватом сети")
    parser.add_argument("--live-model", action="store_true",
                        help="Дополнительно проверить штатную LLM на синтетической задаче")
    args = parser.parse_args()
    if args.live_model and not args.official_client:
        parser.error("Для --live-model нужен --official-client")
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        sys.path.insert(0, str(HERE.parents[1] / "solutions" / "llm_baseline"))
        from api import Completion
        from prompting import MAX_INPUT_BYTES, SYSTEM_PROMPT, PromptedClient, expand_response

        for line in SYSTEM_PROMPT.splitlines():
            if line.startswith('{"candidates":'):
                json.loads(line)

        class CaptureClient:
            def complete(self, messages, max_tokens):
                self.messages = messages
                return Completion('{"candidates":[]}', {}, None, 0.0)

        capture = CaptureClient()
        PromptedClient(capture, root / "raw", "probe").complete(
            [{"role": "system", "content": "old"}, {"role": "user", "content": "task"}], 20)
        assert "template" in capture.messages[0]["content"]
        assert capture.messages[1]["content"] == "task"
        from role_agents import RoleClient

        class RoleCapture:
            def __init__(self):
                self.prompts = []
                self.responses = [
                    '{"mechanism":"граница","trigger":"x=0","constraints":"x>=0","skills":["arithmetic"]}',
                    '{"candidates":[{"input":"1\\n","rationale":"граница"}]}',
                    '{"candidates":[{"input":"0\\n","rationale":"исправлено"}]}',
                ]

            def complete(self, messages, max_tokens):
                self.prompts.append(messages)
                return Completion(self.responses.pop(0), {}, None, 0.0)

        roles = RoleCapture()
        client_roles = RoleClient(roles, root / "role_raw", "probe")
        first = client_roles.complete([{"role": "system", "content": "base"},
                                       {"role": "user", "content": "task"}], 1000)
        assert "arithmetic" in roles.prompts[1][0]["content"]
        client_roles.complete([{"role": "system", "content": "base"},
                               {"role": "user", "content": "task"},
                               {"role": "assistant", "content": first.content},
                               {"role": "user", "content": "локально одинаковый вывод"}], 1000)
        assert "локально одинаковый вывод" in roles.prompts[2][1]["content"]
        assert len(client_roles.requests) == 3
        for invalid in (True, 200_000):
            template = {"candidates": [{"template": {"prefix": "", "repeat": "0123456789",
                                                    "count": invalid, "suffix": ""}}]}
            expanded = json.loads(expand_response(json.dumps(template)))
            if invalid is True or 10 * invalid > MAX_INPUT_BYTES:
                assert "input" not in expanded["candidates"][0]
        for number in (1, 2):
            task = root / "materials" / str(number)
            task.mkdir(parents=True)
            (task / "statement.md").write_text("Для целого n выведите n + 1.\n", encoding="utf-8")
            (task / f"{number}-correct.py").write_text("print(int(input()) + 1)\n", encoding="utf-8")
            (task / f"{number}-1.py").write_text("print(int(input()) + 2)\n", encoding="utf-8")
        archive_path = root / "tasks.zip"
        with zipfile.ZipFile(archive_path, "w") as archive:
            for task in (root / "materials").iterdir():
                for path in task.iterdir():
                    archive.write(path, f"{task.name}/{path.name}")

        replay = root / "replay"
        replay.mkdir()
        response = {"analysis_summary": "Граница арифметики", "bug_hypotheses": [],
                    "candidates": [{"input": "1\n", "rationale": "Разные значения"}],
                    "next_focus": ""}
        for number in (1, 2):
            (replay / f"{number}-1.txt").write_text(json.dumps(response, ensure_ascii=False), encoding="utf-8")
        client = root / "client.py"
        client.write_text(
            "import hashlib,json,sys,zipfile\n"
            "from pathlib import Path\n"
            "assert sys.argv[1] == 'submit'\n"
            "assert sys.argv[3] == '--key'\n"
            "assert sys.argv[4] == hashlib.sha256(Path(sys.argv[2]).read_bytes()).hexdigest()\n"
            "with zipfile.ZipFile(sys.argv[2]) as z:\n"
            "    assert 1 <= len(z.namelist()) <= 2\n"
            "    assert all(n in ('1-1.in', '2-1.in', '3-1.in', '4-1.in') for n in z.namelist())\n"
            "    assert all(z.read(n) == b'1\\n' or "
            "(n == '1-1.in' and z.read(n) == b'1' + b'0' * 5000 + b'\\n') "
            "for n in z.namelist())\n"
            "Path(__file__).with_suffix('.receipt').write_text(json.dumps({'called': True}))\n",
            encoding="utf-8",
        )
        single_archive_hash = None
        for label, source, selected, count in (
            ("archive", archive_path, [], 2),
            ("single_dir", root / "materials" / "1", ["--task", "1"], 1),
            ("direct", root / "materials" / "1", ["--prompt-mode", "direct"], 1),
        ):
            receipt = client.with_suffix(".receipt")
            receipt.unlink(missing_ok=True)
            command = [sys.executable, "-B", str(HERE / "run.py"), "--input", str(source),
                       *selected, "--client", str(client), "--replay-dir", str(replay),
                       ]
            result = subprocess.run(command, text=True, capture_output=True, timeout=30, check=False)
            if result.returncode:
                raise RuntimeError(f"{label} smoke failed: {result.stderr[-1000:]}")
            output = json.loads(result.stdout)
            assert output["candidates"] == count and output["client_exit"] == 0
            assert json.loads(receipt.read_text(encoding="utf-8"))["called"]
            if label == "single_dir":
                single_archive_hash = output["archive_sha256"]
            if label == "direct":
                assert output["archive_sha256"] == single_archive_hash
            print(json.dumps({"smoke": label, "archive_entries": count,
                              "client_called": True, "elapsed_seconds": output["elapsed_seconds"]}))

        template_replay = root / "template_replay"
        template_replay.mkdir()
        template = {"candidates": [{"template": {"prefix": "1", "repeat": "0",
                                                "count": 5000, "suffix": "\n"},
                                    "rationale": "Граничное большое целое"}]}
        (template_replay / "1-1.txt").write_text(json.dumps(template), encoding="utf-8")
        receipt.unlink(missing_ok=True)
        command = [sys.executable, "-B", str(HERE / "run.py"), "--input",
                   str(root / "materials" / "1"), "--client", str(client),
                   "--replay-dir", str(template_replay)]
        result = subprocess.run(command, text=True, capture_output=True, timeout=30, check=False)
        if result.returncode:
            raise RuntimeError(f"template smoke failed: {result.stderr[-1000:]}")
        output = json.loads(result.stdout)
        assert output["candidates"] == 1 and receipt.is_file()
        with zipfile.ZipFile(output["archive"]) as generated:
            assert generated.read("1-1.in") == b"1" + b"0" * 5000 + b"\n"
        print(json.dumps({"smoke": "template", "input_bytes": 5002,
                          "client_called": True, "elapsed_seconds": output["elapsed_seconds"]}))

        five = root / "materials" / "4"
        five.mkdir()
        (five / "statement.md").write_text("Для целого n выведите n + 1.\n", encoding="utf-8")
        (five / "4-correct.py").write_text("print(int(input()) + 1)\n", encoding="utf-8")
        five_replay = root / "five_replay"
        five_replay.mkdir()
        for wrong in range(1, 6):
            (five / f"4-{wrong}.py").write_text(
                f"print(int(input()) + {2 if wrong == 1 else 1})\n", encoding="utf-8")
            (five_replay / f"4-{wrong}.txt").write_text(
                json.dumps(response, ensure_ascii=False), encoding="utf-8")
        for mode in ("roles", "direct_then_roles"):
            receipt.unlink(missing_ok=True)
            command = [sys.executable, "-B", str(HERE / "run.py"), "--input", str(five),
                       "--prompt-mode", mode, "--client", str(client),
                       "--replay-dir", str(five_replay)]
            result = subprocess.run(command, text=True, capture_output=True,
                                    timeout=45, check=False)
            if result.returncode:
                raise RuntimeError(f"{mode} smoke failed: {result.stderr[-1000:]}")
            output = json.loads(result.stdout)
            assert output["candidates"] == 1 and receipt.is_file()
            task_dir = Path(output["archive"]).parent / "task_4"
            stages = [json.loads(line)["stage"] for line in
                      (task_dir / "schedule.jsonl").read_text(encoding="utf-8").splitlines()]
            assert stages[:5] == ["first"] * 5
            if mode == "roles":
                assert stages[5:] == ["repair"] * 4
            else:
                assert stages[5:9] == ["fallback"] * 4
                assert stages[9:] == ["repair"] * 4
            print(json.dumps({"smoke": mode, "first_chances": 5,
                              "followups": len(stages) - 5,
                              "elapsed_seconds": output["elapsed_seconds"]}))

        if shutil.which("g++"):
            task = root / "materials" / "3"
            task.mkdir()
            (task / "statement.md").write_text("Для целого n выведите n + 1.\n", encoding="utf-8")
            source = "#include <iostream>\nint main() { int n; std::cin >> n; std::cout << n + OFFSET << '\\n'; }\n"
            (task / "3-correct.cpp").write_text(source.replace("OFFSET", "1"), encoding="utf-8")
            (task / "3-1.cpp").write_text(source.replace("OFFSET", "2"), encoding="utf-8")
            (replay / "3-1.txt").write_text(json.dumps(response, ensure_ascii=False), encoding="utf-8")
            receipt.unlink(missing_ok=True)
            command = [sys.executable, "-B", str(HERE / "run.py"), "--input", str(task),
                       "--client", str(client), "--replay-dir", str(replay)]
            result = subprocess.run(command, text=True, capture_output=True, timeout=30, check=False)
            if result.returncode:
                raise RuntimeError(f"cpp smoke failed: {result.stderr[-1000:]}")
            output = json.loads(result.stdout)
            assert output["candidates"] == 1 and output["client_exit"] == 0
            assert json.loads(receipt.read_text(encoding="utf-8"))["called"]
            print(json.dumps({"smoke": "cpp", "archive_entries": 1,
                              "client_called": True, "elapsed_seconds": output["elapsed_seconds"]}))

        if args.official_client:
            interceptor = root / "interceptor"
            interceptor.mkdir()
            (interceptor / "sitecustomize.py").write_text(
                "import hashlib, io, json, os, urllib.request, zipfile\n"
                "from pathlib import Path\n"
                "original_urlopen = urllib.request.urlopen\n"
                "def intercept(request, timeout=None):\n"
                "    if request.full_url.endswith('/v1/chat/completions'):\n"
                "        return original_urlopen(request, timeout=timeout)\n"
                "    assert request.full_url == 'https://hack-contest.hse-hack-club.ru/api/v1/submissions'\n"
                "    assert request.get_header('Authorization') == 'Bearer ' + os.environ['HACK_TOKEN']\n"
                "    assert dict((k.lower(), v) for k, v in request.header_items())['idempotency-key'] == hashlib.sha256(request.data).hexdigest()\n"
                "    with zipfile.ZipFile(io.BytesIO(request.data)) as z:\n"
                "        assert z.namelist() == ['1-1.in']\n"
                "    Path(os.environ['FKN_CLIENT_RECEIPT']).write_text('called')\n"
                "    return io.BytesIO(json.dumps({'submission_id': 'smoke-id'}).encode())\n"
                "urllib.request.urlopen = intercept\n",
                encoding="utf-8",
            )
            official_receipt = root / "official-receipt"
            environment = os.environ.copy()
            environment.update(HACK_TOKEN="smoke-token", PYTHONPATH=str(interceptor),
                               FKN_CLIENT_RECEIPT=str(official_receipt))
            command = [sys.executable, "-B", str(HERE / "run.py"), "--input",
                       str(root / "materials" / "1"), "--client", str(args.official_client),
                       "--replay-dir", str(replay)]
            result = subprocess.run(command, text=True, capture_output=True,
                                    timeout=30, check=False, env=environment)
            if result.returncode:
                raise RuntimeError(f"official client dry-run failed: {result.stderr[-1000:]}")
            output = json.loads(result.stdout)
            assert output["client_exit"] == 0 and official_receipt.read_text() == "called"
            assert output["archive_sha256"] == single_archive_hash
            client_output = Path(output["archive"]).parent / "client.stdout"
            assert json.loads(client_output.read_text())["submission_id"] == "smoke-id"
            print(json.dumps({"smoke": "official_client_dry_run", "archive_entries": 1,
                              "client_called": True, "elapsed_seconds": output["elapsed_seconds"]}))

            official_receipt.unlink()
            command = [sys.executable, "-B", str(HERE / "run.py"), "--input",
                       str(root / "materials" / "1"), "--replay-dir", str(replay)]
            result = subprocess.run(command, text=True, capture_output=True,
                                    timeout=30, check=False, env=environment)
            if result.returncode:
                raise RuntimeError(f"default client smoke failed: {result.stderr[-1000:]}")
            output = json.loads(result.stdout)
            assert output["client_exit"] == 0 and official_receipt.read_text() == "called"
            print(json.dumps({"smoke": "bundled_client_default", "client_called": True,
                              "elapsed_seconds": output["elapsed_seconds"]}))

            if args.live_model:
                live_receipt = root / "live-receipt"
                environment["HACK_TOKEN"] = (HERE.parents[1] / ".secrets" / "participant.token").read_text(encoding="utf-8").strip()
                environment["FKN_CLIENT_RECEIPT"] = str(live_receipt)
                command = [sys.executable, "-B", str(HERE / "run.py"), "--input",
                           str(root / "materials" / "1"), "--client", str(args.official_client)]
                result = subprocess.run(command, text=True, capture_output=True,
                                        timeout=60, check=False, env=environment)
                if result.returncode:
                    raise RuntimeError(f"live model integration failed: {result.stderr[-1000:]}")
                output = json.loads(result.stdout)
                assert output["candidates"] == 1 and live_receipt.read_text() == "called"
                print(json.dumps({"smoke": "live_model_client_dry_run", "archive_entries": 1,
                                  "client_called": True, "elapsed_seconds": output["elapsed_seconds"]}))


if __name__ == "__main__":
    main()
