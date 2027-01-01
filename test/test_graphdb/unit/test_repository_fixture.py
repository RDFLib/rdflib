"""Repository setup failures must not affect later tests on the same worker."""

from __future__ import annotations

import pytest

from rdflib.contrib.rdf4j import has_httpx
from rdflib.contrib.rdf4j.exceptions import RepositoryNotHealthyError
from test.utils.graphdb import temporary_repository

pytestmark = pytest.mark.skipif(not has_httpx, reason="httpx not available")

if has_httpx:
    import httpx2 as httpx

    from rdflib.contrib.graphdb import GraphDBClient
    from rdflib.contrib.rdf4j import RDF4JClient


@pytest.mark.parametrize("name", ["test-repo", "quad-count"])
def test_failed_health_check_releases_repository(
    name: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    exists = False
    healthy = False

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal exists
        assert request.url.path == f"/repositories/{name}"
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
    client_type = GraphDBClient if name == "test-repo" else RDF4JClient
    with client_type(url, transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(RepositoryNotHealthyError):
            with temporary_repository(client, name, ""):
                pytest.fail("Expected setup to fail")

        healthy = True
        with RDF4JClient(url, transport=httpx.MockTransport(respond)) as other:
            other.repositories.create(name, "")
            # A conflict must leave the other client's repository alone.
            with pytest.raises(httpx.HTTPStatusError) as exc:
                with temporary_repository(client, name, ""):
                    pytest.fail("Expected a conflict")
            assert exc.value.response.status_code == 409
            assert exists
