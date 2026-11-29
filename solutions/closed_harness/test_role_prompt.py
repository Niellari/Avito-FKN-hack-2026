"""Check the role prompt through a complete two-round local search."""

import json
from pathlib import Path
import sys
import tempfile


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "solutions" / "llm_baseline"))

from agent import CountertestAgent  # noqa: E402
from api import Completion  # noqa: E402
from core import ProblemTarget, ProgramRunner  # noqa: E402
from role_agents import CANDIDATES_FIRST_PROMPT, RoleClient  # noqa: E402


class ReplayClient:
    def __init__(self):
        self.responses = [
            '{"mechanism":"wrong zero branch","trigger":"n=0","constraints":"integer","skills":[]}',
            '{"candidates":[{"input":"1\\n","rationale":"control"}]}',
            '{"candidates":[{"input":"0\\n","rationale":"zero branch"}]}',
        ]
        self.calls = []

    def complete(self, messages, max_tokens):
        self.calls.append((messages, max_tokens))
        return Completion(self.responses.pop(0), {"completion_tokens": 10}, None, 0.0)


def main():
    assert CANDIDATES_FIRST_PROMPT.index('"candidates"') < CANDIDATES_FIRST_PROMPT.index("analysis_summary")
    assert "template" in CANDIDATES_FIRST_PROMPT
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        statement = root / "statement.md"
        reference = root / "correct.py"
        wrong = root / "wrong.py"
        statement.write_text("Print integer n. n may be zero.\n", encoding="utf-8")
        reference.write_text("print(int(input()))\n", encoding="utf-8")
        wrong.write_text("n=int(input()); print(n if n else 7)\n", encoding="utf-8")
        target = ProblemTarget(1, 1, statement, reference, wrong)
        upstream = ReplayClient()
        client = RoleClient(upstream, root / "raw", "1-1")
        agent = CountertestAgent(client, ProgramRunner(root / "cache", timeout_seconds=2),
                                 root / "model_runs", root / "countertests", {"replay": True},
                                 max_candidates_per_call=8, max_input_bytes=4096,
                                 confirmations=2, max_completion_tokens=2048)
        result = agent.search(target, rounds=2)
        assert result.status == "found" and result.countertest.read_bytes() == b"0\n"
        assert len(upstream.calls) == 3
        assert upstream.calls[1][0][0]["content"].startswith(CANDIDATES_FIRST_PROMPT)
        assert upstream.calls[2][0][0]["content"].startswith(CANDIDATES_FIRST_PROMPT)
        record = json.loads((result.run_dir / "run.json").read_text(encoding="utf-8"))
        assert [item["verdict"] for round_ in record["rounds"]
                for item in round_["checks"]] == ["SAME", "WA"]
        print(json.dumps({"smoke": "role_prompt", "model_calls": 3,
                          "checks": 2, "status": result.status}))


if __name__ == "__main__":
    main()
