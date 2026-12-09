from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from typing import TYPE_CHECKING, Any
from unittest.mock import patch
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from testcontainers.core.container import DockerContainer


DOCKER_REQUEST_TIMEOUT = 120


@contextmanager
def start_docker_container(container: "DockerContainer") -> Iterator[None]:
    """Start a test container with a socket timeout for implicit image pulls."""
    from docker.api.client import APIClient

    request = APIClient.request

    def request_with_timeout(
        api: APIClient, method: str, url: str, *args: Any, **kwargs: Any
    ) -> Any:
        # The SDK passes timeout=None for implicit image pulls, even when the
        # Docker client has a configured timeout. Testcontainers also creates a
        # separate client to start its cleanup container during startup.
        if (
            method == "POST"
            and urlsplit(url).path.endswith("/images/create")
            and kwargs.get("timeout") is None
        ):
            kwargs["timeout"] = DOCKER_REQUEST_TIMEOUT
        return request(api, method, url, *args, **kwargs)

    with ExitStack() as stack:
        with patch.object(APIClient, "request", request_with_timeout):
            stack.enter_context(container)
        yield
