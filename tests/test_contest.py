import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from contest import ContestError, validate_archive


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


if __name__ == "__main__":
    unittest.main()
