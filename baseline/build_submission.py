#!/usr/bin/env python3
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parent
COUNTERTESTS = ROOT / "countertests"
ARCHIVE = ROOT / "submission.zip"


def main() -> None:
    sources = sorted(COUNTERTESTS.glob("*.in"))
    if not sources:
        raise SystemExit(f"Тестовые входы не найдены: {COUNTERTESTS}")

    temporary = ARCHIVE.with_suffix(ARCHIVE.suffix + ".tmp")
    with ZipFile(temporary, "w") as archive:
        for source in sources:
            entry = ZipInfo(source.name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.compress_type = ZIP_DEFLATED
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, source.read_bytes())
    temporary.replace(ARCHIVE)
    print(f"Собран {ARCHIVE.name}: тестовых входов — {len(sources)}")


if __name__ == "__main__":
    main()
