from __future__ import annotations

import json
import logging
import re
import socket
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from typing import ClassVar
from unittest.mock import patch

import pytest

from rdflib import Dataset, Graph, Literal, URIRef
from rdflib.namespace import FOAF, RDF, RDFS, XMLNS, XSD
from rdflib.plugins.stores.sparqlconnector import SPARQLConnector
from rdflib.plugins.stores.sparqlstore import SPARQLStore
from test.utils import helper
from test.utils.http import MethodName, MockHTTPResponse
from test.utils.httpservermock import ServedBaseHTTPServerMock


@pytest.mark.parametrize("measure", [len, bool], ids=["length", "truth"])
@pytest.mark.parametrize(
    "default_count, named_counts, expected",
    [
        pytest.param(0, [], 0, id="empty"),
        pytest.param(2, [], 2, id="default-only"),
        pytest.param(0, [("urn:g1", 2), ("urn:g2", 3)], 5, id="named-only"),
        pytest.param(1, [("urn:g1", 2), ("urn:g2", 3)], 6, id="mixed"),
    ],
)
def test_dataset_len_read_only(
    function_httpmock: ServedBaseHTTPServerMock,
    default_count: int,
    named_counts: list[tuple[str, int]],
    expected: int,
    measure: Callable[[Dataset], int],
) -> None:
    dataset = Dataset(store="SPARQLStore")
    dataset.open(f"{function_httpmock.url}/sparql")
    results = [
        {
            "head": {"vars": ["name"]},
            "results": {
                "bindings": [
                    {"name": {"type": "uri", "value": name}} for name, _ in named_counts
                ]
            },
        }
    ]
    for count in [count for _, count in named_counts] + [default_count]:
        results.append(
            {
                "head": {"vars": ["c"]},
                "results": {
                    "bindings": [
                        {
                            "c": {
                                "type": "literal",
                                "datatype": str(XSD.integer),
                                "value": str(count),
                            }
                        }
                    ]
                },
            }
        )
    for result in results:
        function_httpmock.responses[MethodName.GET].append(
            MockHTTPResponse(
                200,
                "OK",
                json.dumps(result).encode(),
                {"Content-Type": ["application/sparql-results+json"]},
            )
        )

    assert measure(dataset) == (expected if measure is len else bool(expected))


class TestSPARQLStoreGraph:
    """SPARQLStore Graph Tests

    !!! info "New Test Framework"
        This is a pytest based test class that replaces the older
        `unittest.TestCase` based classes for testing SPARQLStore functionality.
    """

    @pytest.mark.parametrize(
        "call, exception_type",
        [
            (
                lambda graph: graph.update("insert data {<urn:s> <urn:p> <urn:o>}"),
                TypeError,
            ),
            # Additional methods that modify graphs should be added here.
        ],
    )
    def test_graph_modify_fails(
        self, call: Callable[[Graph], None], exception_type: type[Exception]
    ) -> None:
        """
        Methods that modify the Graph fail.
        """
        graph = Graph(store="SPARQLStore")
        graph.open("http://something.invalid/", create=True)
        with pytest.raises(exception_type) as ctx:
            call(graph)
        pattern_str = r"read.*only"
        msg = f"{ctx.value}"
        assert re.search(pattern_str, msg, re.IGNORECASE) is not None, (
            f"exception text {msg!r} does not match regex {pattern_str!r}"
        )


@pytest.mark.usefixtures("network_timeout")
class TestSPARQLStoreFakeDBPedia:
    store_name = "SPARQLStore"
    path: ClassVar[str]
    httpmock: ClassVar[ServedBaseHTTPServerMock]

    @classmethod
    def setup_class(cls) -> None:
        cls.httpmock = ServedBaseHTTPServerMock()
        cls.path = f"{cls.httpmock.url}/sparql"

    @classmethod
    def teardown_class(cls) -> None:
        cls.httpmock.stop()

    def setup_method(self):
        self.httpmock.reset()
        self.graph = Graph(store="SPARQLStore")
        self.graph.open(self.path, create=True)
        ns = list(self.graph.namespaces())
        assert len(ns) > 0, ns

    def teardown_method(self):
        self.graph.close()

    def test_query(self):
        query = "select distinct ?Concept where {[] a ?Concept} LIMIT 1"
        _query = SPARQLConnector.query
        self.httpmock.responses[MethodName.GET].append(
            MockHTTPResponse(
                200,
                "OK",
                b"""\
<sparql xmlns="http://www.w3.org/2005/sparql-results#" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:schemaLocation="http://www.w3.org/2001/sw/DataAccess/rf1/result2.xsd">
 <head>
  <variable name="Concept"/>
 </head>
 <results distinct="false" ordered="true">
  <result>
   <binding name="Concept"><uri>http://www.w3.org/2000/01/rdf-schema#Datatype</uri></binding>
  </result>
 </results>
</sparql>""",
                {"Content-Type": ["application/sparql-results+xml; charset=UTF-8"]},
            )
        )
        with patch("rdflib.plugins.stores.sparqlstore.SPARQLConnector.query") as mock:
            SPARQLConnector.query.side_effect = lambda *args, **kwargs: _query(
                self.graph.store, *args, **kwargs
            )
            res = self.graph.query(query, initNs={})
            count = 0
            for i in res:
                count += 1
                assert type(i[0]) is URIRef, i[0].n3()
            assert count > 0
            mock.assert_called_once()
            args, kwargs = mock.call_args

            def unpacker(query, default_graph=None, named_graph=None):
                return query, default_graph, named_graph

            mquery, _, _ = unpacker(*args, *kwargs)
            for _, uri in self.graph.namespaces():
                assert mquery.count(f"<{uri}>") == 1
        assert self.httpmock.mocks[MethodName.GET].call_count == 1
        req = self.httpmock.requests[MethodName.GET].pop(0)
        assert re.match(r"^/sparql", req.path)
        assert query in req.path_query["query"][0]

    def test_init_ns(self):
        query = """\
        SELECT ?label WHERE
            { ?s a xyzzy:Concept ; xyzzy:prefLabel ?label . } LIMIT 10
        """
        self.httpmock.responses[MethodName.GET].append(
            MockHTTPResponse(
                200,
                "OK",
                """\
<sparql xmlns="http://www.w3.org/2005/sparql-results#" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:schemaLocation="http://www.w3.org/2001/sw/DataAccess/rf1/result2.xsd">
 <head>
  <variable name="label"/>
 </head>
 <results distinct="false" ordered="true">
  <result>
   <binding name="label"><literal xml:lang="en">189</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 Scottish Football League</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 United States collegiate men&#39;s ice hockey season</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 Western Conference men&#39;s basketball season</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 collegiate men&#39;s basketball independents season in the United States</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 domestic association football cups</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 domestic association football leagues</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 in American ice hockey by league</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 in American ice hockey by team</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 in Belgian football</literal></binding>
  </result>
 </results>
</sparql>""".encode(),
                {"Content-Type": ["application/sparql-results+xml; charset=UTF-8"]},
            )
        )
        res = self.graph.query(
            query, initNs={"xyzzy": "http://www.w3.org/2004/02/skos/core#"}
        )
        for i in res:
            assert type(i[0]) is Literal, i[0].n3()

        assert self.httpmock.mocks[MethodName.GET].call_count == 1
        req = self.httpmock.requests[MethodName.GET].pop(0)
        assert re.match(r"^/sparql", req.path)
        assert query in req.path_query["query"][0]

    def test_noinit_ns(self):
        query = """\
        SELECT ?label WHERE
            { ?s a xyzzy:Concept ; xyzzy:prefLabel ?label . } LIMIT 10
        """
        self.httpmock.responses[MethodName.GET].append(
            MockHTTPResponse(
                400,
                "Bad Request",
                b"""\
Virtuoso 37000 Error SP030: SPARQL compiler, line 1: Undefined namespace prefix in prefix:localpart notation at 'xyzzy:Concept' before ';'

SPARQL query:
SELECT ?label WHERE { ?s a xyzzy:Concept ; xyzzy:prefLabel ?label . } LIMIT 10""",
                {"Content-Type": ["text/plain"]},
            )
        )
        with pytest.raises(ValueError):
            self.graph.query(query)
        assert self.httpmock.mocks[MethodName.GET].call_count == 1
        req = self.httpmock.requests[MethodName.GET].pop(0)
        assert re.match(r"^/sparql", req.path)
        assert query in req.path_query["query"][0]

    def test_query_with_added_prolog(self):
        prologue = """\
        PREFIX xyzzy: <http://www.w3.org/2004/02/skos/core#>
        """
        query = """\
        SELECT ?label WHERE
            { ?s a xyzzy:Concept ; xyzzy:prefLabel ?label . } LIMIT 10
        """
        self.httpmock.responses[MethodName.GET].append(
            MockHTTPResponse(
                200,
                "OK",
                """\
<sparql xmlns="http://www.w3.org/2005/sparql-results#" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:schemaLocation="http://www.w3.org/2001/sw/DataAccess/rf1/result2.xsd">
 <head>
  <variable name="label"/>
 </head>
 <results distinct="false" ordered="true">
  <result>
   <binding name="label"><literal xml:lang="en">189</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 Scottish Football League</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 United States collegiate men&#39;s ice hockey season</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 Western Conference men&#39;s basketball season</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 collegiate men&#39;s basketball independents season in the United States</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 domestic association football cups</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 domestic association football leagues</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 in American ice hockey by league</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 in American ice hockey by team</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 in Belgian football</literal></binding>
  </result>
 </results>
</sparql>""".encode(),
                {"Content-Type": ["application/sparql-results+xml; charset=UTF-8"]},
            )
        )
        res = helper.query_with_retry(self.graph, prologue + query)
        for i in res:
            assert type(i[0]) is Literal, i[0].n3()
        assert self.httpmock.mocks[MethodName.GET].call_count == 1
        req = self.httpmock.requests[MethodName.GET].pop(0)
        assert re.match(r"^/sparql", req.path)
        assert query in req.path_query["query"][0]

    def test_query_with_added_rdf_prolog(self):
        prologue = """\
        PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
        PREFIX xyzzy: <http://www.w3.org/2004/02/skos/core#>
        """
        query = """\
        SELECT ?label WHERE
            { ?s a xyzzy:Concept ; xyzzy:prefLabel ?label . } LIMIT 10
        """
        self.httpmock.responses[MethodName.GET].append(
            MockHTTPResponse(
                200,
                "OK",
                """\
<sparql xmlns="http://www.w3.org/2005/sparql-results#" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:schemaLocation="http://www.w3.org/2001/sw/DataAccess/rf1/result2.xsd">
 <head>
  <variable name="label"/>
 </head>
 <results distinct="false" ordered="true">
  <result>
   <binding name="label"><literal xml:lang="en">189</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 Scottish Football League</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 United States collegiate men&#39;s ice hockey season</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 Western Conference men&#39;s basketball season</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 collegiate men&#39;s basketball independents season in the United States</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 domestic association football cups</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 domestic association football leagues</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 in American ice hockey by league</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 in American ice hockey by team</literal></binding>
  </result>
  <result>
   <binding name="label"><literal xml:lang="en">1899–1900 in Belgian football</literal></binding>
  </result>
 </results>
</sparql>""".encode(),
                {"Content-Type": ["application/sparql-results+xml; charset=UTF-8"]},
            )
        )
        res = helper.query_with_retry(self.graph, prologue + query)
        for i in res:
            assert type(i[0]) is Literal, i[0].n3()
        assert self.httpmock.mocks[MethodName.GET].call_count == 1
        req = self.httpmock.requests[MethodName.GET].pop(0)
        assert re.match(r"^/sparql", req.path)
        assert query in req.path_query["query"][0]

    def test_counting_graph_and_store_queries(self):
        query = """
            SELECT ?s
            WHERE {
                ?s ?p ?o .
            }
            LIMIT 5
            """
        g = Graph("SPARQLStore")
        g.open(self.path)
        count = 0
        response = MockHTTPResponse(
            200,
            "OK",
            b"""\
        <sparql xmlns="http://www.w3.org/2005/sparql-results#" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:schemaLocation="http://www.w3.org/2001/sw/DataAccess/rf1/result2.xsd">
        <head>
        <variable name="s"/>
        </head>
        <results distinct="false" ordered="true">
        <result>
        <binding name="s"><uri>http://www.openlinksw.com/virtrdf-data-formats#default-iid</uri></binding>
        </result>
        <result>
        <binding name="s"><uri>http://www.openlinksw.com/virtrdf-data-formats#default-iid-nullable</uri></binding>
        </result>
        <result>
        <binding name="s"><uri>http://www.openlinksw.com/virtrdf-data-formats#default-iid-blank</uri></binding>
        </result>
        <result>
        <binding name="s"><uri>http://www.openlinksw.com/virtrdf-data-formats#default-iid-blank-nullable</uri></binding>
        </result>
        <result>
        <binding name="s"><uri>http://www.openlinksw.com/virtrdf-data-formats#default-iid-nonblank</uri></binding>
        </result>
        </results>
        </sparql>""",
            {"Content-Type": ["application/sparql-results+xml; charset=UTF-8"]},
        )

        self.httpmock.responses[MethodName.GET].append(response)

        result = g.query(query)
        for _ in result:
            count += 1

        assert count == 5, 'Graph("SPARQLStore") didn\'t return 5 records'

        from rdflib.plugins.stores.sparqlstore import SPARQLStore

        st = SPARQLStore(query_endpoint=self.path)
        count = 0
        self.httpmock.responses[MethodName.GET].append(response)
        result = st.query(query)
        for _ in result:
            count += 1

        assert count == 5, "SPARQLStore() didn't return 5 records"

        assert self.httpmock.mocks[MethodName.GET].call_count == 2
        for _ in range(2):
            req = self.httpmock.requests[MethodName.GET].pop(0)
            assert re.match(r"^/sparql", req.path)
            assert query in req.path_query["query"][0]


@pytest.mark.usefixtures("network_timeout")
class TestSPARQLStoreUpdate:
    def setup_method(self):
        port = self.setup_mocked_endpoint()
        self.graph = Graph(store="SPARQLUpdateStore", identifier=URIRef("urn:ex"))
        self.graph.open(
            (
                "http://localhost:{port}/query".format(port=port),
                "http://localhost:{port}/update".format(port=port),
            ),
            create=False,
        )
        ns = list(self.graph.namespaces())
        assert len(ns) > 0, ns

    def setup_mocked_endpoint(self):
        # Configure mock server.
        s = socket.socket(socket.AF_INET, type=socket.SOCK_STREAM)
        s.bind(("localhost", 0))
        address, port = s.getsockname()
        s.close()
        mock_server = HTTPServer(("localhost", port), SPARQL11ProtocolStoreMock)

        # Start running mock server in a separate thread.
        # Daemon threads automatically shut down when the main process exits.
        mock_server_thread = Thread(target=mock_server.serve_forever)
        mock_server_thread.daemon = True
        mock_server_thread.start()
        print(
            "Started mocked sparql endpoint on http://localhost:{port}/".format(
                port=port
            )
        )
        return port

    def teardown_method(self):
        self.graph.close()

    def test_query(self):
        query = "insert data {<urn:s> <urn:p> <urn:o>}"
        res = self.graph.update(query)
        print(res)


class SPARQL11ProtocolStoreMock(BaseHTTPRequestHandler):
    def do_POST(self):
        """
        If the body should be analysed as well, just use:
        ```
        body = self.rfile.read(int(self.headers['Content-Length'])).decode()
        print(body)
        ```
        """
        contenttype = [
            part.strip() for part in f"{self.headers.get('Content-Type')}".split(";")
        ]
        logging.debug("contenttype = %s", contenttype)
        if self.path == "/query" or self.path == "/query?":
            if "application/sparql-query" in contenttype:
                pass
            elif "application/x-www-form-urlencoded" in contenttype:
                pass
            else:
                self.send_response(406, "Not Acceptable")
                self.end_headers()
        elif self.path == "/update" or self.path == "/update?":
            if "application/sparql-update" in contenttype:
                pass
            elif "application/x-www-form-urlencoded" in contenttype:
                pass
            else:
                self.send_response(406, "Not Acceptable")
                self.end_headers()
        else:
            print("self.path")
            print(self.path)
            self.send_response(404, "Not Found")
            self.end_headers()
        self.send_response(200, "OK")
        self.end_headers()
        return

    def do_GET(self):
        # Process an HTTP GET request and return a response with an HTTP 200 status.
        self.send_response(200, "OK")
        self.end_headers()
        return


@pytest.mark.usefixtures("network_timeout")
class TestSPARQLMock:
    def test_query(self):
        triples = {
            (RDFS.Resource, RDF.type, RDFS.Class),
            (RDFS.Resource, RDFS.isDefinedBy, URIRef(RDFS)),
            (RDFS.Resource, RDFS.label, Literal("Resource")),
            (RDFS.Resource, RDFS.comment, Literal("The class resource, everything.")),
        }
        rows = "\n".join([f'"{s}","{p}","{o}"' for s, p, o in triples])
        response_body = f"s,p,o\n{rows}".encode()
        response = MockHTTPResponse(
            200, "OK", response_body, {"Content-Type": ["text/csv; charset=utf-8"]}
        )

        graph = Graph(store="SPARQLStore", identifier="http://example.com")
        graph.bind("xsd", XSD)
        graph.bind("xml", XMLNS)
        graph.bind("foaf", FOAF)
        graph.bind("rdf", RDF)

        assert len(list(graph.namespaces())) >= 4

        with ServedBaseHTTPServerMock() as httpmock:
            httpmock.responses[MethodName.GET].append(response)
            url = f"{httpmock.url}/query"
            graph.open(url)
            query_result = graph.query("SELECT ?s ?p ?o WHERE { ?s ?p ?o }")

        rows = set(query_result)
        assert len(rows) == len(triples)
        for triple in triples:
            assert triple in rows

        httpmock.mocks[MethodName.GET].assert_called_once()
        assert len(httpmock.requests[MethodName.GET]) == 1
        request = httpmock.requests[MethodName.GET].pop()
        assert len(request.path_query["query"]) == 1
        query = request.path_query["query"][0]

        for _, uri in graph.namespaces():
            assert query.count(f"<{uri}>") == 1

    def test_inject_prefixes_avoids_duplicates(self) -> None:
        store = SPARQLStore()
        store.bind("ex", URIRef("http://example.org/store#"))
        store.bind("", URIRef("http://example.org/default-store#"))
        store.bind("xml", URIRef(XMLNS))

        # extra_bindings overrides nsBindings for the same prefix rather than emitting both.
        result = store._inject_prefixes(
            "SELECT * WHERE { ?s ?p ?o }",
            {
                "ex": "http://example.org/query#",
                "other": "http://example.org/other#",
            },
        )
        assert result.count("PREFIX ex:") == 1
        assert "PREFIX ex: <http://example.org/query#>" in result
        assert "PREFIX other: <http://example.org/other#>" in result
        assert "PREFIX : <http://example.org/default-store#>" in result

        # Prefixes already declared in the query prologue (including case-insensitive
        # prefix keyword and empty default prefix) are not re-injected.
        query_with_prologue = (
            "# PREFIX other: <http://example.org/comment#>\n"
            "BASE <http://example.org/>\n"
            "prefix xml: <http://www.w3.org/XML/1998/namespace>\n"
            "PREFIX : <http://example.org/default-query#>\n"
            'SELECT * WHERE { ?s ?p "PREFIX other: <http://example.org/literal#>" }'
        )
        result2 = store._inject_prefixes(
            query_with_prologue,
            {"other": "http://example.org/other#"},
        )
        assert result2.lower().count("prefix xml:") == 1
        assert result2.count("PREFIX :") == 1
        assert result2.count("PREFIX ex:") == 1
        assert result2.count("PREFIX other: <http://example.org/other#>") == 1

        # When all candidate bindings are already declared in the query, query is unchanged.
        minimal_store = SPARQLStore()
        minimal_store.bind("ex", URIRef("http://example.org/ex#"))
        already_declared = (
            "PREFIX ex: <http://example.org/ex#>\nSELECT * WHERE { ?s ?p ?o }"
        )
        assert minimal_store._inject_prefixes(already_declared, {}) == already_declared

        # Unicode escapes in prologue declarations are recognized while preserving the original query.
        escaped_query = (
            "PREFIX ex: <http://example.org/\\u0061/>\nSELECT * WHERE { ?s ex:p ?o }"
        )
        assert minimal_store._inject_prefixes(escaped_query, {}) == escaped_query
        escaped_with_extra = minimal_store._inject_prefixes(
            escaped_query, {"other": "http://example.org/other#"}
        )
        assert escaped_with_extra.count("PREFIX ex:") == 1
        assert escaped_with_extra.endswith(escaped_query)
        assert "PREFIX other: <http://example.org/other#>" in escaped_with_extra

    def test_query_with_existing_xml_prefix_no_duplicate(self) -> None:
        response = MockHTTPResponse(
            200,
            "OK",
            b"s\n<http://example.org/s>\n",
            {"Content-Type": ["text/csv; charset=utf-8"]},
        )

        graph = Graph(store="SPARQLStore", identifier="http://example.com")
        graph.bind("xml", XMLNS)
        graph.bind("rdf", RDF)

        query_str = f"PREFIX xml: <{XMLNS}>\nSELECT ?s WHERE {{ ?s ?p ?o }}"

        with ServedBaseHTTPServerMock() as httpmock:
            httpmock.responses[MethodName.GET].append(response)
            graph.open(f"{httpmock.url}/query")
            list(graph.query(query_str))

            request = httpmock.requests[MethodName.GET].pop()
            sent_query = request.path_query["query"][0]
            assert sent_query.count("PREFIX xml:") == 1
            assert sent_query.count("PREFIX rdf:") == 1
