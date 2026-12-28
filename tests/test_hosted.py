"""Offline hosted-workspace regressions. No real profiles or API calls."""

import json
import secrets
import unittest
from unittest.mock import patch

from cohortwin.accounts import Accounts, COOKIE, LIFETIME, cookie, digest
from cohortwin.public_release import index_release, lookup, signature
from cohortwin.query import InvalidQuery


class MemoryStore:
    def __init__(self):
        self.records = {}

    def exists(self, path):
        return path in self.records

    def read(self, path):
        return self.records.get(path)

    def create(self, path, data):
        if self.exists(path):
            raise RuntimeError("duplicate")
        self.records[path] = data

    def delete(self, path):
        self.records.pop(path, None)


class AccessTests(unittest.TestCase):
    def setUp(self):
        code = secrets.token_urlsafe(24)
        self.store = MemoryStore()
        self.auth = Accounts(json.dumps({"visitor": digest(code)}), self.store)
        self.login = {"username": "visitor", "password": secrets.token_urlsafe(24)}
        self.body = dict(self.login, code=code, name="Study reviewer")

    def test_invitation_required_and_bound_to_username(self):
        for change in (
            dict(code=""),
            dict(username="different"),
            dict(name=" "),
            dict(password=""),
            dict(extra="field"),
            dict(name=[]),
        ):
            self.assertIsNone(self.auth.authenticate(self.body | change, True))
        self.assertFalse(self.store.records)

    def test_one_time_redemption_and_no_plaintext(self):
        token = self.auth.authenticate(self.body, True)
        self.assertTrue(token)
        self.assertIsNone(self.auth.authenticate(self.body, True))
        self.assertEqual(
            self.auth.profile(token), {"username": "visitor", "name": "Study reviewer"}
        )
        for secret in (token, self.body["code"], self.body["password"]):
            self.assertNotIn(secret, json.dumps(self.store.records))

    def test_login_rotation_logout_and_forged_cookie(self):
        token = self.auth.authenticate(self.body, True)
        header = f"{COOKIE}={token}"
        self.assertEqual(self.auth.session(header), token)
        for setting in ("Secure", "HttpOnly", "Path=/", "SameSite=Lax"):
            self.assertIn(setting, cookie(token))
        self.assertIsNone(self.auth.session(header + "a"))
        self.auth.logout(token)
        self.assertIsNone(self.auth.session(header))
        self.assertIsNone(
            self.auth.authenticate(
                dict(self.login, password=secrets.token_hex(14)), False
            )
        )
        second = self.auth.authenticate(self.login, False)
        self.assertTrue(second)
        self.assertNotEqual(second, token)

    def test_expiry_and_invite_revocation_invalidate_active_session(self):
        token = self.auth.authenticate(self.body, True)
        header = f"{COOKIE}={token}"
        with patch(
            "cohortwin.accounts.time.time",
            return_value=int(token.split(".")[1]) + LIFETIME,
        ):
            self.assertIsNone(self.auth.session(header))
        other = Accounts(
            json.dumps({"visitor": digest(secrets.token_hex(18))}), self.store
        )
        self.assertIsNone(other.session(header))


class PublicReleaseTests(unittest.TestCase):
    def setUp(self):
        self.q = {"lab": {"code": "4548-4", "op": "gt", "value": 6}}
        self.index = index_release(
            {
                "entries": [
                    {"query": self.q, "count": 12},
                    {"query": {"drug": "metformin"}, "count": None},
                ]
            }
        )

    def test_distinct_release_states(self):
        self.assertEqual(lookup(self.index, self.q), (200, {"count": 12}))
        self.assertEqual(
            lookup(self.index, {"drug": "metformin"}), (403, {"withheld": True})
        )
        self.assertEqual(
            lookup(self.index, {"drug": "aspirin"}), (422, {"unpublished": True})
        )
        with self.assertRaises(InvalidQuery):
            lookup(self.index, dict(self.q, person="unknown"))

    def test_no_operator_or_timing_collisions(self):
        self.assertEqual(signature(self.q), signature(dict(self.q, min_lab_days=1)))
        self.assertNotEqual(
            signature(self.q), signature({"lab": dict(self.q["lab"], op="gte")})
        )
        other = dict(self.q, drug="metformin")
        self.assertNotEqual(signature(other), signature(dict(other, after_drug=True)))

    def test_invalid_release_refused(self):
        for number in (0, 1, 9, False, 12.5):
            with self.assertRaises(ValueError):
                index_release({"entries": [{"query": self.q, "count": number}]})
