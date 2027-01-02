from importlib.util import find_spec

import pytest

from rdflib.contrib.rdf4j import has_httpx
from rdflib.contrib.rdf4j.exceptions import RepositoryNotFoundError
from test.utils.graphdb import TEST_REPO_ID

has_testcontainers = find_spec("testcontainers") is not None

pytestmark = pytest.mark.skipif(
    not (has_httpx and has_testcontainers),
    reason="skipping rdf4j tests, httpx or testcontainers not available",
)

if has_httpx and has_testcontainers:
    from rdflib.contrib.graphdb import GraphDBClient

    @pytest.fixture(scope="function")
    def client(graphdb_url: str):
        with GraphDBClient(graphdb_url, auth=("admin", "admin")) as client:
            yield client
            try:
                client.repositories.delete(TEST_REPO_ID)
            except (RepositoryNotFoundError, RuntimeError):
                pass
