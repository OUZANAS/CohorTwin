"""Replay a short, deterministic jury review on a local challenge build."""

import argparse
import json
import threading
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path

from cohortwin.server import create_server
from cohortwin.study import original


def run(home):
    with create_server(home / "research.sqlite", 0) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            def post(path, body):
                with closing(HTTPConnection("127.0.0.1", server.server_port, timeout=15)) as client:
                    client.request("POST", path, json.dumps(body), {"Content-Type": "application/json"})
                    response = client.getresponse()
                    return response.status, json.loads(response.read())

            verify(post)
        finally:
            server.shutdown()
            thread.join()


def verify(post):
    def draft(question, context):
        status, result = post("/api/study-plan", {
            "question": question, "context": context, "use_ai": False,
        })
        if status != 200 or "query" not in result or "count" in result:
            raise RuntimeError("Study draft failed")
        return result["query"]

    current = original()
    for question, expected in (
        ("Original study", 66),
        ("What if we raise the HbA1c cutoff to 6%?", 36),
        ("Require two qualifying days within 1,825 days in the original study", 18),
    ):
        current = draft(question, current)
        status, receipt = post("/api/study-compare", current)
        if status != 200 or receipt["current"]["count"] != expected:
            raise RuntimeError("Check the study definition and source version")
        if post(receipt["replay"]["path"], current) != (200, {"count": expected}):
            raise RuntimeError("Replay mismatch")
        proof = receipt["cross_check"]
        print(question, "->", expected, "patients. Replay matched.")
        if proof:
            print("  Peak bands", " + ".join(str(p["count"]) for p in proof["parts"]), "=", expected)
    amended = draft("within 730 days", current)
    if amended != dict(current, within_days=730):
        raise RuntimeError("Unrequested rule change")
    print("Follow-up window changed. The two-day rule stayed in place.")
    boundary = draft("Include exactly 5.7% in the original study", amended)
    if post("/api/study-compare", boundary) != (403, {"withheld": True}):
        raise RuntimeError("Expected a protected boundary")
    print("Boundary protected. No count, difference or percentage returned.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(".cohortwin"))
    args = parser.parse_args()
    if not (args.home / "research.sqlite").is_file():
        parser.error("Build the challenge database first with run.py --data ... --build-only")
    run(args.home)
