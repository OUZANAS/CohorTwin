"""Compile a shared, immutable release from the private store on the operator's machine."""

import argparse
import json
from contextlib import closing
from pathlib import Path

from .privacy import ReleaseHistory
from .query import compile_query, count
from .research import ADULT, CUTOFF, DIAGNOSIS, DRUG, LAB, MINIMUM
from .rules import INGREDIENTS
from .server import connect, summary


def signature(query):
    """Reject arbitrary inputs, then normalize equivalent defaults for public lookup."""
    _, values = compile_query(query)
    if values.get("days") == 1:
        values.pop("days")
    if "value" in values:
        values["value"] = float(values["value"])
        values["op"] = query["lab"]["op"]
        values["after"] = query.get("after_drug", False)
    return tuple(sorted(values.items()))


def candidates():
    """This fixed menu is independent of the input data and contains no answers."""
    diagnosis = {"diagnosis": DIAGNOSIS}
    adult = {"drug": DRUG, "min_age": ADULT}
    base = {**diagnosis, **adult, "after_drug": True}
    lab = {"code": LAB, "op": "gt", "value": CUTOFF}
    study = {**base, "lab": lab}
    yield "Original study", study
    yield (
        "Two test days within 1,825 days",
        dict(study, min_lab_days=2, within_days=1825),
    )
    yield "HbA1c above 6%", dict(study, lab=dict(lab, value=6))
    yield "Include exactly 5.7%", dict(study, lab=dict(lab, op="gte"))
    yield "Age 50 or older at first start", dict(study, min_age=50)
    yield "Type 2 diabetes only", diagnosis
    yield "Lisinopril prescriptions", {"drug": "lisinopril"}
    yield "Diabetes and adult metformin start", {**diagnosis, **adult}
    yield "Diabetes and metformin at any age", {**diagnosis, "drug": DRUG}
    yield "Adult metformin start", adult
    yield "No timing restriction", dict(study, after_drug=False)
    yield "Any diagnosis at adult start", {**adult, "lab": lab, "after_drug": True}
    yield "Two or more qualifying days", dict(study, min_lab_days=2)
    for days in (30, 90, 180, 365, 730, 1095, 1825, 3650):
        for repeat in (1, 2):
            q = dict(study, within_days=days)
            if repeat == 2:
                q["min_lab_days"] = 2
            yield f"{repeat}+ test days within {days:,} days", q
    for age in (21, 25, 30, 35, 40, 45, 55, 60, 65, 70, 75, 80):
        yield f"Age {age}+ at first start", dict(study, min_age=age)
    for threshold in (
        4,
        4.5,
        5,
        5.5,
        5.6,
        5.7,
        5.8,
        5.9,
        6,
        6.1,
        6.2,
        6.5,
        7,
        7.5,
        8,
        9,
        10,
    ):
        for op, word in (
            ("gt", "above"),
            ("gte", "at least"),
            ("lt", "below"),
            ("lte", "at most"),
            ("eq", "equal to"),
        ):
            test = dict(lab, value=threshold, op=op)
            yield f"Study · HbA1c {word} {threshold}%", dict(study, lab=test)
            if threshold in (5, 5.7, 6, 6.5, 7, 8, 10):
                yield f"Lab only · HbA1c {word} {threshold}%", {"lab": test}
    for drug in sorted(INGREDIENTS):
        yield f"Drug only · {drug}", {"drug": drug}


def generate(db):
    report = summary(db)
    study = report["research"]
    if not study["verified"] or not study["count"] or not report["files"]:
        raise ValueError("A verified and releasable synthetic study is required.")
    history = ReleaseHistory.from_dashboard(db, study)
    seen, entries = set(), []
    for title, query in candidates():
        key = signature(query)
        if key in seen:
            continue
        seen.add(key)
        result = count(db, query, history=history)
        # The public artifact contains no sets, tokens, rejected rows or small totals.
        entries.append({"title": title, "query": query, "count": result.get("count")})
    if entries[0]["count"] != study["count"]:
        raise ValueError("Reference count mismatch")
    return {"report": report, "entries": entries}


def index_release(release):
    index = {}
    for item in release["entries"]:
        key = signature(item["query"])
        number = item["count"]
        if key in index or (
            number is not None and (type(number) is not int or number < MINIMUM)
        ):
            raise ValueError("Invalid aggregate release")
        index[key] = number
    return index


def lookup(index, query):
    key = signature(query)
    if key not in index:
        return 422, {"unpublished": True}
    number = index[key]
    if number is None:
        return 403, {"withheld": True}
    return 200, {"count": number}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Generate a fixed public release from the synthetic study"
    )
    parser.add_argument("--home", type=Path, required=True)
    args = parser.parse_args()
    with closing(connect(args.home / "research.sqlite")) as db:
        release = generate(db)
    index = index_release(release)
    out = Path(__file__).with_name("release.json")
    out.write_text(
        json.dumps(release, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(
        f"{len(index)} reviewed queries, {sum(n is not None for n in index.values())} released counts"
    )
