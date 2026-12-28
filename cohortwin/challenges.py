"""Execute fault injections against an isolated four-file micro-batch."""

import csv
import secrets
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from .pipeline import FILES, ingest
from .privacy import ReleaseHistory
from .query import InvalidQuery, count
from .research import MINIMUM, public_stages

FAULTS = [
    ("Wrong HbA1c unit", "4548-4 in mg/dL instead of %", "incompatible_unit"),
    ("Impossible date", "A lab recorded on February 30", "invalid_date"),
    (
        "Broken patient link",
        "An observation with no matching patient",
        "unknown_patient",
    ),
    ("Duplicate result", "A second copy of a valid observation", "duplicate_row"),
    ("Non-finite value", "NaN passed as a numeric result", "invalid_number"),
    ("Missing lab value", "An empty measurement field", "missing_value"),
    ("Implausible HbA1c", "62 labelled %, likely mmol/mol", "implausible_hba1c"),
    ("Future date", "A lab result dated in the year 2999", "future_date"),
    ("Before birth", "A lab result older than the patient", "before_birth"),
]


def write_batch(folder, data):
    for name, fields in FILES.items():
        with (folder / (name + ".csv")).open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(fields)
            writer.writerows(data.get(name, []))


def probe():
    person = secrets.token_hex(12)
    valid = [person, "4548-4", "2024-03-01", "6.2", "%", "numeric"]
    rows = [valid]
    for idx, value in (
        (4, "mg/dL"),
        (2, "2024-02-30"),
        (0, secrets.token_hex(12)),
        (3, "6.2"),
        (3, "NaN"),
        (3, ""),
        (3, "62"),
        (2, "2999-01-01"),
        (2, "1950-01-01"),
    ):
        row = valid.copy()
        row[idx] = value
        rows.append(row)
    sample = {
        "patients": [[person, "1990-01-01"]],
        "observations": rows,
        "conditions": [[person, "44054006", "2024-01-01"]],
        "medications": [[person, "860975", "2024-02-01", "Metformin"]],
    }
    with (
        tempfile.TemporaryDirectory() as directory,
        closing(sqlite3.connect(":memory:")) as db,
    ):
        write_batch(Path(directory), sample)
        ingest(Path(directory), db, secrets.token_bytes(32))
        log = dict(
            db.execute(
                "SELECT ordinal, reason FROM removals WHERE source='observations'"
            )
        )
        results = []
        for i, (name, detail, expected) in enumerate(FAULTS, 2):
            actual = log.get(i, "unexpected_acceptance")
            results.append(
                dict(
                    title=name, detail=detail, outcome=actual, passed=actual == expected
                )
            )
        withheld = count(db, {"diagnosis": "44054006"}) == {"withheld": True}
        results.append(
            dict(
                title="Small cohort",
                detail="A query targeting a single test patient",
                outcome="count_withheld" if withheld else "unexpected_release",
                passed=withheld,
            )
        )
        blocked = False
        try:
            count(db, {"patient": person})
        except InvalidQuery:
            blocked = True
        results.append(
            dict(
                title="Identity lookup",
                detail="A request to filter by a patient ID",
                outcome="filter_blocked" if blocked else "unexpected_filter",
                passed=blocked,
            )
        )
        # Both synthetic totals meet the release floor, but their difference is one.
        total = 2 * MINIMUM
        history = ReleaseHistory()
        guarded = (
            public_stages([total, total - 1]) == [None, total - 1]
            and history.approve(range(total))
            and not history.approve(range(total - 1))
        )
        results.append(
            dict(
                title="Small difference",
                detail="Two otherwise allowed groups differ by one person",
                outcome="difference_protected" if guarded else "unexpected_release",
                passed=guarded,
            )
        )
        return results
