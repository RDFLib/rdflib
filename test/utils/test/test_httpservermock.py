from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from test.utils.http import MethodName, MockHTTPResponse, ctx_http_handler
from test.utils.httpservermock import BaseHTTPServerMock, ServedBaseHTTPServerMock


def test_local_server_binds_without_hostname_lookup() -> None:
    with patch("socket.getfqdn", side_effect=AssertionError("unexpected lookup")):
        with ctx_http_handler(BaseHTTPServerMock().Handler) as server:
            assert server.server_name == "127.0.0.1"
            assert server.server_port == server.server_address[1] != 0


def test_base() -> None:
    httpmock = BaseHTTPServerMock()
    with ctx_http_handler(httpmock.Handler) as server:
        url = "http://{}:{}".format(*server.server_address)
        # add two responses the server should give:
        httpmock.responses[MethodName.GET].append(
            MockHTTPResponse(404, "Not Found", b"gone away", {})
        )
        httpmock.responses[MethodName.GET].append(
            MockHTTPResponse(200, "OK", b"here it is", {})
        )

        # send a request to get the first response
        with pytest.raises(HTTPError) as raised:
            urlopen(f"{url}/bad/path", timeout=5)
        assert raised.value.code == 404

        # get and validate request that the mock received
        req = httpmock.requests[MethodName.GET].pop(0)
        assert req.path == "/bad/path"

        # send a request to get the second response
        resp = urlopen(f"{url}/", timeout=5)
        assert resp.status == 200
        assert resp.read() == b"here it is"

        req = httpmock.requests[MethodName.GET].pop(0)
        assert req.path == "/"

        assert httpmock.call_count == 2

        httpmock.reset()

        httpmock.responses[MethodName.PATCH].append(
            MockHTTPResponse(
                200, "OK", b"patched", {"Authorization": ["Bearer faketoken"]}
            )
        )

        send_req = Request(f"{url}/", method=MethodName.PATCH.name, data=b"new value")
        resp = urlopen(send_req, timeout=5)
        assert resp.status == 200
        assert resp.read() == b"patched"
        assert resp.headers.get("Authorization") == "Bearer faketoken"

        req = httpmock.requests[MethodName.PATCH].pop(0)
        assert req.path == "/"
        assert req.body == send_req.data

        assert httpmock.call_count == 1


def test_served() -> None:
    with ServedBaseHTTPServerMock() as httpmock:
        httpmock.responses[MethodName.GET].append(
            MockHTTPResponse(404, "Not Found", b"gone away", {})
        )
        httpmock.responses[MethodName.GET].append(
            MockHTTPResponse(200, "OK", b"here it is", {})
        )

        # send a request to get the first response
        with pytest.raises(HTTPError) as raised:
            urlopen(f"{httpmock.url}/bad/path", timeout=5)
        assert raised.value.code == 404

        # get and validate request that the mock received
        req = httpmock.requests[MethodName.GET].pop(0)
        assert req.path == "/bad/path"

        # send a request to get the second response
        resp = urlopen(f"{httpmock.url}/", timeout=5)
        assert resp.status == 200
        assert resp.read() == b"here it is"

        httpmock.responses[MethodName.GET].append(
            MockHTTPResponse(404, "Not Found", b"gone away", {})
        )
        httpmock.responses[MethodName.GET].append(
            MockHTTPResponse(200, "OK", b"here it is", {})
        )
