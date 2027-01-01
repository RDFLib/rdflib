from __future__ import annotations

import sys
from contextlib import ExitStack
from pathlib import Path

import pytest

# This is here so that asserts from these modules are formatted for human
# readibility.
pytest.register_assert_rewrite("test.utils")

from collections.abc import Generator, Iterable

from rdflib import Graph
from test.utils.audit import AuditHookDispatcher
from test.utils.http import ctx_http_server
from test.utils.httpfileserver import HTTPFileServer

from .data import TEST_DATA_DIR
from .utils.earl import EARLReporter
from .utils.httpservermock import ServedBaseHTTPServerMock

pytest_plugins = [EARLReporter.__module__, "test.utils.fuseki", "test.utils.graphdb"]


@pytest.fixture(scope="session")
def http_file_server() -> Generator[HTTPFileServer, None, None]:
    host = "127.0.0.1"
    server = HTTPFileServer((host, 0))
    with ctx_http_server(server) as served:
        yield served


@pytest.fixture(scope="session")
def rdfs_graph() -> Graph:
    return Graph().parse(TEST_DATA_DIR / "defined_namespaces/rdfs.ttl", format="turtle")


_ServedBaseHTTPServerMocks = tuple[ServedBaseHTTPServerMock, ServedBaseHTTPServerMock]


@pytest.fixture(scope="session")
def _session_function_httpmocks() -> Generator[_ServedBaseHTTPServerMocks, None, None]:
    """
    This fixture is session scoped, but it is reset for each function in
    :func:`function_httpmock`. This should not be used directly.
    """
    with (
        ServedBaseHTTPServerMock() as httpmock_a,
        ServedBaseHTTPServerMock() as httpmock_b,
    ):
        yield httpmock_a, httpmock_b


@pytest.fixture(scope="function")
def function_httpmock(
    _session_function_httpmocks: _ServedBaseHTTPServerMocks,
) -> Generator[ServedBaseHTTPServerMock, None, None]:
    """
    HTTP server mock that is reset for each test function.
    """
    mock, _ = _session_function_httpmocks
    mock.reset()
    yield mock


@pytest.fixture(scope="function")
def function_httpmocks(
    _session_function_httpmocks: _ServedBaseHTTPServerMocks,
) -> Generator[tuple[ServedBaseHTTPServerMock, ServedBaseHTTPServerMock], None, None]:
    """
    Alternative HTTP server mock that is reset for each test function.

    This exists in case a tests needs to work with two different HTTP servers.
    """
    mock_a, mock_b = _session_function_httpmocks
    mock_a.reset()
    mock_b.reset()
    yield mock_a, mock_b


@pytest.fixture(scope="session", autouse=True)
def audit_hook_dispatcher() -> Generator[AuditHookDispatcher, None, None]:
    dispatcher = AuditHookDispatcher()
    sys.addaudithook(dispatcher.audit)
    yield dispatcher


@pytest.fixture(scope="function")
def exit_stack() -> Generator[ExitStack, None, None]:
    with ExitStack() as stack:
        yield stack


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config: pytest.Config, items: Iterable[pytest.Item]):
    for item in items:
        # Keep one GraphDB server per client package. Only the native RDF4J
        # quad-count cases start a separate server.
        if "testcontainer" in item.keywords and config.pluginmanager.hasplugin("xdist"):
            package = item.path.relative_to(Path(__file__).parent).parts[0]
            if (
                isinstance(item, pytest.Function)
                and "quad_count_server" in item.fixturenames
                and item.callspec.params["quad_count_server"] == "rdf4j"
            ):
                group = "quad_count"
            elif package in {"test_graphdb", "test_rdf4j"}:
                group = package
            else:
                group = "fuseki"
            item.add_marker(pytest.mark.xdist_group(group))
        if (
            not config.getoption("--public-endpoints")
            and "public_endpoints" in item.keywords
        ):
            item.add_marker(
                pytest.mark.skip(reason="need --public-endpoints option to run")
            )


def pytest_addoption(parser):
    """Add optional pytest markers to run tests on public endpoints."""
    parser.addoption(
        "--public-endpoints",
        action="store_true",
        default=False,
        help="run tests that require public SPARQL endpoints",
    )


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "public_endpoints: mark tests that require public SPARQL endpoints"
    )
