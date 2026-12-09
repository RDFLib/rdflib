from unittest.mock import MagicMock, Mock, patch

import pytest

from test.utils.docker import start_docker_container


def test_startup_bounds_pulls_from_both_docker_clients() -> None:
    docker = pytest.importorskip("docker")
    with (
        docker.APIClient(base_url="http://localhost:2375", version="1.43") as api,
        patch("requests.sessions.Session.request") as send,
    ):
        response = Mock(text="")
        send.return_value = response

        def start() -> None:
            with docker.APIClient(
                base_url="http://localhost:2375", version="1.43"
            ) as reaper_api:
                reaper_api.pull("example.org/cleanup-image", auth_config={})
            api.pull("example.org/test-image", auth_config={})
            api.get("http://localhost:2375/version", timeout=5)

        container = MagicMock()
        container.__enter__.side_effect = start
        with start_docker_container(container):
            assert [call.kwargs["timeout"] for call in send.call_args_list] == [
                120,
                120,
                5,
            ]
            api.pull("example.org/test-image", auth_config={})
            assert send.call_args.kwargs["timeout"] is None
        container.__exit__.assert_called_once_with(None, None, None)
