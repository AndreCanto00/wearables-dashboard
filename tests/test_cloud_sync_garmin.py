import json

import pytest

garmin = pytest.importorskip("garmin_personal_api")
firestore = pytest.importorskip("google.cloud.firestore")
requests = pytest.importorskip("requests")

from backend import cloud_sync_garmin, probe_garmin


def http_error(status):
    return garmin.HttpError(status_code=status, method="GET", url="https://private.example",
                            response_text="private text")


@pytest.fixture
def job(monkeypatch):
    """Run the job with fakes; put exceptions in `errors[stage]` to be raised in order."""
    errors = {"login": [], "sync": [], "record": []}
    attempts = []

    def step(name):
        if errors[name]:
            raise errors[name].pop(0)

    class Store:
        def __init__(self, _client):
            pass

        def record_attempt(self, status, category=None):
            step("record")
            attempts.append((status, category))

    class Session:
        def __init__(self, *_args, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            pass

        def obtain_token(self, _key):
            step("login")
            return garmin.BearerToken("token", 0)

    def sync(*_args, **_kwargs):
        step("sync")
        return {"windows": 1, "fetched": 0, "total": 1}

    monkeypatch.setattr(firestore, "Client", lambda **_: object())
    monkeypatch.setattr(garmin, "PersonalApiAuthenticator", Session)
    monkeypatch.setattr(garmin, "GarminPersonalApiClient", Session)
    monkeypatch.setattr(garmin, "resolve_api_key", lambda: "secret-key")
    monkeypatch.setattr(cloud_sync_garmin, "FirestoreGarminStore", Store)
    monkeypatch.setattr(cloud_sync_garmin, "sync_cloud", sync)
    monkeypatch.setattr(probe_garmin, "RETRY_DELAYS", (0, 0))
    monkeypatch.setenv("WEARABLES_GCP_PROJECT", "test-project")
    return errors, attempts


@pytest.mark.parametrize(("stage", "failure", "category", "status"), [
    ("login", lambda: http_error(503), "transient", 503),
    ("login", lambda: http_error(401), "credential", 401),
    ("sync", lambda: http_error(502), "transient", 502),
    ("sync", lambda: http_error(429), "rate_limit", 429),
    ("sync", lambda: requests.ConnectionError("private text"), "transient", None),
    ("sync", lambda: requests.exceptions.JSONDecodeError("private text", "", 0), "validation_or_storage", None),
    ("sync", lambda: ValueError("private text"), "validation_or_storage", None),
])
def test_failure_logs_stage_and_status_without_private_text(job, capsys, stage, failure, category, status):
    errors, attempts = job
    errors[stage] = [failure() for _ in range(3)]
    with pytest.raises(SystemExit):
        cloud_sync_garmin.main()
    output = capsys.readouterr().out
    line = json.loads(output)
    assert (line["severity"], line["error_category"], line["stage"], line["http_status"]) == ("ERROR", category, stage, status)
    assert attempts == [("running", None), ("failed", category)]
    assert "private" not in output and "secret-key" not in output


def test_login_recovers_from_a_temporary_failure(job, capsys):
    errors, attempts = job
    errors["login"] = [http_error(503), requests.Timeout()]
    cloud_sync_garmin.main()
    assert json.loads(capsys.readouterr().out)["status"] == "ok"
    assert attempts == [("running", None), ("ok", None)]


def test_successful_sync_survives_a_status_write_error(job, capsys):
    errors, _ = job
    errors["record"] = [OSError("offline"), OSError("offline")]
    cloud_sync_garmin.main()
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["status"] == "ok"
