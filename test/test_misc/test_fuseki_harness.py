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
@pytest.mark.parametrize("curl_exit", [28, 0], ids=["timeout", "checksum-mismatch"])
def test_failed_fuseki_download_leaves_empty_cache(
    tmp_path: Path, curl_exit: int
) -> None:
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
exit "$CURL_EXIT"
""",
        encoding="utf-8",
    )
    curl.chmod(0o755)
    cache = tmp_path / "cache"
    # Observe the shared cache at verification time, before cleanup can hide
    # an archive that another process could already have opened.
    checker = tmp_path / "shasum"
    checker.write_text(
        '#!/bin/sh\nls "$XDG_CACHE_HOME" > "$CHECK_LOG"\nexit 1\n',
        encoding="utf-8",
    )
    checker.chmod(0o755)
    checked = tmp_path / "checked"
    requests = tmp_path / "requests"
    result = subprocess.run(
        ["bash", str(harness), "true"],
        env={
            **os.environ,
            "PATH": f"{tmp_path}{os.pathsep}{os.environ.get('PATH', '')}",
            "XDG_CACHE_HOME": str(cache),
            "LOCALSTATEDIR": str(tmp_path / "fuseki"),
            "REQUEST_LOG": str(requests),
            "CHECK_LOG": str(checked),
            "CURL_EXIT": str(curl_exit),
        },
        capture_output=True,
        text=True,
        timeout=10,
    )

    urls = requests.read_text(encoding="utf-8").splitlines()
    assert "https://dlcdn.apache.org/" in urls[0]
    if curl_exit:
        assert result.returncode == curl_exit, result.stderr
        assert len(urls) == 2
        assert "https://archive.apache.org/" in urls[1]
    else:
        assert result.returncode != 0, result.stderr
        assert not any(
            name.endswith((".tar.gz", ".sha512"))
            for name in checked.read_text(encoding="utf-8").splitlines()
        )
    assert list(cache.iterdir()) == []
