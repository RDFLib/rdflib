"""One GraphDB server per pytest worker, shared by the two client suites."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from test.utils.docker import DOCKER_REQUEST_TIMEOUT, start_docker_container


@pytest.fixture(scope="session")
def graphdb_url() -> Iterator[str]:
    pytest.importorskip("testcontainers")
    from testcontainers.core.container import DockerContainer
    from testcontainers.core.image import DockerImage
    from testcontainers.core.waiting_utils import wait_for_logs

    root = Path(__file__).resolve().parents[1]
    with DockerImage(
        str(root / "docker" / "graphdb"),
        clean_up=False,
        timeout=DOCKER_REQUEST_TIMEOUT,
    ) as image:
        container = DockerContainer(str(image)).with_exposed_ports(7200)
        container.with_env("GDB_JAVA_OPTS", "-Xmx2g")
        container.with_volume_mapping(
            str(root / "test_graphdb" / "data"), "/root/graphdb-import"
        )
        with start_docker_container(container):
            wait_for_logs(container, "Started GraphDB")
            yield f"http://{container.get_container_host_ip()}:{container.get_exposed_port(7200)}/"
