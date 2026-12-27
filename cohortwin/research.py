"""Two implementations: sets on original calendar days, relational predicates on shifted days."""

MINIMUM = 10
DIAGNOSIS = "44054006"
LAB = "4548-4"
DRUG = "metformin"
CUTOFF = 5.7
ADULT = 18


def release(n):
    return n if n >= MINIMUM else None


def public_stages(counts):
    """Withhold nested totals whose subtraction would expose a small group.

    Prefer the study result and its denominator over upstream totals. Every
    retained count must be safe against every later visible count, even if
    several consecutive steps have been suppressed.
    """
    visible = []
    for number in reversed(counts):
        safe = number is not None and number >= MINIMUM and all(
            prior is None or number == prior or number - prior >= MINIMUM
            for prior in visible
        )
        visible.append(number if safe else None)
    return list(reversed(visible))


class CalendarCheck:
    """Transient, pre-shift reference. Only the latest elevated test is needed."""

    def __init__(self):
        self.diabetes = set()
        self.first = {}
        self.last_high = {}

    def observe(self, source, person, code, day, payload):
        if source == "conditions" and code == DIAGNOSIS:
            self.diabetes.add(person)
        elif source == "medications" and DRUG in payload.split("+"):
            self.first[person] = min(day, self.first.get(person, day))
        elif source == "observations" and code == LAB and payload > CUTOFF:
            self.last_high[person] = max(day, self.last_high.get(person, day))

    def members(self, births):
        result = set()
        for person in self.diabetes & self.first.keys() & self.last_high.keys():
            start = self.first[person]
            born = births[person]
            # Compare the birthday tuple, independently of the stored age.
            legal = (born.year + ADULT, born.month, born.day)
            if (start.year, start.month, start.day) >= legal and self.last_high[
                person
            ] > start:
                result.add(person)
        return result


STUDY = """
WITH diagnosed AS (SELECT DISTINCT person FROM conditions WHERE code=:dx),
first_rx AS (
    SELECT person, MIN(start) AS anchor, MIN(age_at_start) AS start_age
    FROM medications WHERE instr('+'||generic||'+', '+'||:drug||'+') > 0 GROUP BY person
),
eligible AS (
    SELECT person, anchor FROM diagnosed JOIN first_rx USING(person) WHERE start_age >= :adult
),
followup AS (
    SELECT e.person, MAX(o.value) AS peak FROM eligible e
    JOIN observations o ON e.person=o.person AND o.day>e.anchor
    WHERE o.code=:lab AND o.unit='%' GROUP BY e.person
)
"""
PARAMS = {"dx": DIAGNOSIS, "drug": DRUG, "lab": LAB, "adult": ADULT, "cut": CUTOFF}


def bands(peaks):
    """Merge adjacent bins independently on either side of the study cut.
    If a side itself is unsafe, release no distribution at all.
    """
    result = []
    for span in [
        [None, 2.4, 2.8, 3, 3.5, 4, 4.8, 5, 5.2, 5.4, CUTOFF],
        [CUTOFF, 6, 6.1, 6.5, 7, 8, 9, None],
    ]:
        group = []
        left = span[0]
        count = 0
        for lo, hi in zip(span, span[1:]):
            count += sum(
                (lo is None or x > lo) and (hi is None or x <= hi) for x in peaks
            )
            if count >= MINIMUM:
                group.append([left, hi, count])
                left, count = hi, 0
        if not group:
            return []
        group[-1][1] = span[-1]
        group[-1][2] += count
        result.extend(group)
    return result


def study(db, reference):
    peaks = dict(db.execute(STUDY + "SELECT person, peak FROM followup", PARAMS))
    matched = {
        p
        for (p,) in db.execute(
            STUDY + "SELECT person FROM followup WHERE peak>:cut", PARAMS
        )
    }
    if matched != reference:
        raise RuntimeError("membership_mismatch")
    counts = db.execute(
        STUDY
        + """
        SELECT (SELECT COUNT(*) FROM patients), (SELECT COUNT(*) FROM diagnosed),
               (SELECT COUNT(*) FROM eligible), (SELECT COUNT(*) FROM followup)
    """,
        PARAMS,
    ).fetchone()
    stages = public_stages([*counts, len(matched)])
    return {
        "stages": stages,
        "count": release(len(matched)),
        "verified": True,
        "bands": bands(list(peaks.values())) if stages[-2] is not None else [],
        "threshold": CUTOFF,
    }
