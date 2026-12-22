from collections.abc import Iterator
from unittest.mock import Mock, call, patch
from urllib.error import URLError

import pytest

from rdflib import Graph
from rdflib.query import Result
from test.utils import helper


def test_query_retries_connection_reset_while_loading_bindings() -> None:
    def interrupted_bindings() -> Iterator[dict]:
        yield {}
        raise ConnectionResetError

    interrupted = Result("SELECT")
    interrupted.bindings = interrupted_bindings()
    complete = Result("SELECT")
    graph = Mock(spec=Graph)
    graph.query.side_effect = [URLError(ConnectionResetError()), interrupted, complete]

    with patch("test.utils.helper.time.sleep") as sleep:
        result = helper.query_with_retry(graph, "SELECT * WHERE {}")

    assert result is complete
    assert sleep.call_args_list == [call(0.1), call(0.15)]


def test_query_raises_last_connection_reset_after_retry_limit() -> None:
    graph = Mock(spec=Graph)
    errors = [ConnectionResetError() for _ in range(helper.MAX_RETRY)]
    graph.query.side_effect = errors

    with patch("test.utils.helper.time.sleep") as sleep:
        with pytest.raises(ConnectionResetError) as exc:
            helper.query_with_retry(graph, "SELECT * WHERE {}")

    assert exc.value is errors[-1]
    assert graph.query.call_count == helper.MAX_RETRY
    assert sleep.call_count == helper.MAX_RETRY - 1


def test_query_does_not_retry_unrelated_os_errors() -> None:
    graph = Mock(spec=Graph)
    graph.query.side_effect = PermissionError

    with patch("test.utils.helper.time.sleep") as sleep:
        with pytest.raises(PermissionError):
            helper.query_with_retry(graph, "SELECT * WHERE {}")

    graph.query.assert_called_once()
    sleep.assert_not_called()
