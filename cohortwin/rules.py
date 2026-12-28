"""Explicit, local, version-controlled terminology and calendar rules."""

import json
import math
import re
from datetime import date, datetime
from pathlib import Path

HERE = Path(__file__).parent
DRUGS = json.loads((HERE / "ingredients.json").read_text())
UNITS = json.loads((HERE / "units.json").read_text())
INGREDIENTS = {i for v in DRUGS.values() for i in v.split("+")}
ALIASES = {"glucophage": "metformin", "fortamet": "metformin", "glumetza": "metformin"}
NAMES = re.compile(
    r"\b("
    + "|".join(
        map(re.escape, sorted(INGREDIENTS | ALIASES.keys(), key=len, reverse=True))
    )
    + r")\b"
)
LOINC = re.compile(r"(?:[0-9]{1,10}(?:-[0-9])?|QALY|DALY|QOLS)")
NUMBER_CODE = re.compile(r"[0-9]{1,18}")
ISO = re.compile(
    r"\d{4}-\d\d-\d\d(?:[T ]\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d:\d\d)?)?"
)


UNMAPPED = "rxnorm:"
# UCUM-style symbols only, so a free-text note cannot enter through the unit column.
UNIT = re.compile(r"[A-Za-z0-9%/\[\]{}#_.*^-]{1,24}")
HBA1C = "4548-4"
HBA1C_LIMIT = 25  # Above any plausible reading. Catches mmol/mol labelled as %.


class Reject(ValueError):
    """Only fixed rule labels may leave the validator."""


def generic(code, label):
    if code in DRUGS:
        return DRUGS[code]
    names = dict.fromkeys(ALIASES.get(m, m) for m in NAMES.findall(label.casefold()))
    # Keep the row when an ingredient is unknown, but never copy its free text.
    if len(names) < len(label.split(" / ")):
        names[UNMAPPED + code] = None
    return "+".join(names)


def calendar(raw):
    if not raw:
        raise Reject("missing_date")
    if not ISO.fullmatch(raw):
        raise Reject("invalid_date")
    try:
        # Extract the written day without converting offsets to UTC.
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()
    except ValueError:
        raise Reject("invalid_date") from None


def shift(day, delta):
    if day is None:
        return None
    try:
        return (day + delta).isoformat()
    except OverflowError:
        raise Reject("date_out_of_range") from None


def age(born: date, day: date):
    return day.year - born.year - ((day.month, day.day) < (born.month, born.day))


def observation(code, kind, raw, unit, vocabulary, rules, tokenize):
    if not raw:
        raise Reject("missing_value")
    if kind not in ("numeric", "text"):
        raise Reject("invalid_type")
    target = vocabulary.get(code)
    if kind == "text":
        if target != "category":
            raise Reject("invalid_type")
        rules["category_tokenized"] += 1
        return None, tokenize(raw), "category"
    if target == "category":
        raise Reject("invalid_type")
    try:
        value = float(raw)
        if not math.isfinite(value):
            raise ValueError
    except (ValueError, OverflowError):
        raise Reject("invalid_number") from None
    if unit.lower() in ("", "null"):
        raise Reject("missing_unit")
    if not target:
        raise Reject("unknown_unit")
    if code == HBA1C and unit.casefold() in ("percent", "pct"):
        unit = "%"
        rules["unit_alias"] += 1
    if code == HBA1C and unit.casefold() == "mmol/mol":
        # Published IFCC to NGSP master equation.
        value = 0.09148 * value + 2.152
        unit = "%"
        rules["unit_scaled"] += 1
    if unit != target and (
        unit.casefold() == target.casefold() or (target, unit) == ("U/L", "[iU]/L")
    ):
        unit = target
        rules["unit_alias"] += 1
    if target == "g/L" and unit == "g/dL":
        value *= 10
        if not math.isfinite(value):
            raise Reject("invalid_number")
        unit = target
        rules["unit_scaled"] += 1
    if target != unit:
        # An unindexed flow cannot be converted to a body-area indexed flow here.
        raise Reject("incompatible_unit")
    if code == HBA1C and not 0 <= value <= HBA1C_LIMIT:
        raise Reject("implausible_hba1c")
    return value, None, unit
