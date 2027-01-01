import pathlib
from importlib.util import find_spec

import pytest

from rdflib import Dataset
from rdflib.contrib.rdf4j import has_httpx
from rdflib.contrib.rdf4j.exceptions import RepositoryNotFoundError
from rdflib.namespace import NamespaceManager
from rdflib.plugins.stores.rdf4j import RDF4JStore
from test.utils.graphdb import temporary_repository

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
            # test_client_close_method closes its client without creating a repo.
            if client.http_client.is_closed:
                return
            try:
                client.repositories.delete("test-repo")
            except RepositoryNotFoundError:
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
        auth = ("admin", "admin")
        config = pathlib.Path(__file__).parent / "repo-configs/test-repo-config.ttl"
        with RDF4JClient(graphdb_url, auth=auth) as admin:
            with temporary_repository(admin, "test-repo", config.read_text()):
                store = RDF4JStore(graphdb_url, "test-repo", auth=auth)
                try:
                    ds = Dataset(store)
                    ds.namespace_manager = NamespaceManager(ds, "none")
                    yield ds
                finally:
                    store.close()
