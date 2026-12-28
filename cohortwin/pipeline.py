"""Build a fresh private database. Publish atomically after reconciliation."""

import csv
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import tempfile
from collections import Counter
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

from .research import CalendarCheck, study
from .rules import (
    HERE,
    LOINC,
    NUMBER_CODE,
    UNIT,
    UNITS,
    UNMAPPED,
    Reject,
    age,
    calendar,
    generic,
    observation,
    shift,
)

FILES = {
    "patients": ("ID", "BIRTHDATE"),
    "conditions": ("PATIENT", "CODE", "START"),
    "medications": ("PATIENT", "CODE", "START", "DESCRIPTION"),
    "observations": ("PATIENT", "CODE", "DATE", "VALUE", "UNITS", "TYPE"),
}
INSERT = {
    "patients": "INSERT INTO patients VALUES (?,?,?)",
    "conditions": "INSERT INTO conditions VALUES (?,?,?,?)",
    "medications": "INSERT INTO medications VALUES (?,?,?,?,?,?)",
    "observations": "INSERT INTO observations VALUES (?,?,?,?,?,?)",
}
PROFILE = {
    "DEATHDATE",
    "SSN",
    "DRIVERS",
    "PASSPORT",
    "PREFIX",
    "FIRST",
    "LAST",
    "SUFFIX",
    "MAIDEN",
    "MARITAL",
    "RACE",
    "ETHNICITY",
    "GENDER",
    "BIRTHPLACE",
    "ADDRESS",
    "CITY",
    "STATE",
    "COUNTY",
    "ZIP",
    "LAT",
    "LON",
    "HEALTHCARE_EXPENSES",
    "HEALTHCARE_COVERAGE",
    "ENCOUNTER",
    "STOP",
    "PAYER",
    "BASE_COST",
    "TOTALCOST",
    "PAYER_COVERAGE",
    "DISPENSES",
    "REASONCODE",
    "REASONDESCRIPTION",
    "DESCRIPTION",
}


class InputError(ValueError):
    """A problem with the supplied folder. Messages never include row contents."""


def locate(folder):
    """Accept the data folder itself, or the parent left behind by unzipping."""
    folder = Path(folder)
    for place in [folder, *sorted(p for p in folder.glob("*") if p.is_dir())]:
        if all((place / (name + ".csv")).is_file() for name in FILES):
            return place
    missing = [n + ".csv" for n in FILES if not (folder / (n + ".csv")).is_file()]
    raise InputError("Missing from the data folder: " + ", ".join(missing))


def learn_units(path, fields):
    """Choose the most frequent unit for each lab code the dictionary lacks.

    Deciding before loading means one bad first row cannot set the unit.
    """
    code, kind, unit = (fields.index(k) for k in ("CODE", "TYPE", "UNITS"))
    votes = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, strict=True)
        next(reader)
        for row in reader:
            if len(row) != len(fields) or row[code].strip() in UNITS:
                continue
            if row[kind].strip().lower() == "text":
                choice = "category"
            else:
                choice = row[unit].strip()
                if not UNIT.fullmatch(choice) or choice.lower() == "null":
                    continue
            votes.setdefault(row[code].strip(), Counter())[choice] += 1
    return {name: tally.most_common(1)[0][0] for name, tally in votes.items()}


def local_key(folder):
    path = folder / "linkage.key"
    try:
        with path.open("xb") as f:
            os.chmod(path, 0o600)
            f.write(secrets.token_bytes(32))
    except FileExistsError:
        pass
    key = path.read_bytes()
    if len(key) != 32:
        raise RuntimeError("invalid_local_key")
    return key


def token(key, domain, value):
    return hmac.digest(key, domain + b"\0" + value.encode("utf-8"), "sha256")[:16]


class Loader:
    def __init__(self, db, key):
        self.db, self.key = db, key
        self.people = {}
        self.today = date.today()
        self.vocabulary = UNITS.copy()
        self.check = CalendarCheck()

    def category(self, value):
        return token(self.key, b"category", value)

    def patient(self, row, rules):
        identifier = row["ID"]
        if not identifier:
            raise Reject("missing_patient")
        if identifier in self.people:
            raise Reject("duplicate_patient")
        birth = calendar(row["BIRTHDATE"])
        if birth > self.today:
            raise Reject("future_date")
        death = calendar(row["DEATHDATE"]) if row.get("DEATHDATE") else None
        if death and death < birth:
            raise Reject("invalid_interval")
        person = token(self.key, b"person", identifier)
        seed = int.from_bytes(token(self.key, b"offset", identifier)[:4], "big")
        delta = timedelta(days=(1 + seed % 180) * (1 if seed & 256 else -1))
        values = person, shift(birth, delta), shift(death, delta)
        self.people[identifier] = person, birth, death, delta
        rules["identity_replaced"] += 1
        if death is None:
            rules["open_death"] += 1
        return values

    def event(self, source, row, rules):
        identifier = row["PATIENT"]
        if not identifier:
            raise Reject("missing_patient")
        if identifier not in self.people:
            raise Reject("unknown_patient")
        person, born, died, delta = self.people[identifier]
        code = row["CODE"]
        lab = source == "observations"
        if not (LOINC if lab else NUMBER_CODE).fullmatch(code):
            raise Reject("invalid_code")
        raw = row["DATE" if lab else "START"]
        day = calendar(raw)
        if day > self.today:
            raise Reject("future_date")
        if day < born:
            raise Reject("before_birth")
        when = shift(day, delta)
        if lab:
            value, category, unit = observation(
                code,
                row["TYPE"].lower(),
                row["VALUE"],
                row["UNITS"],
                self.vocabulary,
                rules,
                self.category,
            )
            result = person, code, when, value, category, unit
            payload = value
        else:
            stop = calendar(row["STOP"]) if row.get("STOP") else None
            reversed_stop = stop is not None and stop < day
            if reversed_stop:
                stop = None
            end = shift(stop, delta)
            payload = None
            if source == "conditions":
                result = person, code, when, end
            else:
                payload = generic(code, row["DESCRIPTION"])
                result = person, code, payload, when, end, age(born, day)
                rules["unmapped_kept" if UNMAPPED in payload else "generic_mapped"] += 1
            if reversed_stop:
                rules["reversed_stop_cleared"] += 1
            if not row.get("STOP"):
                rules["open_stop"] += 1
        if died and day > died:
            rules["after_death_kept"] += 1
        if len(raw) > 10 or len(row.get("STOP", "")) > 10:
            rules["timestamp_to_day"] += 1
        if "ENCOUNTER" in row and not row["ENCOUNTER"]:
            rules["blank_encounter"] += 1
        self.check.observe(source, person, code, day, payload)
        return result

    def load(self, folder, source):
        rules, removed, blanks = Counter(), Counter(), Counter()
        seen = set()
        total = kept = 0
        with (folder / (source + ".csv")).open(encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f, strict=True)
            fields = [s.strip().upper() for s in next(reader, [])]
            if len(set(fields)) != len(fields) or not set(FILES[source]) <= set(fields):
                raise InputError(
                    f"{source}.csv needs unique columns including "
                    + ", ".join(FILES[source])
                )
            if source == "observations":
                self.vocabulary |= learn_units(folder / "observations.csv", fields)
            measured = [
                (i, key)
                for i, key in enumerate(fields)
                if key in PROFILE or key in FILES[source]
            ]
            # Fingerprints cover all source fields, even fields omitted from the clean store.
            for total, raw in enumerate(reader, 1):
                try:
                    if len(raw) != len(fields):
                        raise Reject("malformed_row")
                    values = [s.strip() for s in raw]
                    if "" in values:
                        blanks.update(k for i, k in measured if not values[i])
                    fingerprint = hashlib.blake2b(
                        repr(values).encode(), digest_size=16
                    ).digest()
                    if fingerprint in seen:
                        raise Reject("duplicate_row")
                    seen.add(fingerprint)
                    row = dict(zip(fields, values))
                    result = (
                        self.patient(row, rules)
                        if source == "patients"
                        else self.event(source, row, rules)
                    )
                    self.db.execute(INSERT[source], result)
                    if (
                        source in ("conditions", "medications")
                        and row.get("STOP")
                        and result[3 if source == "conditions" else 4] is None
                    ):
                        self.db.execute(
                            "INSERT INTO corrections VALUES (?,?,?)",
                            (source, total, "reversed_stop_cleared"),
                        )
                    kept += 1
                except Reject as exc:
                    reason = str(exc)
                    removed[reason] += 1
                    self.db.execute(
                        "INSERT INTO removals VALUES (?,?,?)", (source, total, reason)
                    )
        if total != kept + sum(removed.values()):
            raise RuntimeError("row_balance_failed")
        rules["dates_shifted"] = kept
        return dict(
            read=total,
            kept=kept,
            removed=dict(removed),
            rules=dict(rules),
            blank_fields=dict(blanks),
        )


def ingest(folder, db, key, progress=None):
    db.executescript((HERE / "schema.sql").read_text())
    loader = Loader(db, key)
    files = {}
    for source in FILES:
        files[source] = loader.load(folder, source)
        if progress:
            progress(source, files[source])
    db.executescript("""
        CREATE INDEX by_dx ON conditions(code, person);
        CREATE INDEX by_drug ON medications(generic, person, start);
        CREATE INDEX by_rx ON medications(code, person);
        CREATE INDEX by_lab ON observations(code, person, day);
    """)
    if db.execute("PRAGMA foreign_key_check").fetchone():
        raise RuntimeError("orphan_record")
    if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
        raise RuntimeError("store_integrity_failed")
    if db.execute(
        "SELECT code FROM observations GROUP BY code HAVING MIN(unit)<>MAX(unit)"
    ).fetchone():
        raise RuntimeError("mixed_units")
    for name, info in files.items():
        loaded = db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
        lost = db.execute(
            "SELECT COUNT(*) FROM removals WHERE source=?", (name,)
        ).fetchone()[0]
        if info["kept"] != loaded or info["read"] != loaded + lost:
            raise RuntimeError("store_balance_failed")
        counts = dict(db.execute(
            "SELECT reason, COUNT(*) FROM removals WHERE source=? GROUP BY reason",
            (name,),
        ))
        if counts != info["removed"]:
            raise RuntimeError("removal_balance_failed")
        corrections = db.execute(
            "SELECT COUNT(*) FROM corrections WHERE source=?", (name,)
        ).fetchone()[0]
        if corrections != info["rules"].get("reversed_stop_cleared", 0):
            raise RuntimeError("correction_balance_failed")
    births = {p: born for p, born, *_ in loader.people.values()}
    report = {"files": files, "research": study(db, loader.check.members(births))}
    db.execute("INSERT INTO report VALUES (?)", (json.dumps(report),))
    db.commit()
    return report


def build(folder, home, progress=None):
    folder, home = locate(folder), Path(home)
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    key = local_key(home)
    handle, path = tempfile.mkstemp(dir=home, suffix=".building")
    os.close(handle)
    try:
        with closing(sqlite3.connect(path)) as db:
            db.executescript(
                "PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF; PRAGMA cache_size=-32768;"
            )
            report = ingest(folder, db, key, progress)
        os.replace(path, home / "research.sqlite")
        return report
    finally:
        Path(path).unlink(missing_ok=True)
