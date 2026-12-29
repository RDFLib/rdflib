"""Network test configuration shared by the test suite and library doctests."""

import socket
from collections.abc import Collection, Iterable, Iterator
from pathlib import Path

import pytest


@pytest.fixture
def network_timeout() -> Iterator[None]:
    previous = socket.getdefaulttimeout()
    socket.setdefaulttimeout(30)
    try:
        yield
    finally:
        socket.setdefaulttimeout(previous)


@pytest.fixture(autouse=True)
def webtest_timeout(request: pytest.FixtureRequest) -> None:
    if request.node.get_closest_marker("webtest") or {
        "function_httpmock",
        "function_httpmocks",
        "http_file_server",
    }.intersection(request.fixturenames):
        request.getfixturevalue("network_timeout")


EXTRA_MARKERS: dict[tuple[str | None, str], Collection[pytest.MarkDecorator | str]] = {
    ("rdflib/__init__.py", "rdflib"): [pytest.mark.webtest],
    ("rdflib/term.py", "rdflib.term.Literal.normalize"): [pytest.mark.webtest],
    ("rdflib/extras/infixowl.py", "rdflib.extras.infixowl"): [pytest.mark.webtest],
    (
        "rdflib/plugins/stores/sparqlstore.py",
        "rdflib.plugins.stores.sparqlstore.SPARQLStore",
    ): [pytest.mark.webtest],
}


PROJECT_ROOT = Path(__file__).parent


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config: pytest.Config, items: Iterable[pytest.Item]):
    for item in items:
        parent_name = (
            Path(item.parent.module.__file__).relative_to(PROJECT_ROOT).as_posix()
            if item.parent is not None
            and isinstance(item.parent, pytest.Module)
            and item.parent.module is not None
            else None
        )
        if (parent_name, item.name) in EXTRA_MARKERS:
            extra_markers = EXTRA_MARKERS[(parent_name, item.name)]
            for extra_marker in extra_markers:
                item.add_marker(extra_marker)
