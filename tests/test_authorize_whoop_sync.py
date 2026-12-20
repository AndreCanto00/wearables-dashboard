import json
import os

import pytest

from backend import authorize_whoop_sync


def test_offline_authorization_writes_private_token_once(monkeypatch, tmp_path):
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    target = private / "token.json"
    monkeypatch.setattr(authorize_whoop_sync, "credentials", lambda: {
        "client_id": "synthetic-client", "client_secret": "synthetic-secret",
    })
    def generate_certificate(command, **kwargs):
        from pathlib import Path
        Path(command[command.index("-keyout") + 1]).write_text("synthetic-key")
    monkeypatch.setattr(authorize_whoop_sync.subprocess, "run", generate_certificate)

    def get_code(client_id, cert, key, *, scopes):
        assert "offline" in scopes.split()
        return "synthetic-code"

    def exchange(client_id, client_secret, code, redirect_uri):
        return {"refresh_token": "synthetic-refresh"}

    assert authorize_whoop_sync.authorize(path=target, get_code=get_code, exchange=exchange) == target
    assert json.loads(target.read_text()) == {"refresh_token": "synthetic-refresh"}
    assert os.stat(target).st_mode & 0o077 == 0
    with pytest.raises(ValueError, match="already exists"):
        authorize_whoop_sync.authorize(path=target, get_code=get_code, exchange=exchange)
