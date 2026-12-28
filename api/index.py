"""WSGI entrypoint for the hosted demonstration. No access to a research database."""

import json
import os
from functools import lru_cache
from http import HTTPStatus
from urllib.parse import parse_qs

from cohortwin.accounts import Accounts, PrivateStore, cookie
from cohortwin.assistant import plan
from cohortwin.challenges import probe
from cohortwin.public_release import index_release, lookup
from cohortwin.rules import HERE, INGREDIENTS, UNITS
from cohortwin.server import unique

RELEASE = json.loads((HERE / "release.json").read_text(encoding="utf8"))
INDEX = index_release(RELEASE)
MENU = [{"title": row["title"], "query": row["query"]} for row in RELEASE["entries"]]


@lru_cache(maxsize=1)
def accounts():
    return Accounts(os.environ["CT_INVITES"], PrivateStore())


def dispatch(env, route):
    method = env["REQUEST_METHOD"]
    if method not in ("GET", "POST"):
        return 405, {"error": "method"}, []
    if method == "POST":
        if (
            env.get("HTTP_ORIGIN") != "https://" + env.get("HTTP_HOST", "")
            or env.get("HTTP_SEC_FETCH_SITE", "same-origin") != "same-origin"
        ):
            return 403, {"error": "origin"}, []
        if env.get("CONTENT_TYPE", "").split(";")[0] != "application/json":
            return 415, {"error": "json_only"}, []
        try:
            size = int(env.get("CONTENT_LENGTH") or 0)
            if not 0 < size <= 4096:
                return 413, {"error": "size"}, []
            body = json.loads(
                env["wsgi.input"].read(size).decode("utf8"), object_pairs_hook=unique
            )
        except (ValueError, OverflowError, RecursionError):
            return 400, {"error": "invalid_json"}, []
    auth = accounts()
    if method == "POST" and route in {"login", "redeem"}:
        token = auth.authenticate(body, route == "redeem")
        if not token:
            return 401, {"error": "access_denied"}, []
        return 200, {"ok": True}, [("Set-Cookie", cookie(token))]
    token = auth.session(env.get("HTTP_COOKIE", ""))
    if route == "logout" and method == "POST":
        auth.logout(token)
        return 200, {"ok": True}, [("Set-Cookie", cookie(""))]
    if not token:
        if route == "workspace":
            return 302, {}, [("Location", "/")]
        return 401, {"error": "sign_in"}, []
    if method == "GET":
        if route == "workspace":
            return 200, (HERE / "web" / "index.html").read_bytes(), []
        if route == "report":
            return 200, RELEASE["report"], []
        if route == "catalog":
            return (
                200,
                {
                    "hosted": True,
                    "profile": auth.profile(token),
                    "menu": MENU,
                    "drugs": sorted(INGREDIENTS),
                    "units": UNITS,
                    "openai": False,
                    "models": [],
                },
                [],
            )
    else:
        try:
            if route == "count":
                status, data = lookup(INDEX, body)
                return status, data, []
            if route == "plan":
                return 200, plan(body), []
            if route == "probe" and body == {}:
                return 200, probe(), []
        except (ValueError, OverflowError, RecursionError):
            return 400, {"error": "invalid_query"}, []
    return 404, {"error": "not_found"}, []


def app(environ, start_response):
    path = environ.get("PATH_INFO", "").strip("/")
    route = path.removeprefix("api/")
    if route in ("", "index", "index.py"):
        route = parse_qs(environ.get("QUERY_STRING", "")).get("route", [""])[0]
    try:
        status, data, headers = dispatch(environ, route)
    except Exception as error:
        # Log only the error class. Request fields and provider messages are private.
        print("Hosted service unavailable", type(error).__name__, flush=True)
        status, data, headers = 503, {"error": "service_unavailable"}, []
    is_page = isinstance(data, bytes)
    out = data if is_page else json.dumps(data, separators=(",", ":")).encode()
    headers.extend(
        [
            (
                "Content-Type",
                ("text/html" if is_page else "application/json") + "; charset=utf-8",
            ),
            ("Cache-Control", "private, no-store"),
            ("Vary", "Cookie"),
            ("Content-Length", str(len(out))),
        ]
    )
    start_response(f"{status} {HTTPStatus(status).phrase}", headers)
    return [out]
