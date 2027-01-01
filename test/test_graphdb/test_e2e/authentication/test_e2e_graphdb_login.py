from __future__ import annotations

import pytest

from rdflib.contrib.rdf4j import has_httpx

pytestmark = pytest.mark.skipif(
    not has_httpx, reason="skipping graphdb tests, httpx not available"
)

if has_httpx:
    from rdflib.contrib.graphdb import GraphDBClient
    from rdflib.contrib.graphdb.models import AuthenticatedUser


@pytest.mark.testcontainer
def test_login_returns_authenticated_user(client: GraphDBClient):
    """Test that login() returns an AuthenticatedUser with a valid GDB token."""
    result = client.login("admin", "admin")

    assert isinstance(result, AuthenticatedUser)
    assert result.username == "admin"
    assert result.authorities is not None
    assert "ROLE_ADMIN" in result.authorities
    assert result.token.startswith("GDB ")
    assert "." in result.token  # Token has format: GDB base64.signature


@pytest.mark.testcontainer
def test_gdb_token_can_authenticate_requests(graphdb_url: str, client: GraphDBClient):
    """Test that a GDB token can be used to authenticate requests with security enabled."""
    initial_state = client.security.enabled
    try:
        client.security.enabled = True
        authenticated_user = client.login("admin", "admin")
        with GraphDBClient(graphdb_url, auth=authenticated_user.token) as token_client:
            assert token_client.security.enabled is True
            assert isinstance(token_client.repositories.list(), list)
    finally:
        client.security.enabled = initial_state
