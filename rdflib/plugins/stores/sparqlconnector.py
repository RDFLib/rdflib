from __future__ import annotations

import base64
import copy
import logging
import socket
from collections.abc import Mapping
from contextvars import ContextVar
from io import BytesIO
from typing import TYPE_CHECKING, Any, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

from rdflib.plugin import plugins
from rdflib.query import Result, ResultParser
from rdflib.term import BNode
from rdflib.util import FORMAT_MIMETYPE_MAP, RESPONSE_TABLE_FORMAT_MIMETYPE_MAP

log = logging.getLogger(__name__)

if TYPE_CHECKING:
    import typing_extensions as te


class SPARQLConnectorException(Exception):  # noqa: N818
    pass


def _add_query_params(url: str, params: Mapping[str, Any]) -> str:
    """Add `params` to the query string of `url`, after any params it already has."""
    parts = urlsplit(url)
    query = "&".join(q for q in (parts.query, urlencode(params)) if q)
    return urlunsplit(parts._replace(query=query))


class SPARQLConnector:
    """
    this class deals with nitty gritty details of talking to a SPARQL server
    """

    _lossless_query: ContextVar[tuple[SPARQLConnector, str] | None] = ContextVar(
        "sparql_lossless_query", default=None
    )

    def __init__(
        self,
        query_endpoint: str | None = None,
        update_endpoint: str | None = None,
        returnFormat: Optional[str] = "xml",  # noqa: N803
        method: te.Literal["GET", "POST", "POST_FORM"] = "GET",
        auth: tuple[str, str] | None = None,
        **kwargs,
    ):
        """Initialize a connection to a SPARQL server.

        Args:
            auth: A (username, password) tuple for HTTP Basic Authentication.
            **kwargs: Request options. Set ``timeout`` to the socket timeout in
                seconds. The default is the process-wide socket timeout.
        """
        self._method: str
        self.returnFormat = returnFormat
        self.query_endpoint = query_endpoint
        self.update_endpoint = update_endpoint
        self.kwargs = kwargs
        self.method = method
        if auth is not None:
            if type(auth) is not tuple:
                raise SPARQLConnectorException("auth must be a tuple")
            if len(auth) != 2:
                raise SPARQLConnectorException("auth must be a tuple (user, password)")
            base64string = base64.b64encode(bytes("%s:%s" % auth, "ascii"))
            self.kwargs.setdefault("headers", {})
            self.kwargs["headers"].update(
                {"Authorization": "Basic %s" % base64string.decode("utf-8")}
            )

    @property
    def method(self) -> str:
        return self._method

    @method.setter
    def method(self, method: str) -> None:
        if method not in ("GET", "POST", "POST_FORM"):
            raise SPARQLConnectorException(
                'Method must be "GET", "POST", or "POST_FORM"'
            )

        self._method = method

    def _request_timeout(self) -> float | None:
        return self.kwargs.get("timeout", socket.getdefaulttimeout())

    def query(
        self,
        query: str,
        default_graph: str | None = None,
        named_graph: str | None = None,
    ) -> Result:
        if not self.query_endpoint:
            raise SPARQLConnectorException("Query endpoint not set!")

        params = {}
        # this test ensures we don't have a useless (BNode) default graph URI, which calls to Graph().query() will add
        if default_graph is not None and type(default_graph) is not BNode:
            params["default-graph-uri"] = default_graph

        accept = self.response_mime_types()
        lossless_query = self._lossless_query.get()
        lossless = (
            lossless_query is not None
            and lossless_query[0] is self
            and lossless_query[1] in query
        )
        if lossless:
            formats = [part.strip() for part in accept.split(",")]
            if "text/csv" in formats:
                formats.remove("text/csv")
                accept = ", ".join(
                    formats
                    or RESPONSE_TABLE_FORMAT_MIMETYPE_MAP["xml"]
                    + RESPONSE_TABLE_FORMAT_MIMETYPE_MAP["json"]
                )
        headers = {"Accept": accept}

        args = copy.deepcopy(self.kwargs)
        timeout = self._request_timeout()

        # merge params/headers dicts
        args.setdefault("params", {})

        args.setdefault("headers", {})
        args["headers"].update(headers)

        if self.method == "GET":
            params["query"] = query
            args["params"].update(params)
            url = _add_query_params(self.query_endpoint, args["params"])
            try:
                res = urlopen(Request(url, headers=args["headers"]), timeout=timeout)
            except TimeoutError:
                raise
            except Exception as e:
                if isinstance(e, URLError) and isinstance(e.reason, TimeoutError):
                    raise
                raise ValueError(
                    "You did something wrong formulating either the URI or your SPARQL query"
                )
        elif self.method == "POST":
            args["headers"].update({"Content-Type": "application/sparql-query"})
            args["params"].update(params)
            url = _add_query_params(self.query_endpoint, args["params"])
            try:
                res = urlopen(
                    Request(
                        url,
                        data=query.encode(),
                        headers=args["headers"],
                    ),
                    timeout=timeout,
                )
            except HTTPError as e:
                # type error: Incompatible return value type (got "tuple[int, str, None]", expected "Result")
                return e.code, str(e), None  # type: ignore[return-value]
        elif self.method == "POST_FORM":
            params["query"] = query
            args["params"].update(params)
            try:
                res = urlopen(
                    Request(
                        self.query_endpoint,
                        data=urlencode(args["params"]).encode(),
                        headers=args["headers"],
                    ),
                    timeout=timeout,
                )
            except HTTPError as e:
                # type error: Incompatible return value type (got "tuple[int, str, None]", expected "Result")
                return e.code, str(e), None  # type: ignore[return-value]
        else:
            raise SPARQLConnectorException("Unknown method %s" % self.method)
        return Result.parse(
            BytesIO(res.read()), content_type=res.headers["Content-Type"].split(";")[0]
        )

    def update(
        self,
        query: str,
        default_graph: str | None = None,
        named_graph: str | None = None,
    ) -> None:
        if not self.update_endpoint:
            raise SPARQLConnectorException("Query endpoint not set!")

        params = {}

        if default_graph is not None:
            params["using-graph-uri"] = default_graph

        if named_graph is not None:
            params["using-named-graph-uri"] = named_graph

        headers = {
            "Accept": self.response_mime_types(),
            "Content-Type": "application/sparql-update; charset=UTF-8",
        }

        args = copy.deepcopy(self.kwargs)  # other QSAs

        args.setdefault("params", {})
        args["params"].update(params)
        args.setdefault("headers", {})
        args["headers"].update(headers)

        url = _add_query_params(self.update_endpoint, args["params"])
        res = urlopen(  # noqa: F841
            Request(url, data=query.encode(), headers=args["headers"]),
            timeout=self._request_timeout(),
        )

    def response_mime_types(self) -> str:
        """Construct a HTTP-Header Accept field to reflect the supported mime types.

        If the return_format parameter is set, the mime types are restricted to these accordingly.
        """
        sparql_format_mimetype_map = {
            k: FORMAT_MIMETYPE_MAP.get(k, [])
            + RESPONSE_TABLE_FORMAT_MIMETYPE_MAP.get(k, [])
            for k in list(FORMAT_MIMETYPE_MAP.keys())
            + list(RESPONSE_TABLE_FORMAT_MIMETYPE_MAP.keys())
        }

        supported_formats = set()
        for plugin in plugins(name=self.returnFormat, kind=ResultParser):
            if "/" not in plugin.name:
                supported_formats.update(
                    sparql_format_mimetype_map.get(plugin.name, [])
                )
            else:
                supported_formats.add(plugin.name)
        return ", ".join(supported_formats)


__all__ = ["SPARQLConnector", "SPARQLConnectorException"]
