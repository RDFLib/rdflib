from __future__ import annotations

from collections.abc import Iterator

import pytest

from rdflib.contrib.rdf4j import has_httpx
from test.utils.graphdb import (
    TEST_REPO_ID,
    graphdb_repository_config,
    temporary_repository,
)

if has_httpx:
    from rdflib.contrib.graphdb import GraphDBClient
    from rdflib.contrib.graphdb.client import Repository


@pytest.fixture
def client(graphdb_url: str) -> Iterator[GraphDBClient]:
    with GraphDBClient(graphdb_url, auth=("admin", "admin")) as client:
        yield client


def _repository(client: GraphDBClient) -> Iterator[Repository]:
    with temporary_repository(
        client, TEST_REPO_ID, graphdb_repository_config(TEST_REPO_ID)
    ) as repo:
        assert isinstance(repo, Repository)
        yield repo


@pytest.fixture
def repository(client: GraphDBClient) -> Iterator[Repository]:
    """Provide a fresh repository for tests that can change its state."""
    yield from _repository(client)


@pytest.fixture(scope="module")
def readonly_repository(graphdb_url: str) -> Iterator[Repository]:
    """Share the repository within one read-only module, keeping clients local."""
    with GraphDBClient(graphdb_url, auth=("admin", "admin")) as admin:
        yield from _repository(admin)
