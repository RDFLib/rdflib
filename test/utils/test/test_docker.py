from collections.abc import Iterator
from contextlib import contextmanager
from unittest.mock import Mock, patch

import pytest

from test.utils.docker import start_docker_container


def test_startup_bounds_pulls_from_both_docker_clients() -> None:
    client = pytest.importorskip("docker.api.client")
    with (
        client.APIClient(base_url="http://localhost:2375", version="1.43") as api,
        patch("requests.sessions.Session.request") as send,
    ):
        response = Mock(text="")
        send.return_value = response

        stopped = False

        @contextmanager
        def container() -> Iterator[None]:
            nonlocal stopped
            with client.APIClient(
                base_url="http://localhost:2375", version="1.43"
            ) as reaper_api:
                reaper_api.pull("example.org/cleanup-image", auth_config={})
            api.pull("example.org/test-image", auth_config={})
            api.get("http://localhost:2375/version", timeout=5)

            try:
                yield
            finally:
                stopped = True

        with start_docker_container(container()):
            assert not stopped
            assert [call.kwargs["timeout"] for call in send.call_args_list] == [
                120,
                120,
                5,
            ]
            api.pull("example.org/test-image", auth_config={})
            assert send.call_args.kwargs["timeout"] is None
        assert stopped
