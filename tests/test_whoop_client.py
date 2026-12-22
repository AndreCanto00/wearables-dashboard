from email.message import Message
from io import BytesIO
from urllib.error import HTTPError, URLError

import pytest

from backend.whoop_client import USER_AGENT, WhoopError, collection, oauth_error


def test_oauth_error_diagnostic_does_not_expose_response_details():
    headers = Message()
    headers["Content-Type"] = "application/json"
    error = HTTPError(
        "https://api.prod.whoop.com/oauth/oauth2/token", 403, "Forbidden", headers,
        BytesIO(b'{"error":"invalid_client","error_description":"private credential"}'),
    )
    failure = oauth_error(error)
    summary = str(failure)
    assert "HTTP 403" in summary
    assert "invalid_client" in summary
    assert "private credential" not in summary
    assert failure.category == "app_credentials"


@pytest.mark.parametrize(("status", "body", "category"), [
    (400, b'{"error":"invalid_grant"}', "authorization"),
    (400, b"{}", "request"),
    (429, b"{}", "rate_limit"),
    (503, b"{}", "unavailable"),
])
def test_oauth_errors_have_distinct_categories(status, body, category):
    headers = Message()
    headers["Content-Type"] = "application/json"
    assert oauth_error(HTTPError("https://example.test", status, "", headers, BytesIO(body))).category == category


@pytest.mark.parametrize(("outcome", "category"), [
    (HTTPError("https://example.test", 401, "", Message(), None), "authorization"),
    (HTTPError("https://example.test", 429, "", Message(), None), "rate_limit"),
    (HTTPError("https://example.test", 502, "", Message(), None), "unavailable"),
    (URLError("private host detail"), "unavailable"),
    (TimeoutError(), "unavailable"),
    (BytesIO(b"<html>"), "invalid_response"),
    (BytesIO(b"[]"), "invalid_response"),
])
def test_collection_errors_have_distinct_categories(monkeypatch, outcome, category):
    def respond(request, timeout):
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr("backend.whoop_client.urllib.request.urlopen", respond)
    with pytest.raises(WhoopError) as caught:
        collection("synthetic-token", "cycles", "/developer/v2/cycle", "start", "end")
    assert caught.value.category == category
    assert "private" not in str(caught.value) and "synthetic-token" not in str(caught.value)


@pytest.mark.parametrize("host", ["127.0.0.1", "::1"])
def test_oauth_callback_accepts_both_localhost_addresses(monkeypatch, tmp_path, host):
    import http.client
    import ssl
    import subprocess
    from urllib.parse import parse_qs, urlencode, urlsplit

    from backend.whoop_client import oauth_code

    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    subprocess.run([
        "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
        "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
        "-keyout", str(key), "-out", str(cert),
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def open_browser(url):
        state = parse_qs(urlsplit(url).query)["state"][0]
        connection = http.client.HTTPSConnection(host, 8766, context=ssl._create_unverified_context())
        connection.request("GET", "/whoop/callback?" + urlencode({"code": "synthetic-code", "state": state}))
        assert connection.getresponse().status == 200
        connection.close()
        return True

    monkeypatch.setattr("backend.whoop_client.webbrowser.open", open_browser)
    assert oauth_code("synthetic-client", cert, key) == "synthetic-code"


def test_collection_uses_the_same_client_identity_as_token_exchange(monkeypatch):
    def respond(request, timeout):
        assert request.get_header("User-agent") == USER_AGENT
        assert request.get_header("Authorization") == "Bearer synthetic-token"
        return BytesIO(b'{"records":[],"next_token":null}')

    monkeypatch.setattr("backend.whoop_client.urllib.request.urlopen", respond)
    assert collection(
        "synthetic-token", "cycles", "/developer/v2/cycle",
        "2026-12-01T00:00:00Z", "2026-12-02T00:00:00Z",
    ) == []


def test_history_pagination_reads_all_pages_and_rejects_repeated_cursor(monkeypatch):
    responses = iter([
        b'{"records":[{"id":1}],"next_token":"next"}',
        b'{"records":[{"id":2}],"next_token":null}',
    ])

    def respond(request, timeout):
        return BytesIO(next(responses))

    monkeypatch.setattr("backend.whoop_client.urllib.request.urlopen", respond)
    rows = collection("synthetic-token", "cycles", "/developer/v2/cycle", "start", "end", max_pages=100)
    assert [row["id"] for row in rows] == [1, 2]

    monkeypatch.setattr(
        "backend.whoop_client.urllib.request.urlopen",
        lambda request, timeout: BytesIO(b'{"records":[],"next_token":"same"}'),
    )
    try:
        collection("synthetic-token", "cycles", "/developer/v2/cycle", "start", "end", max_pages=100)
    except ValueError as error:
        assert "repeated cursor" in str(error)
    else:
        raise AssertionError("A repeated cursor must stop the read")
