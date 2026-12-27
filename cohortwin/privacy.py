"""Conservative pairwise protection shared by HTTP clients of one process."""

from threading import Lock

from .research import MINIMUM, PARAMS, STUDY


class ReleaseHistory:
    """Reject small nested differences, not unrelated sets of similar size.

    Only in-memory pseudonyms are used. The lock covers comparison and insertion
    together so concurrent requests cannot both pass using stale history.
    """

    def __init__(self, limit=256):
        self._groups = set()
        self._limit = limit
        self._lock = Lock()

    def approve(self, people):
        candidate = frozenset(people)
        if len(candidate) < MINIMUM:
            return False
        with self._lock:
            if candidate in self._groups:
                return True
            if len(self._groups) >= self._limit:
                return False
            for past in self._groups:
                gap = abs(len(candidate) - len(past))
                if 0 < gap < MINIMUM and (past < candidate or candidate < past):
                    return False
            self._groups.add(candidate)
            return True

    @classmethod
    def from_dashboard(cls, db, study):
        """Protect all visible stages and bins, including ones shown before any POST."""
        history = cls()
        stages = [set() for _ in study["stages"]]
        bins = [set() for _ in study["bands"]]
        rows = db.execute(STUDY + """
            SELECT p.person, d.person IS NOT NULL, e.person IS NOT NULL, f.peak
            FROM patients p
            LEFT JOIN diagnosed d USING (person)
            LEFT JOIN eligible e USING (person)
            LEFT JOIN followup f USING (person)
        """, PARAMS)
        for person, diagnosed, eligible, peak in rows:
            stages[0].add(person)
            if diagnosed:
                stages[1].add(person)
            if eligible:
                stages[2].add(person)
            if peak is None:
                continue
            stages[3].add(person)
            if peak > study["threshold"]:
                stages[4].add(person)
            for group, (low, high, _) in zip(bins, study["bands"]):
                if (low is None or peak > low) and (high is None or peak <= high):
                    group.add(person)
                    break
        numbers = study["stages"] + [band[-1] for band in study["bands"]]
        for members, number in zip(stages + bins, numbers):
            if number is None:
                continue
            if len(members) != number or not history.approve(members):
                raise RuntimeError("dashboard_release_mismatch")
        return history
