"""Optional, bounded OpenAI Responses adapter. Fixed host, no redirects or tools."""

import http.client
import json
import re
import threading
from contextlib import closing

from .assistant import ROLES, SLOTS
from .query import OPS

DEFAULT_MODEL = "gpt-6-luna"
SUGGESTED = (DEFAULT_MODEL, "gpt-6.1-terra", "gpt-6.2-sol", "gpt-6.3-astra")
# Other plain text models can be selected only if listed by the project.
TEXT_MODEL = re.compile(
    r"gpt-(?:4o|4\.1|[56](?:\.\d+)?)(?:-(?:mini|nano|luna|terra|sol|astra))?(?:-\d{4}-\d{2}-\d{2})?"
)


class PlannerUnavailable(RuntimeError):
    """Public reason codes are fixed locally. Never forward provider messages."""

    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


INSTRUCTIONS = """Assign placeholders in an aggregate research question to roles.
DX is a diagnosis, MED is a medication and LAB is a percentage lab. Only these
concepts and the original study are supported. 'study' keeps all baseline rules,
including later labs and adult age, except for explicit changes. Leave inherited
numeric fields null. Use each supplied N placeholder exactly once.
age is an inclusive minimum at the first medication start. threshold is a lab
cutoff (implicit LAB for the study), op is gt/gte/lt/lte/eq or null without a cutoff.
window is an inclusive maximum number of days since that start. repeat is a
minimum count of distinct qualifying days, never raw test counts. later is true
for lab days strictly after medication start, including a follow-up window.
Choose clarify for ambiguity and unsupported for conditions you cannot express.
Never guess omitted criteria or answer a question. Return only the role assignment."""
FIELDS = {
    "status": {"type": "string", "enum": ["ready", "clarify", "unsupported"]},
    "later": {"type": "boolean"},
    "op": {"type": ["string", "null"], "enum": [*OPS, None]},
    **{r: {"type": ["string", "null"], "enum": [*SLOTS, None]} for r in ROLES},
}
FORMAT = {
    "type": "json_schema",
    "name": "research_roles",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": FIELDS,
        "required": list(FIELDS),
        "additionalProperties": False,
    },
}


def parse_response(data):
    result = json.loads(data)
    if result["status"] != "completed" or result.get("error"):
        raise ValueError()
    messages = [m for m in result["output"] if m["type"] != "reasoning"]
    if len(messages) != 1 or messages[0]["type"] != "message":
        raise ValueError()
    parts = messages[0]["content"]
    if len(parts) != 1 or parts[0]["type"] != "output_text":
        raise ValueError()
    return json.loads(parts[0]["text"])


class OpenAIPlanner:
    def __init__(self, key, model=DEFAULT_MODEL, budget=30):
        if (
            not re.fullmatch(r"[!-~]{1,512}", key)
            or not re.fullmatch(r"(?:gpt-|o[1-9])[\w.-]{0,76}", model)
            or model == key
        ):
            raise ValueError("Invalid planner configuration")
        self._key = key
        self.models = tuple(dict.fromkeys((model, *SUGGESTED)))
        self._listed = None
        self._remaining = budget
        self._gate = threading.Lock()

    def _request(self, path, payload=None):
        headers = {
            "Authorization": "Bearer " + self._key,
            "Content-Type": "application/json",
        }
        with closing(
            http.client.HTTPSConnection("api.openai.com", timeout=12)
        ) as client:
            if payload is None:
                client.request("GET", path, headers=headers)
            else:
                client.request("POST", path, json.dumps(payload), headers)
            response = client.getresponse()
            if response.status != 200:
                reasons = {
                    401: "auth",
                    403: "access",
                    404: "access",
                    429: "limit",
                    400: "incompatible",
                }
                raise PlannerUnavailable(reasons.get(response.status, "connection"))
            limit = 65536 if payload else 524288
            data = response.read(limit + 1)
            if len(data) > limit:
                raise PlannerUnavailable("response")
            return data

    def list_models(self):
        """A user-initiated check. Never send a question or return non-model metadata."""
        if not self._gate.acquire(blocking=False):
            return {"issue": "busy"}
        try:
            if self._listed is None:
                data = json.loads(self._request("/v1/models"))["data"]
                listed = {m["id"] for m in data if isinstance(m["id"], str)}
                names = [m for m in self.models if m in listed]
                names += sorted(
                    m for m in listed if TEXT_MODEL.fullmatch(m) and m not in names
                )
                self._listed = tuple(names)
                self.models = tuple(dict.fromkeys((*self.models, *names)))
            return {"models": self._listed}
        except PlannerUnavailable as error:
            return {"issue": error.reason}
        except (
            OSError,
            http.client.HTTPException,
            ValueError,
            KeyError,
            TypeError,
            RecursionError,
        ):
            return {"issue": "connection"}
        finally:
            self._gate.release()

    def interpret(self, sketch, model=None):
        if model is not None and model not in self.models:
            raise ValueError("Unsupported model")
        if not self._gate.acquire(blocking=False):
            raise PlannerUnavailable("busy")
        try:
            if self._remaining < 1:
                raise PlannerUnavailable("budget")
            self._remaining -= 1
            body = {
                "model": model or self.models[0],
                "instructions": INSTRUCTIONS,
                "input": sketch,
                "text": {"format": FORMAT},
                "store": False,
                "max_output_tokens": 1024,
            }
            return parse_response(self._request("/v1/responses", body))
        except (
            OSError,
            http.client.HTTPException,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            IndexError,
            RecursionError,
        ):
            # Neither provider details nor exception strings belong in the UI or logs.
            raise PlannerUnavailable("connection") from None
        finally:
            self._gate.release()
