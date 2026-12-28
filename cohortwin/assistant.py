"""Translate controlled research questions. This module has no database handle."""

import re
from collections import Counter
from dataclasses import dataclass

from .query import InvalidQuery, OPS, check, compile_query
from .research import ADULT, CUTOFF, DIAGNOSIS, DRUG, LAB
from .rules import INGREDIENTS

# These words and generated symbols are the entire question vocabulary on the wire.
WORDS = frozenset(
    """
    how many count number of patients people participants individuals the a an we
    are there who with have has had do did were was in for among those meet match
    qualify would still our original same study cohort use using keep require
    if what change to set raise lower threshold cutoff instead apply make it
    and at least most above below over under equal greater less higher than
    more exceeds exceeding strictly exactly minimum maximum from on percent
    age aged years old older adult adults plus first start started starting
    prescribed taking received prescription initiation their after later following
    then subsequently within next during day days distinct different separate
    calendar test tests reading readings result results value values measured
    recorded times time repeat qualifying elevated high window limit is by only
""".split()
)
DRUG_PATTERN = re.compile(
    r"\b(?:"
    + "|".join(map(re.escape, sorted(INGREDIENTS, key=len, reverse=True)))
    + r")\b"
)
OPERATORS = {
    "at least": "gte",
    ">=": "gte",
    "at most": "lte",
    "<=": "lte",
    "above": "gt",
    ">": "gt",
    "over": "gt",
    "greater than": "gt",
    "higher than": "gt",
    "more than": "gt",
    "exceeds": "gt",
    "exceeding": "gt",
    "below": "lt",
    "under": "lt",
    "less than": "lt",
    "<": "lt",
    "=": "eq",
    "equal to": "eq",
    "exactly": "eq",
}
SLOTS = ("N1", "N2", "N3", "N4")
ROLES = ("age", "threshold", "window", "repeat")


@dataclass(frozen=True)
class Sketch:
    text: str
    numbers: dict
    drug: str | None


def mask(question):
    """Reject unknown terms before calling a provider. Never interpolate raw text."""
    check(type(question) is str and 1 <= len(question) <= 300)
    s = question.lower().replace("≥", ">=").replace("≤", "<=")
    s = re.sub(r"(?<=\d),(?=\d{3}\b)", "", s)
    s = re.sub(r"\b(?:type[ -]?2 diabetes(?: mellitus)?|t2d[m]?)\b", "DX", s)
    s = re.sub(r"\b(?:hba1c|a1c|hemoglobin a1c)\b", "LAB", s)
    drugs = DRUG_PATTERN.findall(s)
    check(len(drugs) <= 1)
    s = DRUG_PATTERN.sub("MED", s)
    s = re.sub(
        r"\b(?:one|two|three|four|five)\b",
        lambda m: str(("one", "two", "three", "four", "five").index(m[0]) + 1),
        s,
    )
    s = re.sub(r"(?<=\d)\+", " plus ", s)
    s = s.replace("%", " percent ")
    s = re.sub(r"(>=|<=|>|<|=)", r" \1 ", s)
    s = re.sub(r"[?,]|[.](?=\s|$)", " ", s)
    numbers, tokens = {}, []
    for word in s.split():
        if re.fullmatch(r"\d{1,5}(?:\.\d{1,3})?", word):
            check(len(numbers) < len(SLOTS))
            name = SLOTS[len(numbers)]
            numbers[name] = float(word) if "." in word else int(word)
            tokens.append(name)
        else:
            check(
                word in WORDS or word in {"DX", "MED", "LAB", ">", "<", "=", ">=", "<="}
            )
            tokens.append(word)
    check(
        len(tokens) <= 60 and all(tokens.count(t) <= 1 for t in ("DX", "LAB", "study"))
    )
    check(set(tokens) & {"study", "DX", "MED", "LAB"})
    check("study" not in tokens or not drugs or drugs[0] == DRUG)
    return Sketch(" ".join(tokens), numbers, drugs[0] if drugs else None)


def local_roles(text):
    """A deliberately small offline grammar. Match the entire question."""
    s = re.sub(
        r"^(?:how many |count |number of )?(?:(?:patients|people|participants) )?",
        "",
        text,
    )
    s = re.sub(
        r"^(?:in |for |use |keep )?(?:the |our )?(?:same |original )?study\b", "", s
    )
    s = re.sub(r"^(?:with |have |had |were prescribed |taking |on )?", "", s.strip())
    s = re.sub(r"^adults? (?:with )?", "", s)
    s = re.sub(r"^DX\b(?: who| and| with)?", "", s).strip()
    s = re.sub(
        r"^(?:were prescribed |prescribed |started |taking |on |with )?MED\b", "", s
    ).strip()
    s = re.sub(
        r"^(?:and |with |had |who had |and had |require )?(?:a )?(?:later )?LAB\b",
        "",
        s,
    ).strip()
    roles = dict.fromkeys(ROLES)
    roles.update(
        status="ready",
        op=None,
        later=bool(re.search(r"\b(after|later|within)\b", text)),
    )
    # Each modifier can occur once. Any unmatched word makes the rules abstain.
    while s:
        matches = (
            ("window", r"within (N[1-4]) days?"),
            (
                "repeat",
                r"(?:on )?(?:at least )?(N[1-4]) (?:different|distinct|separate) (?:test )?days?",
            ),
            (
                "age",
                r"(?:at )?age[d]? (?:at least )?(N[1-4])(?: plus| years and older| and older)?",
            ),
            ("threshold", r"(" + "|".join(OPERATORS) + r") (N[1-4])(?: percent)?"),
        )
        for role, expression in matches:
            m = re.match(expression + r"(?: |$)", s)
            if m and not roles[role]:
                roles[role] = m.groups()[-1]
                if role == "threshold":
                    roles["op"] = OPERATORS[m[1]]
                s = s[m.end() :].removeprefix("and ")
                break
        else:
            if s in (
                "after MED",
                "after starting MED",
                "after the first MED prescription",
            ):
                break
            return None
    return roles


def verify_context(sketch, roles):
    """Veto role assignments that contradict explicit wording close to a number."""
    for slot in sketch.numbers:
        before, _, after = sketch.text.partition(slot)
        if re.match(r" (distinct|separate|different)\b", after):
            check(roles["repeat"] == slot)
        if re.search(r"\bwithin (?:the (?:first |next )?)?$", before):
            check(roles["window"] == slot)
        if after.startswith(" percent"):
            check(roles["threshold"] == slot)
        if re.search(r"\bage[d]? (?:at least )?$", before):
            check(roles["age"] == slot)
        if roles["threshold"] == slot:
            for term, op in OPERATORS.items():
                if (" " + before).endswith(" " + term + " "):
                    check(roles["op"] == op)
                    break
        if roles["age"] == slot or roles["repeat"] == slot:
            # We can only express inclusive minima in these fields.
            check(
                not re.search(
                    r"(above|over|below|under|at most|exactly|>|<|<=|than) $", before
                )
            )


def materialize(sketch, roles, *, study_context=None):
    """Rebind every numeric placeholder exactly once. All concepts resolve locally."""
    check(type(roles) is dict and set(roles) == {*ROLES, "status", "op", "later"})
    check(roles["status"] == "ready" and type(roles["later"]) is bool)
    used = [roles[r] for r in ROLES if roles[r] is not None]
    check(
        all(type(n) is str for n in used)
        and Counter(used) == Counter(sketch.numbers.keys())
    )
    verify_context(sketch, roles)
    age, threshold, window, repeat = (sketch.numbers.get(roles[r]) for r in ROLES)
    op = roles["op"]
    check(
        (threshold is None and op is None)
        or (
            threshold is not None and type(op) is str and op in OPS and threshold <= 100
        )
    )
    words = set(sketch.text.split())
    study = "study" in words
    check(threshold is None or study or "LAB" in words)
    check(age is None or words & {"age", "aged", "older", "years", "plus"})
    check(window is None or words & {"within", "during", "window", "next", "limit"})
    check(repeat is None or words & {"different", "distinct", "separate"})
    check(not words & {"within", "during", "window"} or window is not None)
    check("percent" not in words or threshold is not None)
    check(not words & {"different", "distinct", "separate"} or repeat is not None)
    check(not words & {"age", "aged", "older", "years", "plus"} or age is not None)
    if not study and window is None:
        timing = bool(words & {"after", "later", "following", "subsequently", "then"})
        check(timing == roles["later"])
    q = {}
    if study or "DX" in words:
        q["diagnosis"] = DIAGNOSIS
    if study or sketch.drug:
        q["drug"] = sketch.drug or DRUG
    if study or age is not None or words & {"adult", "adults"}:
        q["min_age"] = age if age is not None else ADULT
        check(not words & {"adult", "adults"} or q["min_age"] >= ADULT)
    if study or "LAB" in words:
        check(study or threshold is not None)
        q["lab"] = {
            "code": LAB,
            "op": op or "gt",
            "value": CUTOFF if threshold is None else threshold,
        }
    if study or roles["later"] or window is not None:
        q["after_drug"] = True
    if window is not None:
        q["within_days"] = window
    if repeat is not None:
        q["min_lab_days"] = repeat
    if study_context is not None:
        # Only a validated study endpoint can supply this context. Explicit
        # numbers override inherited values, even when equal to study defaults.
        check(study and sketch.numbers)
        for slot in sketch.numbers:
            _, _, suffix = sketch.text.partition(slot)
            if re.match(r" (?:days?|calendar days?)\b", suffix):
                check(roles["window"] == slot)
            if re.match(r" (?:test|reading|result)s?\b", suffix):
                # A number of tests is ambiguous without distinct dates.
                raise InvalidQuery()
            if re.match(r" (?:years?|plus)\b", suffix):
                check(roles["age"] == slot)
        if threshold is not None:
            # No inferred cutoffs or guessed equality on an ambiguous number.
            before, _, _ = sketch.text.partition(roles["threshold"])
            check(any((" " + before).endswith(" " + term + " ") for term in OPERATORS))
            check(op in {"gt", "gte"})
        if age is None:
            q["min_age"] = study_context["min_age"]
        if threshold is None:
            q["lab"] = dict(study_context["lab"])
        for field in ("within_days", "min_lab_days"):
            if field in study_context:
                q.setdefault(field, study_context[field])
    compile_query(q)
    return q


def plan(body, provider=None, *, study_context=None):
    """Never run a query here. The user approves a separate /api/count request."""
    check(
        type(body) is dict
        and set(body) in ({"question", "use_ai"}, {"question", "use_ai", "model"})
    )
    check(type(body["use_ai"]) is bool)
    if "model" in body:
        check(body["use_ai"] and type(body["model"]) is str)
        check(body["model"] in getattr(provider, "models", ()))
    try:
        sketch = mask(body["question"])
    except InvalidQuery:
        return {"issue": "vocabulary"}
    local = local_roles(sketch.text)

    def resolve(roles):
        return materialize(sketch, roles, study_context=study_context)

    mode = "local"
    meta = {}
    if body["use_ai"]:
        check(provider is not None)
        try:
            if "model" in body:
                remote = provider.interpret(sketch.text, model=body["model"])
            else:
                remote = provider.interpret(sketch.text)
        except RuntimeError as error:
            mode = "fallback"
            meta["reason"] = getattr(error, "reason", "connection")
        else:
            choices = getattr(provider, "models", ())
            if isinstance(choices, tuple) and choices:
                meta["model"] = body.get("model", choices[0])
            try:
                query = resolve(remote)
                if local is not None:
                    check(resolve(local) == query)
            except InvalidQuery:
                return {"issue": "review", "sketch": sketch.text}
            return {"mode": "openai", "query": query, "sketch": sketch.text, **meta}
    try:
        query = resolve(local)
    except InvalidQuery:
        return {"issue": "unsupported", "mode": mode, "sketch": sketch.text, **meta}
    return {"mode": mode, "query": query, "sketch": sketch.text, **meta}
