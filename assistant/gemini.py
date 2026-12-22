"""Gemini on Google Cloud through its REST API, limited to function calls."""

import json
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .agent import ALL_DECLARATIONS, MAX_TURNS, ModelError, Turn, instructions

MODEL = "gemini-3.5-flash-lite"
# USD per million tokens outside the global endpoint, read on 22 December 2026.
PRICES = {"input_tokens": 0.33, "output_tokens": 2.75}
MAX_OUTPUT_TOKENS = 1024
RETRY = (429, 500, 503)


def cost(usage):
    return sum(usage[key] * price for key, price in PRICES.items()) / 1_000_000


def request_body(question, today, history, thinking):
    contents = [{"role": "user", "parts": [{"text": question}]}]
    for turn, outputs in history:
        # The model's own parts go back unchanged, including thought signatures.
        contents.append(turn.content)
        parts = [part["functionCall"] for part in turn.content["parts"] if "functionCall" in part]
        contents.append({"role": "user", "parts": [
            {"functionResponse": {**({"id": call["id"]} if "id" in call else {}),
                                  "name": call["name"], "response": output}}
            for call, output in zip(parts, outputs, strict=True)]})
    choice: dict = {"mode": "ANY"}
    if len(history) >= MAX_TURNS - 1:  # The last turn must answer with what is known.
        choice["allowedFunctionNames"] = ["answer"]
    return {
        "systemInstruction": {"parts": [{"text": instructions(today)}]},
        "contents": contents,
        "tools": [{"functionDeclarations": ALL_DECLARATIONS}],
        "toolConfig": {"functionCallingConfig": choice},
        "generationConfig": {"maxOutputTokens": MAX_OUTPUT_TOKENS, "thinkingConfig": {"thinkingLevel": thinking}},
    }


def parse(response):
    usage = response.get("usageMetadata", {})
    counts = {"input_tokens": usage.get("promptTokenCount", 0),
              "output_tokens": usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0)}
    content = (response.get("candidates") or [{}])[0].get("content") or {}
    calls = [(part["functionCall"]["name"], part["functionCall"].get("args", {}))
             for part in content.get("parts", []) if "functionCall" in part]
    return Turn(calls, counts, content)


class Gemini:
    def __init__(self, project, token, thinking="LOW", location="eu"):
        self.url = (f"https://aiplatform.{location}.rep.googleapis.com/v1/projects/{project}/locations/{location}"
                    f"/publishers/google/models/{MODEL}:generateContent")
        self.token, self.thinking = token, thinking

    def send(self, body):
        request = Request(self.url, json.dumps(body).encode(), {
            "Authorization": f"Bearer {self.token}", "Content-Type": "application/json"})
        for attempt in range(3):
            try:
                with urlopen(request, timeout=30) as response:
                    return json.load(response)
            except HTTPError as error:
                if error.code not in RETRY or attempt == 2:
                    raise ModelError(f"HTTP {error.code}") from None
                time.sleep(2 ** (attempt + 1))
            except (URLError, TimeoutError, ValueError):
                raise ModelError("No usable response") from None

    def next_calls(self, question, today, history):
        return parse(self.send(request_body(question, today, history, self.thinking)))
