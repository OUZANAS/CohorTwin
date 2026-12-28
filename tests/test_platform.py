"""Regressions generated in temporary folders from the four-file schema."""

import json
import secrets
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date
from http.client import HTTPConnection
from pathlib import Path

from cohortwin.challenges import probe, write_batch
from cohortwin.pipeline import InputError, build, ingest, locate
from cohortwin.privacy import ReleaseHistory
from cohortwin.query import InvalidQuery, count
from cohortwin.research import bands, public_stages, study
from cohortwin.rules import Reject, age, calendar, generic
from cohortwin.server import create_server, summary

STUDY = {
    "drug": "metformin",
    "diagnosis": "44054006",
    "min_age": 18,
    "after_drug": True,
    "lab": {"code": "4548-4", "op": "gt", "value": 5.7},
}


def population(n):
    rows = {
        name: [] for name in ("patients", "conditions", "medications", "observations")
    }
    for _ in range(n):
        person = secrets.token_hex(10)
        rows["patients"].append([person, "2000-03-01"])
        rows["conditions"].append([person, "44054006", "2020-01-01"])
        for when in ("2021-01-01", "2018-03-01T23:58:00-06:00"):
            rows["medications"].append([person, "860975", when, "metFORMIN 500 mg"])
        rows["observations"].append(
            [person, "4548-4", "2018-03-02T00:01:00+05:00", "6.1", "%", "numeric"]
        )
    return rows


class Platform(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.home = self.root / "private"

    def load(self, rows):
        write_batch(self.root, rows)
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        return db, ingest(self.root, db, secrets.token_bytes(32))

    def test_first_day_age_and_strict_threshold(self):
        rows = population(13)
        rows["patients"][0][1] = "2000-03-02"  # too young at first, adult at second
        rows["observations"][1][2] = "2018-03-01T23:59:59Z"  # same day
        rows["observations"][2][3] = "5.70"
        rows["observations"].append(rows["observations"][3].copy())
        db, report = self.load(rows)
        self.assertEqual(report["research"]["stages"], [None, None, None, None, 10])
        self.assertEqual(summary(db)["files"], {})
        self.assertEqual(count(db, STUDY), {"count": 10})
        self.assertEqual(count(db, {**STUDY, "after_drug": False}), {"count": 11})

    def test_dates_and_leap_day(self):
        self.assertEqual(calendar("2020-02-29T23:00:00-08:00"), date(2020, 2, 29))
        self.assertEqual(age(date(2004, 2, 29), date(2022, 2, 28)), 17)
        self.assertEqual(age(date(2004, 2, 29), date(2022, 3, 1)), 18)
        for invalid in ("2021-02-29", "2020-01-02T90:00:00", "2020-01-01garbage", ""):
            with self.assertRaises(Reject):
                calendar(invalid)

    def test_generic_and_combination(self):
        self.assertEqual(generic("860975", ""), "metformin")
        self.assertEqual(generic("123", "Glucophage 500 MG"), "metformin")
        self.assertEqual(
            generic("124", "Metformin / canagliflozin"), "metformin+canagliflozin"
        )
        # Unknown ingredients keep the row under its code and store no free text.
        self.assertEqual(generic("123", "notmetformin"), "rxnorm:123")
        self.assertEqual(
            generic("125", "Metformin 500 MG / Newdrug 5 MG"), "metformin+rxnorm:125"
        )

    def test_count_modes_and_limits(self):
        db, _ = self.load(population(10))
        for q in [
            {"drug": "metformin"},
            {"drug": "860975"},
            {"diagnosis": "44054006"},
            {"lab": STUDY["lab"]},
            STUDY,
        ]:
            self.assertEqual(count(db, q), {"count": 10})
        for n in [0, 1, 9]:
            db, _ = self.load(population(n))
            self.assertEqual(count(db, STUDY), {"withheld": True})
            self.assertFalse(summary(db)["files"])

    def test_validation(self):
        db, _ = self.load(population(1))
        for q in [
            {},
            {"patient": "id"},
            {"drug": "' SELECT"},
            {"min_age": 1},
            {"drug": "metformin", "min_age": True},
            {"lab": None},
            {"diagnosis": []},
            {"lab": {**STUDY["lab"], "value": float("nan")}},
            {"lab": {**STUDY["lab"], "op": "other"}},
        ]:
            with self.assertRaises(InvalidQuery):
                count(db, q)

    def test_unit_normalization_and_removal_balance(self):
        rows = population(1)
        person = rows["patients"][0][0]
        for code, value, unit in [
            ("10834-0", "1.2", "g/dL"),
            ("6768-6", "4", "[iU]/L"),
            ("33914-3", "20", "mL/min"),
            ("4548-4", "6", ""),
        ]:
            rows["observations"].append(
                [person, code, "2018-04-01", value, unit, "numeric"]
            )
        db, report = self.load(rows)
        self.assertEqual(
            db.execute(
                "SELECT value, unit FROM observations WHERE code='10834-0'"
            ).fetchone(),
            (12, "g/L"),
        )
        self.assertEqual(
            db.execute("SELECT unit FROM observations WHERE code='6768-6'").fetchone()[
                0
            ],
            "U/L",
        )
        info = report["files"]["observations"]
        self.assertEqual(info["read"], info["kept"] + sum(info["removed"].values()))
        self.assertEqual(
            dict(db.execute("SELECT ordinal, reason FROM removals")),
            {4: "incompatible_unit", 5: "missing_unit"},
        )

    def test_shift_preserves_intervals_and_identity(self):
        rows = population(1)
        write_batch(self.root, rows)
        for name, extra, dates in [
            ("patients", "DEATHDATE", ["2024-04-16"]),
            ("conditions", "STOP", ["2021-01-01"]),
            ("medications", "STOP", ["2020-01-01", "2019-03-01"]),
        ]:
            f = self.root / (name + ".csv")
            f.write_text(
                "\n".join(
                    a + "," + b
                    for a, b in zip(f.read_text().splitlines(), [extra] + dates)
                )
                + "\n"
            )

        def snapshot():
            build(self.root, self.home)
            with closing(sqlite3.connect(self.home / "research.sqlite")) as db:
                return db.execute("""SELECT p.person,birth,death,c.start,c.stop,m.start,m.stop,o.day
                    FROM patients p JOIN conditions c USING(person) JOIN medications m USING(person)
                    JOIN observations o USING(person) ORDER BY m.start""").fetchall()

        first = snapshot()
        self.assertEqual(first, snapshot())
        self.assertIsNone(first[1][6])
        days = [
            "2000-03-01",
            "2024-04-16",
            "2020-01-01",
            "2021-01-01",
            "2018-03-01",
            "2019-03-01",
            "2018-03-02",
        ]
        shifts = {(calendar(a) - calendar(b)).days for a, b in zip(first[0][1:], days)}
        self.assertEqual(len(shifts), 1)
        self.assertTrue(1 <= abs(shifts.pop()) <= 180)
        (self.home / "linkage.key").write_bytes(secrets.token_bytes(32))
        self.assertNotEqual(first[0][0], snapshot()[0][0])

    def test_no_free_text_or_raw_identity(self):
        rows = population(1)
        raw = rows["patients"][0][0]
        rows["observations"].append(
            [raw, "72166-2", "2019-04-01", "private label", "", "text"]
        )
        db, report = self.load(rows)
        dump = "\n".join(db.iterdump())
        for marker in (raw, "private label", "metFORMIN 500 mg"):
            self.assertNotIn(marker, dump)
            self.assertNotIn(marker, json.dumps(report))

    def test_rollback(self):
        write_batch(self.root, population(10))
        build(self.root, self.home)
        before = (self.home / "research.sqlite").read_bytes()
        (self.root / "observations.csv").write_text("wrong,header\n")
        with self.assertRaises(ValueError):
            build(self.root, self.home)
        self.assertEqual(before, (self.home / "research.sqlite").read_bytes())

    def test_equal_counts_different_people_fail(self):
        db, _ = self.load(population(10))
        with self.assertRaises(RuntimeError):
            study(db, {secrets.token_bytes(16) for _ in range(10)})

    def test_grouping(self):
        self.assertEqual(bands([4] * 9 + [6] * 15), [])
        grouped = bands([2] * 3 + [4] * 8 + [5.7] * 15 + [6] * 10 + [6.1] * 3)
        self.assertEqual(sum(n for _, _, n in grouped), 39)
        self.assertTrue(all(n >= 10 for _, _, n in grouped))

    def test_negative_controls(self):
        results = probe()
        self.assertEqual(len(results), 12)
        self.assertTrue(all(r["passed"] for r in results))

    def test_distinct_days_and_inclusive_end(self):
        rows = population(12)
        for i, patient in enumerate(rows["patients"]):
            # First measurement is on day 1. Same-day repeats and day 31
            # should both fail a two-day requirement in a 30-day window.
            day = "2018-03-02" if i == 0 else "2018-04-01" if i == 1 else "2018-03-31"
            rows["observations"].append([patient[0], "4548-4", day, "7", "%", "numeric"])
        db, _ = self.load(rows)
        q = dict(STUDY, within_days=30, min_lab_days=2)
        self.assertEqual(count(db, q), {"count": 10})
        self.assertEqual(count(db, dict(q, within_days=31)), {"count": 11})
        self.assertEqual(count(db, dict(q, within_days=29)), {"withheld": True})
        self.assertEqual(count(db, STUDY), {"count": 12})

    def test_window_input_validation(self):
        db, _ = self.load(population(1))
        for bad in [
            dict(STUDY, within_days=0),
            dict(STUDY, within_days=1, min_lab_days=2),
            dict(STUDY, within_days=10, after_drug=False),
            dict(STUDY, min_lab_days=True),
            dict(STUDY, min_lab_days=1.2),
            {"drug": "metformin", "min_lab_days": 2},
        ]:
            with self.assertRaises(InvalidQuery):
                count(db, bad)

    def test_complementary_suppression(self):
        self.assertEqual(public_stages([60, 49, 41, 40, 18]), [60, None, None, 40, 18])
        self.assertEqual(public_stages([50, 40, 40, 10, 9]), [50, 40, 40, 10, None])
        history = ReleaseHistory(limit=2)
        self.assertTrue(history.approve(range(30)))
        self.assertFalse(history.approve(range(29)))
        self.assertFalse(history.approve(range(31)))
        self.assertTrue(history.approve(range(40, 69)))  # non-nested
        self.assertTrue(history.approve(range(30)))  # repeated query
        self.assertFalse(history.approve(range(100, 150)))  # full ledger

    def test_concurrent_disclosure_control(self):
        history = ReleaseHistory()
        with ThreadPoolExecutor(max_workers=2) as pool:
            answers = list(pool.map(history.approve, [range(20), range(19)]))
        self.assertEqual(sum(answers), 1)

    def test_dashboard_seeds_api_history(self):
        rows = population(30)
        for lab in rows["observations"][:10]:
            lab[3] = "5.5"
        rows["observations"][10][3] = "5.8"
        db, _ = self.load(rows)
        history = ReleaseHistory.from_dashboard(db, summary(db)["research"])
        self.assertEqual(count(db, STUDY, history=history), {"count": 20})
        narrower = dict(STUDY, lab=dict(STUDY["lab"], value=6))
        self.assertEqual(count(db, narrower, history=history), {"withheld": True})

    def test_rejected_drug_with_reversed_stop_does_not_count_as_repair(self):
        rows = population(1)
        rows["medications"].append([rows["patients"][0][0], "1", "2999-01-02", "unmapped"])
        write_batch(self.root, rows)
        path = self.root / "medications.csv"
        path.write_text("\n".join(s + "," + v for s, v in zip(
            path.read_text().splitlines(), ["STOP", "", "", "2999-01-01"]
        )) + "\n")
        with closing(sqlite3.connect(":memory:")) as db:
            info = ingest(self.root, db, secrets.token_bytes(32))["files"]["medications"]
        self.assertEqual(info["removed"], {"future_date": 1})
        self.assertNotIn("reversed_stop_cleared", info["rules"])

    def test_impossible_timelines_cannot_change_the_study(self):
        rows = population(12)
        person = rows["patients"][0][0]
        # A start before birth would otherwise make this adult look underage.
        rows["medications"].append([person, "860975", "1950-01-01", "Metformin"])
        rows["observations"].append([person, "4548-4", "2999-01-01", "9", "%", "numeric"])
        db, report = self.load(rows)
        self.assertEqual(report["files"]["medications"]["removed"], {"before_birth": 1})
        self.assertEqual(report["files"]["observations"]["removed"], {"future_date": 1})
        self.assertEqual(count(db, STUDY), {"count": 12})

    def test_hba1c_unit_conversion_and_limit(self):
        rows = population(1)
        person = rows["patients"][0][0]
        for value, unit in (("48", "mmol/mol"), ("48", "%"), ("48", "mg/dL")):
            rows["observations"].append(
                [person, "4548-4", "2019-01-01", value, unit, "numeric"]
            )
        db, report = self.load(rows)
        values = [v for (v,) in db.execute("SELECT value FROM observations ORDER BY value")]
        self.assertEqual(values[0], 6.1)
        self.assertAlmostEqual(values[1], 6.54, places=2)
        self.assertEqual(
            report["files"]["observations"]["removed"],
            {"implausible_hba1c": 1, "incompatible_unit": 1},
        )

    def test_new_lab_uses_majority_unit_not_first(self):
        rows = population(1)
        person = rows["patients"][0][0]
        for i, unit in enumerate(["mg/L", "umol/L", "umol/L", "a private note"]):
            rows["observations"].append(
                [person, "99999-1", f"2019-01-0{i + 1}", "5", unit, "numeric"]
            )
        db, report = self.load(rows)
        self.assertEqual(
            db.execute("SELECT DISTINCT unit FROM observations WHERE code='99999-1'").fetchall(),
            [("umol/L",)],
        )
        self.assertEqual(
            report["files"]["observations"]["removed"], {"incompatible_unit": 2}
        )

    def test_folder_errors_are_readable_and_parent_is_accepted(self):
        with self.assertRaisesRegex(InputError, "patients.csv"):
            locate(self.root)
        inner = self.root / "coherent-clinical-data-csv"
        inner.mkdir()
        write_batch(inner, population(1))
        self.assertEqual(locate(self.root), inner)

    def test_http(self):
        write_batch(self.root, population(10))
        build(self.root, self.home)
        server = create_server(self.home / "research.sqlite", 0)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        with self.assertRaises(OSError):
            with create_server(self.home / "research.sqlite", server.server_port):
                pass

        def send(payload, route="/api/count", **headers):
            with closing(
                HTTPConnection("127.0.0.1", server.server_port, timeout=4)
            ) as client:
                client.request(
                    "POST",
                    route,
                    payload,
                    {"Content-Type": "application/json", **headers},
                )
                result = client.getresponse()
                return result.status, json.loads(result.read())

        self.assertEqual(send(json.dumps(STUDY)), (200, {"count": 10}))
        request = json.dumps({"question": "above 5.7%", "use_ai": False})
        status, draft = send(request, "/api/study-plan")
        self.assertEqual(status, 200)
        self.assertNotIn("count", draft)
        status, info = send(json.dumps(draft["query"]), "/api/study-compare")
        self.assertEqual(status, 200)
        self.assertEqual(info["current"]["count"], 10)
        self.assertEqual(info["subset"]["excluded"], 0)
        self.assertEqual(send('{"patient":"test"}', "/api/study-compare")[0], 400)

        preview = json.dumps({"question": "Study", "use_ai": False})
        status, rules = send(preview, "/api/plan")
        self.assertEqual(status, 200)
        self.assertEqual(rules["query"], STUDY)
        self.assertNotIn("count", rules)
        self.assertEqual(send(preview, "/api/plan", Origin="https://example.org")[0], 403)
        self.assertEqual(send(preview.replace("false", "true"), "/api/plan")[0], 400)
        self.assertEqual(send('{"question":"Study","use_ai":true,"use_ai":false}', "/api/plan")[0], 400)
        self.assertEqual(send('{"diagnosis":"999"}'), (403, {"withheld": True}))
        self.assertEqual(
            send('{"patient":"sensitive"}'), (400, {"error": "invalid_query"})
        )
        self.assertEqual(send('{"drug":"a","drug":"b"}')[0], 400)
        self.assertEqual(send("{}", Origin="https://example.org")[0], 403)
        self.assertEqual(send("{}", "/research.sqlite")[0], 404)
        self.assertEqual(len(send("{}", "/api/probe")[1]), 12)
