"""Measure the demo website on this computer: python infra/demo/load_test.py URL

Only local addresses are accepted, so a mistake cannot spend cloud budget.
"""

import json
import sys
import threading
import time
import urllib.request
from statistics import quantiles
from urllib.parse import urlsplit

STAGES = (1, 5, 20, 40)
SECONDS = 8


def visit_paths(base):
    """Return the requests of one page visit."""
    with urllib.request.urlopen(base + "/api/weeks", timeout=30) as response:
        week = json.load(response)["default_week"]
    return ["/", "/api/weeks", "/api/forecast", f"/api/weeks/{week}", "/api/devices/garmin?limit=25"]


def stage(base, paths, users):
    times, errors, lock, stop = [], [], threading.Lock(), time.monotonic() + SECONDS

    def user(offset):
        index = offset
        while time.monotonic() < stop:
            started = time.perf_counter()
            try:
                with urllib.request.urlopen(base + paths[index % len(paths)], timeout=30) as response:
                    response.read()
                failed = None
            except OSError as error:
                failed = type(error).__name__
            with lock:
                (errors.append(failed) if failed else times.append(time.perf_counter() - started))
            index += 1

    threads = [threading.Thread(target=user, args=(number,)) for number in range(users)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    cuts = quantiles(times, n=100)
    return {"users": users, "requests_per_second": round(len(times) / SECONDS, 1), "errors": len(errors),
            "p50_ms": round(cuts[49] * 1000), "p95_ms": round(cuts[94] * 1000), "p99_ms": round(cuts[98] * 1000)}


def main():
    base = sys.argv[1].rstrip("/")
    if urlsplit(base).hostname not in ("127.0.0.1", "localhost"):
        raise SystemExit("Only a local address is allowed")
    paths = visit_paths(base)
    for users in STAGES:
        print(json.dumps(stage(base, paths, users)), flush=True)


if __name__ == "__main__":
    main()
