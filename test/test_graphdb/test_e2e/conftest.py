from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from rdflib.contrib.rdf4j import has_httpx
from test.utils.graphdb import temporary_repository

if has_httpx:
    from rdflib.contrib.graphdb import GraphDBClient


@pytest.fixture
def client(graphdb_url: str) -> Iterator[GraphDBClient]:
    with GraphDBClient(graphdb_url, auth=("admin", "admin")) as client:
        yield client


def _repository(client: GraphDBClient) -> Iterator[None]:
    config = Path(__file__).parent / "repo-configs/test-graphdb-repo-config.ttl"
    with temporary_repository(client, "test-repo", config.read_text()):
        yield


@pytest.fixture
def repository(client: GraphDBClient) -> Iterator[None]:
    """Provide a fresh repository for tests that can change its state."""
    yield from _repository(client)


@pytest.fixture(scope="module")
def readonly_repository(graphdb_url: str) -> Iterator[None]:
    """Share the repository within one read-only module, keeping clients local."""
    with GraphDBClient(graphdb_url, auth=("admin", "admin")) as admin:
        yield from _repository(admin)
