"""Pin public CodeContests examples and Python program pairs, without using hidden tests."""

from __future__ import annotations

import ast
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import urllib.request


HERE = Path(__file__).resolve().parent
REVISION = "802411c3010cb00d1b05bad57ca77365a3c699d6"
ROWS = {"coins": 8, "story": 11, "permutation": 16}
ALLOWED_IMPORTS = {"sys", "math", "collections", "itertools", "heapq", "string", "operator", "functools", "bisect"}
FORBIDDEN_CALLS = {"eval", "exec", "compile", "__import__", "input_file", "output_file"}


def safe_source(source: str) -> bool:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return False
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            modules = [alias.name.split(".")[0] for alias in node.names] if isinstance(node, ast.Import) else [str(node.module).split(".")[0]]
            if not set(modules) <= ALLOWED_IMPORTS:
                return False
        if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            return False
        if isinstance(node, ast.Name) and node.id.startswith("__"):
            return False
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in FORBIDDEN_CALLS:
                return False
            if node.func.id == "open" and (not node.args or not isinstance(node.args[0], ast.Constant) or node.args[0].value != 0):
                return False
    return True


def public_ok(task: str, sample_input: str, output: str, sample_output: str) -> bool:
    if task != "coins":
        return output.split() == sample_output.split()
    try:
        tokens = list(map(int, output.split()))
        ns = list(map(int, sample_input.split()))
    except ValueError:
        return False
    if len(ns) != ns[0] + 1 or len(tokens) != 2 * ns[0]:
        return False
    for n, c1, c2 in zip(ns[1:], tokens[::2], tokens[1::2]):
        if c1 < 0 or c2 < 0 or c1 + 2 * c2 != n or abs(c1 - c2) != (n % 3 != 0):
            return False
    return True


def public_run(source: str, sample_input: str) -> dict:
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "program.py"
        path.write_text(source, encoding="utf-8")
        env = {"PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
        if os.name == "nt":
            env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", "C:\\Windows")
        try:
            p = subprocess.run([sys.executable, "-I", "-S", str(path)], input=sample_input,
                               text=True, encoding="utf-8", capture_output=True, cwd=temp,
                               env=env, timeout=0.4, check=False)
        except subprocess.TimeoutExpired:
            return {"status": "timeout"}
        return {"status": "ok" if p.returncode == 0 else "error", "stdout": p.stdout[:10000]}


def prepare(task: str) -> None:
    row_index = ROWS[task]
    url = ("https://datasets-server.huggingface.co/rows?dataset=deepmind/code_contests"
           f"&config=default&split=valid&offset={row_index}&length=1&revision={REVISION}")
    with urllib.request.urlopen(url, timeout=25) as response:
        row = json.load(response)["rows"][0]["row"]
    assert row["public_tests"]["input"] and row["public_tests"]["output"]
    sample_input = row["public_tests"]["input"][0]
    sample_output = row["public_tests"]["output"][0]
    selected = {}
    audit = {}
    for key, label in (("solutions", "reference"), ("incorrect_solutions", "checked")):
        candidates = sorted(((len(source), index, source) for index, (source, language) in
                             enumerate(zip(row[key]["solution"], row[key]["language"]))
                             if language == 3))
        tested = 0
        for _, index, source in candidates:
            if not safe_source(source):
                continue
            tested += 1
            result = public_run(source, sample_input)
            if result["status"] == "ok" and public_ok(task, sample_input, result["stdout"], sample_output):
                selected[label] = source
                audit[label] = {"upstream_index": index, "shorter_safe_candidates_tested": tested,
                                "sha256": hashlib.sha256(source.encode()).hexdigest(), "sample_passed": True}
                break
            if tested >= 150:
                break
        if label not in selected:
            raise RuntimeError(f"No {label} passing public example in first {tested} safe programs")
    dest = HERE / "upstream" / task
    dest.mkdir(parents=True, exist_ok=True)
    for label, source in selected.items():
        (dest / f"{label}.py").write_text(source, encoding="utf-8")
    manifest = {"dataset": "deepmind/code_contests", "revision": REVISION, "split": "valid",
                "row_index": row_index, "name": row["name"], "source": row["source"],
                "license": "cc-by-4.0", "public_input": sample_input, "public_output": sample_output,
                "description": row["description"], "selected": audit,
                "private_or_generated_tests_used": False}
    (dest / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"task": task, "name": row["name"], "selected": audit}, ensure_ascii=False))


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ROWS:
        raise SystemExit("usage: prepare.py coins|story|permutation")
    prepare(sys.argv[1])
