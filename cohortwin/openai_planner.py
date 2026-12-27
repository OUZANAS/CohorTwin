"""Optional, bounded OpenAI Responses adapter. Fixed host, no redirects or tools."""

import http.client
import json
import re
import threading
from contextlib import closing

from .assistant import ROLES, SLOTS
from .query import OPS

DEFAULT_MODEL = "gpt-6-luna"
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
        if not re.fullmatch(r"[!-~]{1,512}", key) or not re.fullmatch(
            r"[\w.-]{1,80}", model
        ):
            raise ValueError("Invalid planner configuration")
        self._key = key
        self._model = model
        self._remaining = budget
        self._gate = threading.Lock()

    def interpret(self, sketch):
        if not self._gate.acquire(blocking=False):
            raise RuntimeError()
        try:
            if self._remaining < 1:
                raise RuntimeError()
            self._remaining -= 1
            body = json.dumps(
                {
                    "model": self._model,
                    "instructions": INSTRUCTIONS,
                    "input": sketch,
                    "text": {"format": FORMAT},
                    "store": False,
                    "max_output_tokens": 1024,
                }
            )
            headers = {
                "Authorization": "Bearer " + self._key,
                "Content-Type": "application/json",
            }
            with closing(
                http.client.HTTPSConnection("api.openai.com", timeout=12)
            ) as client:
                client.request("POST", "/v1/responses", body, headers)
                response = client.getresponse()
                if response.status != 200:
                    raise RuntimeError()
                data = response.read(65537)
                if len(data) > 65536:
                    raise RuntimeError()
                return parse_response(data)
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
            raise RuntimeError() from None
        finally:
            self._gate.release()
