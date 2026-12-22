"""The local assistant page must stay bounded, local and synthetic."""

import asyncio
import json

import pytest

from assistant import dataset
from assistant.agent import ModelError, Turn
from assistant.rules import Rules
from assistant.serve import PAGE, create_app

HOST = "127.0.0.1:8011"
LAST_WEEK = "How many kilometres did I run last week?"


@pytest.fixture(scope="module")
def database(tmp_path_factory):
    return dataset.build_database(tmp_path_factory.mktemp("page"))[0]


def send(app, method, path, body=b"", **headers):
    """Call the app in process and return the status, headers and body."""
    headers = {"host": HOST, **({"content-type": "application/json"} if method == "POST" else {}),
               **{name.replace("_", "-"): value for name, value in headers.items()}}
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
             "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "",
             "headers": [(name.encode(), value.encode()) for name, value in headers.items()],
             "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 8011)}
    messages = []

    async def run():
        waiting = [{"type": "http.request", "body": body, "more_body": False}]

        async def receive():
            return waiting.pop() if waiting else await asyncio.Event().wait()

        async def reply(message):
            messages.append(message)

        await app(scope, receive, reply)

    asyncio.run(run())
    return (messages[0]["status"], {key.decode(): value.decode() for key, value in messages[0]["headers"]},
            b"".join(message.get("body", b"") for message in messages[1:]))


def question(app, text, **headers):
    status, _, body = send(app, "POST", "/api/ask", json.dumps({"question": text}).encode(), **headers)
    return status, json.loads(body)


def test_an_answer_shows_the_function_and_its_result(database):
    status, reply = question(create_app(Rules(), database), LAST_WEEK)
    value = dataset.Records().week("run_km", dataset.LAST_WEEK)
    assert (status, reply["status"], reply["cost_usd"]) == (200, "answered", 0)
    assert [step["function"] for step in reply["steps"]] == ["weekly_metric"]
    assert reply["steps"][0]["result"]["value"] == pytest.approx(value, abs=0.11)
    assert str(reply["steps"][0]["result"]["value"]) in reply["text"]


def test_a_blocked_answer_never_reaches_the_page(database):
    class Inventing:
        def next_calls(self, *_):
            return Turn([("answer", {"status": "answered", "text": "It was 999 km.", "values": [999]})])

    reply = question(create_app(Inventing(), database), LAST_WEEK)[1]
    assert (reply["status"], reply["problem"]) == ("unverified", "number_not_in_results")
    assert "999" not in json.dumps(reply)


def test_the_question_limit_counts_failures_but_not_invalid_questions(database):
    class Broken:
        calls = 0

        def next_calls(self, *_):
            self.calls += 1
            raise ModelError("HTTP 500")

    model = Broken()
    app = create_app(model, database, limit=2)
    assert [question(app, text)[0] for text in ("", "   ", "x" * 301)] == [422] * 3
    assert [question(app, LAST_WEEK)[1]["left"] for _ in range(2)] == [1, 0]
    assert question(app, LAST_WEEK)[0] == 429
    assert model.calls == 2


def test_other_websites_cannot_ask_questions(database):
    app = create_app(Rules(), database, limit=1)
    assert question(app, LAST_WEEK, origin="https://example.com")[0] == 403
    assert question(app, LAST_WEEK, content_type="text/plain")[0] == 415
    assert send(app, "GET", "/api/status", host="example.com")[0] == 400
    assert question(app, LAST_WEEK, origin=f"http://{HOST}")[0] == 200


def test_the_page_loads_only_its_own_files(database):
    app = create_app(Rules(), database)
    status, headers, body = send(app, "GET", "/")
    assert status == 200 and b"Training assistant" in body
    assert "default-src 'self'" in headers["content-security-policy"]
    text = "".join(path.read_text(encoding="utf-8") for path in PAGE.iterdir())
    assert "http://" not in text and "https://" not in text and "innerHTML" not in text
