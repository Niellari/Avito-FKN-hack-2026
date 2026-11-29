"""Exercise archive input, candidate checking, ZIP writing, and client invocation."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile


HERE = Path(__file__).resolve().parent


def main() -> None:
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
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
            "import json,sys,zipfile\n"
            "from pathlib import Path\n"
            "assert sys.argv[1] == 'submit'\n"
            "with zipfile.ZipFile(sys.argv[2]) as z:\n"
            "    assert 1 <= len(z.namelist()) <= 2\n"
            "    assert all(n in ('1-1.in', '2-1.in') for n in z.namelist())\n"
            "    assert all(z.read(n) == b'1\\n' for n in z.namelist())\n"
            "Path(__file__).with_suffix('.receipt').write_text(json.dumps({'called': True}))\n",
            encoding="utf-8",
        )
        for label, source, selected, count in (
            ("archive", archive_path, [], 2),
            ("single_dir", root / "materials" / "1", ["--task", "1"], 1),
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
            print(json.dumps({"smoke": label, "archive_entries": count,
                              "client_called": True, "elapsed_seconds": output["elapsed_seconds"]}))


if __name__ == "__main__":
    main()
