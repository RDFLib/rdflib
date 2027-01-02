from __future__ import annotations

import pathlib

import pytest

from rdflib.contrib.rdf4j import has_httpx

pytestmark = pytest.mark.skipif(
    not has_httpx, reason="skipping rdf4j tests, httpx not available"
)

if has_httpx:
    from rdflib.contrib.graphdb import GraphDBClient
    from rdflib.contrib.graphdb.client import Repository


@pytest.mark.testcontainer
def test_graphdb_size(client: GraphDBClient, repository: Repository):
    size = client.graphdb_repositories.size(repository.identifier)
    assert size.inferred == 0 and size.total == 0 and size.explicit == 0

    with open(
        pathlib.Path(__file__).parent.parent.parent / "data/quads-1.nq", "rb"
    ) as file:
        repository.overwrite(file)
    size = client.graphdb_repositories.size(repository.identifier)
    assert size.inferred == 0 and size.total == 2 and size.explicit == 2
