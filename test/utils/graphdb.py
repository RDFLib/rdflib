"""One GraphDB server per pytest worker, shared by the two client suites."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from rdflib.contrib.rdf4j.exceptions import RepositoryNotFoundError
from test.utils.docker import DOCKER_REQUEST_TIMEOUT, start_docker_container

if TYPE_CHECKING:
    from rdflib.contrib.rdf4j import RDF4JClient
    from rdflib.contrib.rdf4j.client import Repository


TEST_REPO_ID = "test-repo"


def graphdb_repository_config(name: str) -> str:
    """Render the GraphDB test configuration with the requested repository ID."""
    template = (
        Path(__file__).resolve().parents[1]
        / "test_graphdb/test_e2e/repo-configs/test-graphdb-repo-config.ttl"
    )
    return template.read_text().format(repository_id=name)


@contextmanager
def temporary_repository(
    client: RDF4JClient, name: str, configuration: str
) -> Iterator[Repository]:
    """Own the repository only after a successful PUT, including during health checks."""
    # create() performs both steps, so it can fail after creating the repository.
    client.http_client.put(
        f"/repositories/{name}",
        headers={"Content-Type": "text/turtle"},
        content=configuration,
    ).raise_for_status()
    try:
        repo = client.repositories.get(name)
        assert repo.identifier == name
        yield repo
    finally:
        # The repository deletion test removes it itself.
        with suppress(RepositoryNotFoundError):
            client.repositories.delete(name)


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
