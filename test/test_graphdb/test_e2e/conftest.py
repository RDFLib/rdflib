from __future__ import annotations

from collections.abc import Iterator
from contextlib import suppress
from pathlib import Path

import pytest

from rdflib.contrib.rdf4j import has_httpx
from rdflib.contrib.rdf4j.exceptions import RepositoryNotFoundError

if has_httpx:
    from rdflib.contrib.graphdb import GraphDBClient


@pytest.fixture
def client(graphdb_url: str) -> Iterator[GraphDBClient]:
    with GraphDBClient(graphdb_url, auth=("admin", "admin")) as client:
        yield client


def _repository(client: GraphDBClient) -> Iterator[None]:
    config = Path(__file__).parent / "repo-configs/test-graphdb-repo-config.ttl"
    # Split create() at the PUT so cleanup covers the subsequent health check
    # but cannot delete an existing repository if creation was rejected.
    client.http_client.put(
        "/repositories/test-repo",
        headers={"Content-Type": "text/turtle"},
        content=config.read_text(),
    ).raise_for_status()
    try:
        repo = client.repositories.get("test-repo")
        assert repo.identifier == "test-repo"
        yield
    finally:
        # The repository deletion test removes it itself.
        with suppress(RepositoryNotFoundError):
            client.repositories.delete("test-repo")


@pytest.fixture
def repository(client: GraphDBClient) -> Iterator[None]:
    """Provide a fresh repository for tests that can change its state."""
    yield from _repository(client)


@pytest.fixture(scope="module")
def readonly_repository(graphdb_url: str) -> Iterator[None]:
    """Share the repository within one read-only module, keeping clients local."""
    with GraphDBClient(graphdb_url, auth=("admin", "admin")) as admin:
        yield from _repository(admin)
