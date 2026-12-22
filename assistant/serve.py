"""Local chat page for the assistant, on generated data only: python -m assistant.serve

It listens on this computer only. `--model gemini` needs ASSISTANT_PROJECT and
ASSISTANT_ACCESS_TOKEN and costs money; the default keyword rules are free.
"""

import argparse
import os
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.storage import connect

from . import gemini
from .agent import MAX_QUESTION, ask
from .dataset import TODAY, build_database
from .rules import Rules
from .tools import MetricTools

PAGE = Path(__file__).with_name("page")
MAX_QUESTIONS = 50
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin", "Cache-Control": "no-store",
}


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION, pattern=r"\S")


class RecordedTools:
    """Keep each function result, so that the page can show where a number came from."""

    def __init__(self, tools):
        self.tools, self.today, self.steps = tools, tools.today, []

    def call(self, name, arguments):
        result = self.tools.call(name, arguments)
        self.steps.append({"function": name, "arguments": arguments, "result": result})
        return result


def create_app(model, database, limit=MAX_QUESTIONS):
    app = FastAPI(title="Training assistant", docs_url=None, redoc_url=None, openapi_url=None)
    paid = isinstance(model, gemini.Gemini)
    lock = threading.Lock()
    left = limit

    @app.middleware("http")
    async def same_page_only(request: Request, call_next):
        """Another website open in the browser must not be able to spend questions."""
        if request.method == "POST":
            origin = request.headers.get("origin")
            if origin and origin != f"http://{request.headers.get('host')}":
                return JSONResponse({"detail": "Open the page on this computer."}, 403)
            if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
                return JSONResponse({"detail": "Send JSON."}, 415)
        response = await call_next(request)
        response.headers.update(HEADERS)
        return response

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.get("/api/status")
    def status():
        return {"model": gemini.MODEL if paid else "Keyword rules", "paid": paid, "today": TODAY,
                "left": left, "limit": limit, "max_length": MAX_QUESTION}

    @app.post("/api/ask")
    def answer(body: Question):
        nonlocal left
        with lock:
            if left <= 0:
                raise HTTPException(429, f"The limit of {limit} questions is reached. Restart the program to continue.")
            left -= 1
            remaining = left
        started = time.perf_counter()
        with connect(database, read_only=True) as connection:
            tools = RecordedTools(MetricTools(connection, TODAY))
            result = ask(body.question.strip(), model, tools)
        return {"status": result.status, "text": result.text, "problem": result.problem, "steps": tools.steps,
                "seconds": round(time.perf_counter() - started, 2), "left": remaining,
                "cost_usd": gemini.cost(result.usage) if paid else 0}

    app.mount("/", StaticFiles(directory=PAGE, html=True))
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=("rules", "gemini"), default="rules")
    parser.add_argument("--port", type=int, default=8011)
    parser.add_argument("--questions", type=int, choices=range(1, MAX_QUESTIONS + 1), default=MAX_QUESTIONS,
                        metavar=f"1-{MAX_QUESTIONS}", help="stop answering after this many")
    args = parser.parse_args()
    model = Rules() if args.model == "rules" else gemini.Gemini(
        os.environ["ASSISTANT_PROJECT"], os.environ["ASSISTANT_ACCESS_TOKEN"])
    with tempfile.TemporaryDirectory(prefix="assistant-") as folder:
        database, _ = build_database(folder)
        print(f"Open http://127.0.0.1:{args.port} (Ctrl+C to stop)", flush=True)
        uvicorn.run(create_app(model, database, args.questions), host="127.0.0.1", port=args.port,
                    log_level="warning", access_log=False)


if __name__ == "__main__":
    main()
