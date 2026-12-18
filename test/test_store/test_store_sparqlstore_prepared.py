"""
Tests that `SPARQLStore` and `SPARQLUpdateStore` accept objects made by
`prepareQuery()` and `prepareUpdate()`. No network access is needed: the
query text that would be sent to the endpoint is captured instead.
"""

from __future__ import annotations

from typing import Any

import pytest

from rdflib import Graph
from rdflib.plugins.sparql import prepareQuery, prepareUpdate
from rdflib.plugins.sparql.algebra import translateQuery
from rdflib.plugins.sparql.parser import parseQuery, parseUpdate
from rdflib.plugins.stores.sparqlstore import SPARQLStore, SPARQLUpdateStore

EX = "http://example.org/"


@pytest.fixture
def query_store(monkeypatch: pytest.MonkeyPatch) -> tuple[SPARQLStore, list[str]]:
    sent: list[str] = []
    store = SPARQLStore("http://example.org/sparql")
    monkeypatch.setattr(
        store, "_query", lambda query, *args, **kwargs: sent.append(query)
    )
    return store, sent


@pytest.fixture
def update_store() -> SPARQLUpdateStore:
    return SPARQLUpdateStore(
        query_endpoint="http://example.org/sparql",
        update_endpoint="http://example.org/update",
        autocommit=False,
    )


def test_prepared_query_with_namespace_and_base(
    query_store: tuple[SPARQLStore, list[str]],
) -> None:
    store, sent = query_store
    prepared = prepareQuery(
        "SELECT ?s WHERE { ?s a ex:Thing . ?s <rel> ?o }",
        initNs={"ex": EX},
        base="http://example.org/base/",
    )
    Graph(store).query(prepared)

    assert len(sent) == 1
    assert f"PREFIX ex: <{EX}>" in sent[0]
    assert "BASE <http://example.org/base/>" in sent[0]
    # The text sent to the endpoint is valid SPARQL.
    parseQuery(sent[0])


def test_prepared_query_namespace_beats_call_namespace(
    query_store: tuple[SPARQLStore, list[str]],
) -> None:
    store, sent = query_store
    prepared = prepareQuery("SELECT ?s WHERE { ?s a ex:Thing }", initNs={"ex": EX})
    store.query(prepared, initNs={"ex": "http://other.example/"})

    assert sent[0].count("PREFIX ex:") == 1
    assert f"PREFIX ex: <{EX}>" in sent[0]
    parseQuery(sent[0])


def test_prepared_update_in_named_graph(update_store: SPARQLUpdateStore) -> None:
    prepared = prepareUpdate(
        "INSERT DATA { ex:a ex:b ex:c }",
        initNs={"ex": EX},
    )
    update_store.update(prepared, queryGraph="urn:g")

    edit = update_store._edits[-1]  # type: ignore[index]
    assert f"PREFIX ex: <{EX}>" in edit
    assert "GRAPH <urn:g>" in edit
    parseUpdate(edit)


def test_unprepared_object_is_rejected(
    query_store: tuple[SPARQLStore, list[str]],
) -> None:
    store, sent = query_store
    algebra: Any = translateQuery(parseQuery("SELECT * WHERE { ?s ?p ?o }"))
    with pytest.raises(TypeError, match="prepareQuery"):
        store.query(algebra)
    assert sent == []


def test_string_query_unchanged(
    query_store: tuple[SPARQLStore, list[str]],
) -> None:
    store, sent = query_store
    store.query("SELECT * WHERE { ?s ?p ?o }")
    assert sent == ["SELECT * WHERE { ?s ?p ?o }"]
