"""Network test configuration shared by the test suite and library doctests."""

import socket
from collections.abc import Iterator
from email.message import Message
from pathlib import Path
from urllib.request import Request
from urllib.response import addinfourl

import pytest


@pytest.fixture
def network_timeout() -> Iterator[None]:
    previous = socket.getdefaulttimeout()
    socket.setdefaulttimeout(30)
    try:
        yield
    finally:
        socket.setdefaulttimeout(previous)


@pytest.fixture
def example_documents(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the examples' original URLs and parse local RDF/XML responses."""
    documents = {
        "http://www.w3.org/2000/10/swap/test/meet/blue.rdf": "blue.rdf",
        "http://www.w3.org/2002/07/owl": "owl.rdf",
    }

    def open_document(request: Request) -> addinfourl:
        url = request.full_url
        path = Path(__file__).parent / "test/data/offline" / documents[url]
        headers = Message()
        headers["Content-Type"] = "application/rdf+xml"
        return addinfourl(path.open("rb"), headers, url, 200)

    monkeypatch.setattr("rdflib.parser.urlopen", open_document)


@pytest.fixture(autouse=True)
def configure_network(request: pytest.FixtureRequest) -> None:
    if request.node.name in {"rdflib", "rdflib.extras.infixowl"}:
        request.getfixturevalue("example_documents")
    if request.node.get_closest_marker("public_endpoints") or {
        "function_httpmock",
        "function_httpmocks",
        "http_file_server",
    }.intersection(request.fixturenames):
        request.getfixturevalue("network_timeout")
