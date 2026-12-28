"""Context-bound study drafts and independently replayable comparisons.

No chat history or database handle is available to the planner. Only approved
count endpoints can supply evidence, after the caller reviews the draft.
"""

import re

from .assistant import plan
from .query import InvalidQuery, check, compile_query
from .research import ADULT, CUTOFF, DIAGNOSIS, DRUG, LAB, MINIMUM


def original():
    return {
        "diagnosis": DIAGNOSIS,
        "drug": DRUG,
        "min_age": ADULT,
        "after_drug": True,
        "lab": {"code": LAB, "op": "gt", "value": CUTOFF},
    }


def validate(query):
    """Freeze the study population, assay and timing before any interpretation."""
    compile_query(query)
    check(
        query.get("diagnosis") == DIAGNOSIS
        and query.get("drug") == DRUG
        and query.get("after_drug") is True
        and query.get("min_age", 0) >= ADULT
        and query["lab"]["code"] == LAB
        and query["lab"]["op"] in {"gt", "gte"}
        and 0 <= query["lab"]["value"] <= 100
    )


def differences(before, after):
    """Compare explicit defaults too. No patient data is needed for a rule diff."""
    def fields(q):
        return {
            "min_age": q["min_age"],
            "comparison": q["lab"]["op"],
            "cutoff_percent": q["lab"]["value"],
            "within_days": q.get("within_days"),
            "min_lab_days": q.get("min_lab_days", 1),
        }

    old = fields(before)
    return [
        {"rule": key, "before": old[key], "after": value}
        for key, value in fields(after).items()
        if old[key] != value
    ]


def follow_up(body, provider=None):
    """Stateless follow-ups. No cross-tab or cross-reviewer memory."""
    check(type(body) is dict and {"question", "use_ai"} <= body.keys())
    check(body.keys() <= {"question", "use_ai", "context"})
    check(type(body["use_ai"]) is bool)
    current = body.get("context", original())
    validate(current)
    text = body["question"]
    check(type(text) is str and 1 <= len(text) <= 300)
    text = " ".join(text.lower().split()).rstrip(" ?.")
    reset = re.fullmatch(r"(?:back to )?(?:the )?original study", text)
    if reset:
        return {"mode": "local", "query": original(), "changes": differences(current, original())}

    # Only an explicit reference to the original study clears other filters.
    text = re.sub(r"^what if (?:we )?", "", text)
    text = re.sub(r"^the original study starts at age ", "original study age ", text)
    text = re.sub(r"^limit the original study to ", "original study within ", text)
    text = re.sub(r"^limit follow-up to ", "within ", text)
    suffix = re.search(r" (?:in|for) the original study$", text)
    if suffix:
        text = "original study " + text[:suffix.start()]
    source = re.match(r"^(?:in |for )?(?:the )?(original )?study\b[, ]*", text)
    base = current
    if source:
        if source[1]:
            base = original()
        text = text[source.end():]
    if not text or "original" in text or "study" in text:
        return {"issue": "clarify"}

    # A change in cutoff keeps the active boundary unless explicitly replaced.
    adjustment = re.fullmatch(
        r"(raise|lower|set|change) (?:the )?(?:hba1c )?(?:cutoff|threshold) "
        r"to (\d{1,3}(?:\.\d{1,3})?)\s*%?", text,
    )
    if adjustment:
        action, value = adjustment.groups()
        old = base["lab"]["value"]
        if (action == "raise" and float(value) <= old) or (
            action == "lower" and float(value) >= old
        ):
            return {"issue": "clarify"}
        op = "above" if base["lab"]["op"] == "gt" else "at least"
        text = f"{op} {value}%"
    text = re.sub(r"^include exactly (?=\d)", "at least ", text)
    text = re.sub(r"^within the first ", "within ", text)
    text = re.sub(r"^require ", "", text)
    text = re.sub(r"\bqualifying days\b", "distinct days", text)
    if not re.search(r"\d|\b(?:one|two|three|four|five)\b", text):
        return {"issue": "clarify"}
    if body["use_ai"] and provider is None:
        return {"issue": "ai_disabled"}

    # The existing planner masks vocabulary and values before any provider call.
    # It cannot replace the context, return counts, or submit the generated query.
    draft = plan(
        {"question": "study " + text, "use_ai": body["use_ai"]},
        provider,
        study_context=base,
    )
    if "query" not in draft:
        return draft
    try:
        validate(draft["query"])
    except InvalidQuery:
        return {"issue": "review"}
    return {**draft, "changes": differences(current, draft["query"])}


def check_peaks(query, current, bands):
    """Corroborate a strict threshold using complete (low, high] report bands."""
    if (
        query["min_age"] != ADULT
        or query.get("min_lab_days", 1) != 1
        or "within_days" in query
        or query["lab"]["op"] != "gt"
    ):
        return None
    cutoff = query["lab"]["value"]
    start = next((i for i, row in enumerate(bands) if row[0] == cutoff), None)
    if start is None:
        return None
    # The public report groups the maximum lab per person. The count query
    # instead deduplicates people with any qualifying observation.
    parts = []
    for low, high, n in bands[start:]:
        if (
            low != cutoff or low is None or (high is not None and high <= low)
            or type(n) is not int or n < MINIMUM
        ):
            raise RuntimeError("Inconsistent report bands")
        parts.append({"above": low, "at_most": high, "count": n})
        cutoff = high
    if cutoff is not None or sum(part["count"] for part in parts) != current:
        raise RuntimeError("Peak check failed")
    return {"method": "peak_bands", "parts": parts, "matched": True}


def compare(query, read_count, bands=()):
    """Release no partial receipt on refusal. Never infer overlap from totals."""
    validate(query)
    baseline = original()
    results = []
    for request in (baseline, query):
        status, answer = read_count(request)
        if status != 200:
            if status == 422:
                return 422, {"unpublished": True}
            if status == 403:
                return 403, {"withheld": True}
            raise RuntimeError("Count unavailable")
        value = answer["count"]
        if type(value) is not int or value < MINIMUM:
            return 403, {"withheld": True}
        results.append(value)

    total, current = results
    receipt = {
        "reference": {"query": baseline, "count": total},
        "current": {"query": query, "count": current},
        "changes": differences(baseline, query),
        "replay": {"method": "POST", "path": "/api/count"},
    }
    # Every other change can only narrow the reference population. Lowering
    # the threshold or including the baseline boundary breaks that guarantee.
    lab = query["lab"]
    stricter = lab["value"] > CUTOFF or (
        lab["value"] == CUTOFF and lab["op"] == "gt"
    )
    if stricter:
        if current > total:
            raise RuntimeError("Inconsistent subset result")
        gap = total - current
        if 0 < gap < MINIMUM:
            return 403, {"withheld": True}
        receipt["subset"] = {
            "excluded": gap,
            "retained_percent": round(100 * current / total, 1),
        }
    receipt["cross_check"] = check_peaks(query, current, bands)
    return 200, receipt
