import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SOLUTION = ROOT / "solutions" / "llm_baseline"
sys.path.insert(0, str(SOLUTION))

from agent import CountertestAgent, parse_plan  # noqa: E402
from api import ApiSettings, Completion, decode_completion  # noqa: E402
from core import BaselineError, ProgramRunner, load_target  # noqa: E402


class FakeClient:
    def __init__(self, content: str) -> None:
        self.content = content
        self.calls = 0

    def complete(self, messages, max_tokens=4096):
        self.calls += 1
        return Completion(
            content=self.content,
            usage={"prompt_tokens": 10, "completion_tokens": 10},
            request_id="test-request",
            elapsed_seconds=0.01,
        )


def make_problem(root: Path) -> Path:
    problem = root / "1"
    problem.mkdir(parents=True)
    (problem / "statement.md").write_text(
        "# Test\nInput: one integer. Output: twice the integer.\n", encoding="utf-8"
    )
    (problem / "1-correct.py").write_text(
        "x = int(input())\nprint(2 * x)\n", encoding="utf-8"
    )
    (problem / "1-1.py").write_text(
        "x = int(input())\nprint(x + 1)\n", encoding="utf-8"
    )
    return root


class PlanTest(unittest.TestCase):
    def test_extracts_json_from_fenced_response_and_deduplicates(self) -> None:
        response = r"""Explanation
```json
        {"analysis_summary":"x","bug_hypotheses":[],"candidates":[
          {"input":"2","rationale":"a"},{"input":"2\n","rationale":"b"}
        ],"next_focus":""}
        ```"""
        plan = parse_plan(response, max_candidates=10, max_input_bytes=100)

        self.assertEqual([b"2\n"], [candidate.test_input for candidate in plan.candidates])

    def test_rejects_missing_candidate_list(self) -> None:
        with self.assertRaisesRegex(BaselineError, "candidates"):
            parse_plan("{}", max_candidates=10, max_input_bytes=100)

    def test_recovers_complete_candidates_from_truncated_json(self) -> None:
        response = (
            '{"analysis_summary":"x","bug_hypotheses":[],"candidates":['
            '{"input":"2\\n","rationale":"short"},'
            '{"input":"3\\n","rationale":"unfinished"'
        )

        plan = parse_plan(response, max_candidates=10, max_input_bytes=100)

        self.assertEqual([b"2\n"], [candidate.test_input for candidate in plan.candidates])


class RunnerTest(unittest.TestCase):
    def test_detects_wrong_answer_against_reference(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = load_target(make_problem(root / "problems"), 1, 1)
            runner = ProgramRunner(root / "cache", timeout_seconds=2)

            check = runner.check(target, b"2\n")

        self.assertTrue(check.accepted)
        self.assertEqual("WA", check.verdict)
        self.assertEqual([b"4"], check.reference.stdout.split())
        self.assertEqual([b"3"], check.wrong.stdout.split())


class AgentTest(unittest.TestCase):
    def test_runs_model_candidate_through_real_programs_and_writes_countertest(self) -> None:
        response = json.dumps(
            {
                "analysis_summary": "off by one",
                "bug_hypotheses": [],
                "candidates": [{"input": "2\n", "rationale": "2*2 != 2+1"}],
                "next_focus": "",
            }
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = load_target(make_problem(root / "problems"), 1, 1)
            client = FakeClient(response)
            agent = CountertestAgent(
                client=client,
                runner=ProgramRunner(root / "cache", timeout_seconds=2),
                runs_root=root / "runs",
                countertests_dir=root / "countertests",
                api_record={"endpoint": "test", "model": "fake"},
                confirmations=2,
            )

            result = agent.search(target, rounds=1)
            run_record = json.loads((result.run_dir / "run.json").read_text())

            self.assertEqual("found", result.status)
            self.assertEqual("WA", result.verdict)
            self.assertEqual(b"2\n", result.countertest.read_bytes())
            self.assertEqual("found", run_record["status"])
            self.assertEqual(1, client.calls)


class ApiTest(unittest.TestCase):
    def test_decodes_openai_completion(self) -> None:
        completion = decode_completion(
            {
                "id": "abc",
                "choices": [{"message": {"content": "{\"ok\":true}"}}],
                "usage": {"total_tokens": 7},
            }
        )
        self.assertEqual("{\"ok\":true}", completion.content)
        self.assertEqual(7, completion.usage["total_tokens"])

    def test_never_reuses_contest_token_for_custom_host(self) -> None:
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ,
            {
                "LLM_API_URL": "https://example.invalid/v1/chat/completions",
                "LLM_API_KEY": "",
                "HACK_TOKEN": "must-not-leave-organizer-host",
            },
            clear=False,
        ):
            with self.assertRaisesRegex(BaselineError, "explicit LLM_API_KEY"):
                ApiSettings.from_environment(Path(directory))


if __name__ == "__main__":
    unittest.main()
