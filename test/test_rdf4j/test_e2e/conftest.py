import pathlib
from importlib.util import find_spec

import pytest

from rdflib import Dataset
from rdflib.contrib.rdf4j import has_httpx
from rdflib.contrib.rdf4j.exceptions import RepositoryNotFoundError
from rdflib.namespace import NamespaceManager
from rdflib.plugins.stores.rdf4j import RDF4JStore

has_testcontainers = find_spec("testcontainers") is not None

pytestmark = pytest.mark.skipif(
    not (has_httpx and has_testcontainers),
    reason="skipping rdf4j tests, httpx or testcontainers is not available",
)

if has_httpx and has_testcontainers:
    from rdflib.contrib.graphdb import GraphDBClient
    from rdflib.contrib.rdf4j import RDF4JClient

    @pytest.fixture(scope="function", params=[RDF4JClient, GraphDBClient])
    def client(graphdb_url: str, request):
        with request.param(graphdb_url, auth=("admin", "admin")) as client:
            yield client
            try:
                client.repositories.delete("test-repo")
            except (RepositoryNotFoundError, RuntimeError):
                pass

    @pytest.fixture(scope="function")
    def repo(client: RDF4JClient):
        config_path = (
            pathlib.Path(__file__).parent / "repo-configs/test-repo-config.ttl"
        )
        with open(config_path) as file:
            config = file.read()

        repo = client.repositories.create("test-repo", config)
        assert repo.identifier == "test-repo"
        return repo

    @pytest.fixture(scope="function")
    def ds(graphdb_url: str):
        store = RDF4JStore(
            graphdb_url,
            "test-repo",
            auth=("admin", "admin"),
            create=True,
        )
        try:
            ds = Dataset(store)
            ds.namespace_manager = NamespaceManager(ds, "none")
            yield ds
        finally:
            try:
                store.client.repositories.delete("test-repo")
            finally:
                store.close()
