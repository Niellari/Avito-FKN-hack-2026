import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import contest
from contest import (
    ContestError,
    SubmissionWorkspace,
    build_archive,
    discover_workspaces,
    doctor,
    resolve_workspace,
    validate_archive,
)


class ValidateArchiveTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.countertests = self.root / "countertests"
        self.countertests.mkdir()
        self.source = self.countertests / "1-1.in"
        self.source.write_bytes(b"1\n")
        self.archive = self.root / "submission.zip"
        with ZipFile(self.archive, "w") as archive:
            archive.writestr(self.source.name, self.source.read_bytes())

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_accepts_archive_matching_countertests(self) -> None:
        self.assertEqual(
            ["1-1.in"], validate_archive(self.archive, self.countertests)
        )

    def test_rejects_stale_archive(self) -> None:
        self.source.write_bytes(b"2\n")

        with self.assertRaisesRegex(ContestError, "out of sync"):
            validate_archive(self.archive, self.countertests)


class WorkspaceTest(unittest.TestCase):
    def test_build_is_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            countertests = root / "countertests"
            countertests.mkdir()
            (countertests / "2-1.in").write_text("2\n", encoding="utf-8")
            (countertests / "1-1.in").write_text("1\n", encoding="utf-8")
            workspace = SubmissionWorkspace(
                root=root,
                countertests=countertests,
                archive=root / "submission.zip",
                results=root / "results",
                verifier=root / "verify.py",
            )

            build_archive(workspace)
            first = workspace.archive.read_bytes()
            build_archive(workspace)

            self.assertEqual(first, workspace.archive.read_bytes())
            self.assertEqual(
                ["1-1.in", "2-1.in"],
                validate_archive(workspace.archive, countertests),
            )

    def test_rejects_workspace_outside_repository(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ContestError, "inside the repository"):
                resolve_workspace(directory)

    def test_doctor_explains_missing_access_without_browser(self) -> None:
        with tempfile.TemporaryDirectory(dir=contest.ROOT) as directory:
            root = Path(directory)
            countertests = root / "countertests"
            countertests.mkdir()
            (countertests / "1-1.in").write_text("1\n", encoding="utf-8")
            (root / "verify.py").write_text("raise SystemExit(0)\n", encoding="utf-8")
            workspace = SubmissionWorkspace(
                root=root,
                countertests=countertests,
                archive=root / "submission.zip",
                results=root / "results",
                verifier=root / "verify.py",
            )
            missing_token = root / "missing.token"
            missing_official = root / "missing-official"

            with (
                patch.dict(os.environ, {"HACK_TOKEN": ""}),
                patch.object(contest, "TOKEN_FILE", missing_token),
                patch.object(contest, "OFFICIAL_PROBLEMS", missing_official),
            ):
                report = doctor(workspace)

            guidance = " ".join(report["actions"])
            self.assertFalse(report["ready_to_submit"])
            self.assertIn("python contest.py configure", guidance)
            self.assertIn("Playwright", guidance)
            self.assertIn("python contest.py setup-official", guidance)

    def test_discovery_does_not_guess_between_two_changed_solutions(self) -> None:
        solutions = contest.ROOT / "solutions"
        with (
            tempfile.TemporaryDirectory(dir=solutions, prefix="discovery-a-") as first,
            tempfile.TemporaryDirectory(dir=solutions, prefix="discovery-b-") as second,
        ):
            for directory in (first, second):
                root = Path(directory)
                countertests = root / "countertests"
                countertests.mkdir()
                (countertests / "1-1.in").write_text("1\n", encoding="utf-8")
                (root / "verify.py").write_text("raise SystemExit(0)\n", encoding="utf-8")

            report = discover_workspaces()

        discovered = [item for item in report["workspaces"] if "discovery-" in item["workspace"]]
        self.assertEqual(2, len(discovered))
        self.assertIsNone(report["recommended"])


if __name__ == "__main__":
    unittest.main()
