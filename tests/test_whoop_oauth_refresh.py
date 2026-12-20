import json
from io import BytesIO
from urllib.error import HTTPError

import pytest

from backend.whoop_oauth_refresh import USER_AGENT, exchange_code, refresh_tokens


def test_refresh_rotates_tokens_and_requests_offline_scope():
    def opener(request, timeout):
        assert timeout == 20
        assert request.full_url.endswith("/oauth/oauth2/token")
        assert request.get_header("User-agent") == USER_AGENT
        assert b"grant_type=refresh_token" in request.data
        assert b"scope=" in request.data and b"offline" in request.data
        return BytesIO(json.dumps({
            "access_token": "new-access", "refresh_token": "new-refresh", "expires_in": 3600,
            "scope": "offline read:cycles read:recovery read:sleep read:workout",
        }).encode())
    result = refresh_tokens("synthetic-client", "synthetic-secret", "old-refresh", opener=opener)
    assert result["refresh_token"] == "new-refresh"


def test_refresh_error_does_not_expose_provider_body():
    def opener(request, timeout):
        raise HTTPError(request.full_url, 401, "Unauthorized", {}, BytesIO(b"private-token"))
    with pytest.raises(ValueError) as error:
        refresh_tokens("synthetic-client", "synthetic-secret", "old-refresh", opener=opener)
    assert "HTTP 401" in str(error.value)
    assert "private-token" not in str(error.value)


def test_refresh_requires_rotated_token_and_scopes():
    def opener(request, timeout):
        return BytesIO(b'{"access_token":"access","expires_in":3600,"scope":"offline"}')
    with pytest.raises(ValueError, match="incompleto"):
        refresh_tokens("synthetic-client", "synthetic-secret", "old-refresh", opener=opener)


def test_authorization_code_exchange_requires_offline_and_hides_error_body():
    def opener(request, timeout):
        assert b"grant_type=authorization_code" in request.data
        assert request.get_header("User-agent") == USER_AGENT
        return BytesIO(json.dumps({
            "access_token": "access", "refresh_token": "refresh", "expires_in": 3600,
            "scope": "offline read:cycles read:recovery read:sleep read:workout",
        }).encode())
    assert exchange_code("client", "secret", "code", "https://localhost/callback", opener=opener)["refresh_token"] == "refresh"

    def denied(request, timeout):
        raise HTTPError(request.full_url, 400, "Bad Request", {}, BytesIO(b"private-code"))
    with pytest.raises(ValueError) as error:
        exchange_code("client", "secret", "code", "https://localhost/callback", opener=denied)
    assert "private-code" not in str(error.value)
