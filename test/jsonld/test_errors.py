"""
JSON-LD error codes.
"""

from __future__ import annotations

import gc
import json
import pickle
import traceback
import weakref
from typing import assert_type

import pytest

from rdflib import Graph
from rdflib.plugins.shared.jsonld import errors


def test_failed_parses_keep_nothing_alive() -> None:
    """
    Each failed parse raises a new exception, so its traceback does not grow
    with earlier failures and does not keep their graphs alive.
    """
    data = json.dumps({"@context": {"@import": 5}, "@id": "http://example.org/s"})
    graphs: weakref.WeakSet[Graph] = weakref.WeakSet()
    frames = []
    for _ in range(3):
        graph = Graph()
        graphs.add(graph)
        with pytest.raises(errors.JSONLDException) as exc_info:
            graph.parse(data=data, format="json-ld")
        frames.append(len(traceback.extract_tb(exc_info.tb)))
        del graph, exc_info
    gc.collect()
    assert len(graphs) == 0
    assert frames[0] == frames[-1]


@pytest.mark.parametrize("name", [name for name in vars(errors) if name.isupper()])
def test_error_code(name: str) -> None:
    """
    Each error code is a `JSONLDException` subclass that `except` can catch,
    whose message is the code, whose repr names the class, and whose
    exceptions survive pickling.
    """
    error = getattr(errors, name)
    with pytest.raises(error, match=f"^{error.code}$") as exc_info:
        raise error
    assert isinstance(exc_info.value, errors.JSONLDException)
    assert repr(exc_info.value) == f"{name}({error.code!r})"
    assert repr(pickle.loads(pickle.dumps(exc_info.value))) == repr(exc_info.value)


def test_except_narrows_to_the_code() -> None:
    """
    Type checkers see an error code as a class, so `except` narrows to it. A
    custom message replaces the code as message.
    """
    try:
        raise errors.INVALID_CONTEXT_ENTRY("custom message")
    except errors.INVALID_CONTEXT_ENTRY as error:
        assert_type(error, errors.INVALID_CONTEXT_ENTRY)
        assert str(error) == "custom message"
        assert error.code == "invalid context entry"
