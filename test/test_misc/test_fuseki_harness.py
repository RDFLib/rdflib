import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.skipif(
    sys.platform == "win32" or shutil.which("bash") is None,
    reason="the Fuseki harness runs under Bash on Unix",
)
def test_timed_out_fuseki_download_leaves_empty_cache(tmp_path: Path) -> None:
    harness = Path(__file__).resolve().parents[2] / "with-fuseki.sh"
    if not harness.is_file():
        pytest.skip("The Fuseki harness is omitted from the source distribution")

    curl = tmp_path / "curl"
    curl.write_text(
        """#!/usr/bin/env bash
printf '%s\\n' "$*" >> "$REQUEST_LOG"
while [ "$#" -gt 0 ]; do
    case "$1" in
        --remove-on-error) exit 2 ;;
        -o) shift; output=$1 ;;
    esac
    shift
done
printf 'incomplete archive' > "$output"
exit 28
""",
        encoding="utf-8",
    )
    curl.chmod(0o755)
    cache = tmp_path / "cache"
    requests = tmp_path / "requests"
    result = subprocess.run(
        ["bash", str(harness), "true"],
        env={
            **os.environ,
            "PATH": f"{tmp_path}{os.pathsep}{os.environ.get('PATH', '')}",
            "XDG_CACHE_HOME": str(cache),
            "LOCALSTATEDIR": str(tmp_path / "fuseki"),
            "REQUEST_LOG": str(requests),
        },
        capture_output=True,
        text=True,
        timeout=10,
    )

    assert result.returncode == 28, result.stderr
    primary, fallback = requests.read_text(encoding="utf-8").splitlines()
    assert "https://dlcdn.apache.org/" in primary
    assert "https://archive.apache.org/" in fallback
    assert list(cache.iterdir()) == []
