"""Repository setup failures must not affect later tests on the same worker."""

from __future__ import annotations

import pytest

from rdflib.contrib.rdf4j import has_httpx
from rdflib.contrib.rdf4j.exceptions import RepositoryNotHealthyError
from test.test_graphdb.test_e2e.conftest import _repository

pytestmark = pytest.mark.skipif(not has_httpx, reason="httpx not available")

if has_httpx:
    import httpx2 as httpx

    from rdflib.contrib.graphdb import GraphDBClient
    from rdflib.contrib.rdf4j import RDF4JClient


def test_failed_health_check_releases_repository(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    exists = False
    healthy = False

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal exists
        assert request.url.path == "/repositories/test-repo"
        if request.method == "PUT":
            if exists:
                return httpx.Response(409)
            exists = True
            return httpx.Response(204)
        if request.method == "POST":
            return httpx.Response(200 if healthy else 503)
        assert request.method == "DELETE"
        exists = False
        return httpx.Response(204)

    monkeypatch.setattr(RDF4JClient, "protocol", 12)
    url = "http://localhost/"
    with GraphDBClient(url, transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(RepositoryNotHealthyError):
            next(_repository(client))

        healthy = True
        with RDF4JClient(url, transport=httpx.MockTransport(respond)) as other:
            other.repositories.create("test-repo", "")
            # A conflict must leave the other client's repository alone.
            with pytest.raises(httpx.HTTPStatusError) as exc:
                next(_repository(client))
            assert exc.value.response.status_code == 409
            assert exists
