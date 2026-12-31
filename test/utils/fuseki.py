"""Isolated Fuseki servers for the two default graph behaviours under test."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from test.utils.docker import DOCKER_REQUEST_TIMEOUT, start_docker_container


@pytest.fixture(scope="session")
def fuseki_image() -> Iterator[str]:
    from testcontainers.core.image import DockerImage

    context = Path(__file__).resolve().parents[1] / "docker" / "fuseki"
    with DockerImage(context, clean_up=False, timeout=DOCKER_REQUEST_TIMEOUT) as image:
        yield str(image)


def _serve(image: str, *, union: bool) -> Iterator[str]:
    from testcontainers.core.container import DockerContainer
    from testcontainers.core.wait_strategies import HttpWaitStrategy

    container = DockerContainer(image).with_exposed_ports(3030)
    if union:
        container.with_command(["--conf", "/opt/fuseki/union.ttl"])
    container.waiting_for(HttpWaitStrategy(3030, "/$/ping").with_startup_timeout(60))
    with start_docker_container(container):
        yield f"http://{container.get_container_host_ip()}:{container.get_exposed_port(3030)}/db"


@pytest.fixture(scope="session")
def fuseki_dataset(fuseki_image: str) -> Iterator[str]:
    """Dataset requires a default graph separate from the named graphs."""
    yield from _serve(fuseki_image, union=False)


@pytest.fixture(scope="session")
def fuseki_union(fuseki_image: str) -> Iterator[str]:
    """ConjunctiveGraph requires the union of the named graphs."""
    yield from _serve(fuseki_image, union=True)
