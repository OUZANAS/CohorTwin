"""Optional independent witness for the unmodified challenge extract.

Reads only source columns and the local key. No imports from the pipeline.
Compares the source membership to the materialized study predicates. The only
outputs are a pass/fail signal and a thresholded aggregate. Any disagreement
requires investigation, especially if testing a modified input directory.
"""

import argparse
import csv
import hmac
import sqlite3
import sys
from contextlib import closing
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path


def source(folder, within_days=None, min_lab_days=1):
    def read(name):
        with (folder / (name + ".csv")).open(encoding="utf-8-sig", newline="") as f:
            yield from csv.DictReader(f, strict=True)

    births = {r["Id"]: date.fromisoformat(r["BIRTHDATE"]) for r in read("patients")}
    diabetes = {r["PATIENT"] for r in read("conditions") if r["CODE"] == "44054006"}
    first = {}
    for r in read("medications"):
        if "metformin" in r["DESCRIPTION"].casefold():
            day = date.fromisoformat(r["START"][:10])
            p = r["PATIENT"]
            first[p] = min(first.get(p, day), day)
    eligible = set()
    for p in first.keys() & diabetes & births.keys():
        day, birth = first[p], births[p]
        years = day.year - birth.year - (day.strftime("%m%d") < birth.strftime("%m%d"))
        if years >= 18:
            eligible.add(p)
    days = {}
    for r in read("observations"):
        p = r["PATIENT"]
        if p not in eligible or r["CODE"] != "4548-4" or r["UNITS"] != "%":
            continue
        day = date.fromisoformat(r["DATE"][:10])
        elapsed = (day - first[p]).days
        if elapsed <= 0 or (within_days is not None and elapsed > within_days):
            continue
        if Decimal(r["VALUE"]) > Decimal("5.7"):
            days.setdefault(p, set()).add(day)
    return {p for p, matches in days.items() if len(matches) >= min_lab_days}


def verify(folder, home, within_days=None, min_lab_days=1):
    key = (home / "linkage.key").read_bytes()
    cohort = {
        hmac.digest(key, b"person\0" + p.encode(), "sha256")[:16]
        for p in source(folder, within_days, min_lab_days)
    }
    with closing(
        sqlite3.connect(
            (home / "research.sqlite").resolve().as_uri() + "?mode=ro", uri=True
        )
    ) as db:
        stored = {
            r[0]
            for r in db.execute("""
            WITH rx AS (
              SELECT person, min(start) AS first_day, min(age_at_start) AS first_age
              FROM medications WHERE instr('+'||generic||'+','+metformin+') > 0
              GROUP BY person
            )
            SELECT rx.person FROM rx
             JOIN conditions c ON c.person=rx.person
             JOIN observations o ON o.person=rx.person
             WHERE first_age>=18 AND c.code='44054006'
               AND o.code='4548-4' AND o.unit='%' AND o.value>5.7 AND o.day>first_day
               AND (? IS NULL OR julianday(o.day)-julianday(first_day) <= ?)
             GROUP BY rx.person HAVING count(DISTINCT o.day) >= ?
        """, (within_days, within_days, min_lab_days))
        }
    if stored != cohort:
        sys.exit(
            "Mismatch. Review local rules and source version before releasing a result."
        )
    print(
        "Source and store membership agree.",
        len(stored) if len(stored) >= 10 else "Count withheld.",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--home", type=Path, default=Path(".cohortwin"))
    parser.add_argument("--within-days", type=int, help="Inclusive end of follow-up in days")
    parser.add_argument("--min-lab-days", type=int, default=1)
    args = parser.parse_args()
    if args.min_lab_days < 1 or (args.within_days is not None and args.within_days < 1):
        parser.error("Follow-up days and minimum lab days must be positive.")
    try:
        verify(args.data, args.home, args.within_days, args.min_lab_days)
    except (KeyError, ValueError, InvalidOperation, OSError, sqlite3.Error, csv.Error):
        sys.exit(
            "Audit requires the original four challenge files and their local build."
        )
