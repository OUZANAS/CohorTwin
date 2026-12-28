"""WSGI entrypoint for the hosted demonstration. No access to a research database."""

import json
import os
import time
from functools import lru_cache
from http import HTTPStatus
from urllib.parse import parse_qs

from cohortwin.accounts import COOKIE, Accounts, PrivateStore, cookie, digest
from cohortwin.assistant import plan
from cohortwin.challenges import probe
from cohortwin.openai_planner import DEFAULT_MODEL, OpenAIPlanner, PlannerUnavailable
from cohortwin.public_release import index_release, lookup
from cohortwin.rules import HERE, INGREDIENTS, UNITS
from cohortwin.server import unique
from cohortwin.study import compare, follow_up

RELEASE = json.loads((HERE / "release.json").read_text(encoding="utf8"))
INDEX = index_release(RELEASE)
MENU = [{"title": row["title"], "query": row["query"]} for row in RELEASE["entries"]]


# Visitors see only the prechecked aggregates, so reading them needs no account.
GUEST = {
    "GET": {"workspace", "report", "catalog"},
    "POST": {"count", "plan", "probe", "study-plan", "study-compare"},
}


def guest(env, route):
    return (
        os.environ.get("CT_GUEST", "on") != "off"
        and COOKIE not in env.get("HTTP_COOKIE", "")
        and route in GUEST[env["REQUEST_METHOD"]]
    )


@lru_cache(maxsize=1)
def accounts():
    return Accounts(os.environ["CT_INVITES"], PrivateStore())


class ReviewerPlanner:
    """Only masked study drafts can consume the operator's optional AI budget."""

    LIMIT = 12

    def __init__(self, auth, token):
        user = token.split(".")[0]
        self.configure(auth.storage, digest(auth.invites[user]))

    def configure(self, storage, owner):
        self.storage = storage
        self.prefix = "ai-slots/" + owner + "/"
        self.models = (os.environ.get("CT_STUDY_MODEL", DEFAULT_MODEL).strip(),)

    def interpret(self, sketch, model=None):
        # plan() has already checked any requested model against self.models.
        # Find a free slot in a bounded, append-only set. The create is atomic
        # across workers. Collisions and store failures fall back to local rules.
        def path(i):
            return f"{self.prefix}{i}.json"

        low, high = 0, self.LIMIT
        try:
            while low < high:
                mid = (low + high) // 2
                if self.storage.exists(path(mid)):
                    low = mid + 1
                else:
                    high = mid
            if low < self.LIMIT:
                self.storage.create(path(low), {"used": True})
        except Exception:
            raise PlannerUnavailable("busy") from None
        if low == self.LIMIT:
            raise PlannerUnavailable("budget")
        try:
            planner = OpenAIPlanner(ai_key(), self.models[0])
        except ValueError:
            raise PlannerUnavailable("auth") from None
        return planner.interpret(sketch)


class GuestPlanner(ReviewerPlanner):
    """One daily allowance shared by all visitors, plus a short per-visitor limit."""

    LIMIT = 100
    PER_VISITOR = 10
    WINDOW = 600
    answers = {}
    visits = {}

    def __init__(self, visitor):
        self.visitor = digest(visitor)
        self.configure(PrivateStore(), time.strftime("guest-%Y%m%d", time.gmtime()))

    def interpret(self, sketch, model=None):
        # The masked wording holds no values, so an identical sketch has the same roles.
        known = (self.models[0], sketch)
        if known in self.answers:
            return dict(self.answers[known])
        now = time.time()
        recent = [t for t in self.visits.get(self.visitor, []) if t > now - self.WINDOW]
        if len(recent) >= self.PER_VISITOR:
            raise PlannerUnavailable("budget")
        if len(self.visits) > 1000:
            self.visits.clear()
        self.visits[self.visitor] = recent + [now]
        roles = super().interpret(sketch)
        if len(self.answers) < 500:
            self.answers[known] = dict(roles)
        return roles


def ai_key():
    return os.environ.get("CT_STUDY_OPENAI_KEY", "").strip()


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
    if guest(env, route):
        visitor = env.get("HTTP_X_REAL_IP", "unknown")
        provider = GuestPlanner(visitor) if ai_key() else None
        return serve(method, route, body if method == "POST" else None, None, provider)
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
    provider = ReviewerPlanner(auth, token) if ai_key() else None
    profile = auth.profile(token) if route == "catalog" else None
    return serve(method, route, body if method == "POST" else None, profile, provider)


def serve(method, route, body, profile, provider=None):
    """Answer from the fixed release. No path here can reach patient records."""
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
                    "profile": profile,
                    "menu": MENU,
                    "drugs": sorted(INGREDIENTS),
                    "units": UNITS,
                    "openai": provider is not None,
                    "models": provider.models if provider else [],
                },
                [],
            )
    else:
        try:
            if route == "count":
                status, data = lookup(INDEX, body)
                return status, data, []
            if route == "plan":
                return 200, plan(body, provider), []
            if route == "study-plan":
                return 200, follow_up(body, provider), []
            if route == "study-compare":
                bands = RELEASE["report"]["research"]["bands"]
                status, receipt = compare(body, lambda query: lookup(INDEX, query), bands)
                return status, receipt, []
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
