import re
import runpy
from io import BytesIO
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest


class InterruptedDownload(BytesIO):
    def read(self, size: int | None = -1) -> bytes:
        if self.tell() > 0:
            raise TimeoutError("download stalled after receiving data")
        return super().read(size)


@pytest.fixture
def fetcher() -> dict[str, Any]:
    script = Path(__file__).resolve().parents[1] / "data" / "fetcher.py"
    with patch("urllib.request.urlopen", return_value=InterruptedDownload(b"partial")):
        return runpy.run_path(str(script))


def test_file_download_preserves_fixture_on_timeout(
    tmp_path: Path, fetcher: dict[str, Any]
) -> None:
    fixture = tmp_path / "fixture.ttl"
    fixture.write_bytes(b"original")
    resource = fetcher["FileResource"]("https://example.org/fixture.ttl", fixture)

    with pytest.raises(TimeoutError, match="stalled after receiving data"):
        resource.fetch(tmp_path)

    assert fixture.read_bytes() == b"original"


def test_archive_download_preserves_fixtures_on_timeout(
    tmp_path: Path, fetcher: dict[str, Any]
) -> None:
    destination = tmp_path / "fixtures"
    destination.mkdir()
    fixture = destination / "fixture.ttl"
    fixture.write_bytes(b"original")
    resource = fetcher["ArchiveResource"](
        "https://example.org/fixtures.zip",
        destination,
        fetcher["ArchiveType"].ZIP,
        re.compile(r"(.+)"),
    )

    with pytest.raises(TimeoutError, match="stalled after receiving data"):
        resource.fetch(tmp_path)

    assert fixture.read_bytes() == b"original"
