"""No credentials, data download or remote requests needed for these tests."""

import json
import os
import secrets
import unittest
from unittest.mock import Mock, patch

from cohortwin.assistant import plan
from cohortwin.openai_planner import OpenAIPlanner
from cohortwin.query import InvalidQuery
from run import optional_planner


def ask(question, provider=None, use_ai=None):
    if use_ai is None:
        use_ai = provider is not None
    return plan({"question": question, "use_ai": use_ai}, provider)


def roles(**changes):
    return (
        dict(
            status="ready",
            age=None,
            op=None,
            threshold=None,
            later=False,
            window=None,
            repeat=None,
        )
        | changes
    )


def response(answer):
    return json.dumps(
        {
            "status": "completed",
            "output": [
                {"type": "reasoning"},
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": json.dumps(answer)}],
                },
            ],
        }
    ).encode()


class LocalInterpreter(unittest.TestCase):
    def test_study_from_scratch_and_modified_boundaries(self):
        full = "How many adults with type 2 diabetes started metformin and had a later HbA1c above 5.7%?"
        original = ask("Study")["query"]
        self.assertEqual(ask(full)["query"], original)
        self.assertEqual(ask("Study at least 5.7%")["query"]["lab"]["op"], "gte")
        self.assertEqual(ask("Study above 6%")["query"]["lab"]["value"], 6)
        self.assertEqual(ask("Study age 50+")["query"]["min_age"], 50)
        self.assertEqual(
            ask("Study within 1,825 days on at least two distinct days")["query"],
            {**original, "within_days": 1825, "min_lab_days": 2},
        )

    def test_new_question_inherits_nothing(self):
        self.assertEqual(
            ask("How many patients have type 2 diabetes?")["query"],
            {"diagnosis": "44054006"},
        )
        self.assertEqual(
            ask("Patients prescribed lisinopril")["query"], {"drug": "lisinopril"}
        )
        self.assertEqual(
            ask("HbA1c <= 6%")["query"],
            {"lab": {"code": "4548-4", "op": "lte", "value": 6}},
        )
        self.assertEqual(ask("HbA1c > 6% after metformin")["query"]["after_drug"], True)

    def test_ambiguous_or_impossible_has_no_query(self):
        for q in (
            "study at least 2 tests",
            "Study above 6% below 8%",
            "Study age 800",
            "Study within 1 day on 2 separate days",
            "Study within 1.5 days",
            "adults with type 2 diabetes",
            "Metformin after HbA1c",
            "Study without diabetes",
            "HbA1c before metformin",
            "study above 200%",
            "Study 6%",
        ):
            with self.subTest(q=q):
                self.assertNotIn("query", ask(q))

    def test_bad_or_identifying_input_never_reaches_provider(self):
        provider = Mock()
        for q in (
            "show patient names",
            "study 2001-01-02",
            "study user@example.invalid",
            "study 123456789",
            "study age 12 select count",
            "study N1",
            "a" * 301,
            "diagnosis 44054006",
            "<script>study</script>",
            "study metformin aspirin",
            "study " + secrets.token_hex(20),
            None,
            [],
            {},
        ):
            with self.subTest(q=q):
                self.assertEqual(ask(q, provider), {"issue": "vocabulary"})
        provider.interpret.assert_not_called()

    def test_explicit_opt_in_and_strict_body(self):
        provider = Mock()
        self.assertEqual(ask("Study", provider, False)["mode"], "local")
        for body in (
            {"question": "Study", "use_ai": True, "sql": "unused"},
            {"question": "study", "use_ai": 1},
            {},
            [],
        ):
            with self.assertRaises(InvalidQuery):
                plan(body, provider)
        with self.assertRaises(InvalidQuery):
            ask("Study", None, True)
        provider.interpret.assert_not_called()


class RemoteInterpreter(unittest.TestCase):
    def setUp(self):
        self.key = secrets.token_hex(20)
        self.provider = OpenAIPlanner(self.key)
        self.transport = patch("http.client.HTTPSConnection").start()
        self.addCleanup(patch.stopall)
        self.client = self.transport.return_value
        self.http = self.client.getresponse.return_value
        self.http.status = 200

    def test_only_symbols_cross_the_boundary(self):
        q = "How many adults with type 2 diabetes started metformin and had a later HbA1c above 5.7%?"
        self.http.read.return_value = response(
            roles(later=True, threshold="N1", op="gt")
        )
        result = ask(q, self.provider)
        self.assertEqual(result["mode"], "openai")
        self.assertEqual(result["query"], ask("Study")["query"])
        self.transport.assert_called_once_with("api.openai.com", timeout=12)
        method, endpoint, body, headers = self.client.request.call_args.args
        self.assertEqual((method, endpoint), ("POST", "/v1/responses"))
        self.assertEqual(headers["Authorization"], "Bearer " + self.key)
        payload = json.loads(body)
        self.assertEqual(
            payload["input"],
            "how many adults with DX started MED and had a later LAB above N1 percent",
        )
        self.assertEqual(payload["input"], result["sketch"])
        self.assertFalse(payload["store"])
        self.assertTrue(payload["text"]["format"]["strict"])
        self.assertNotIn("tools", payload)
        for raw in (
            self.key,
            "metformin",
            "44054006",
            "5.7",
            "4548-4",
            "hba1c",
            "sqlite",
        ):
            self.assertNotIn(raw, body.lower())
        self.assertNotIn(self.key, json.dumps(result))
        self.client.close.assert_called_once()

    def test_openai_resolves_word_order_outside_the_local_grammar(self):
        q = "In the original study, how many still qualify if we require at least two separate test days within the first 1,825 days?"
        self.assertNotIn("query", ask(q))
        self.http.read.return_value = response(
            roles(repeat="N1", window="N2", later=True)
        )
        self.assertEqual(
            ask(q, self.provider)["query"],
            ask("Study within 1825 days on 2 distinct days")["query"],
        )

    def test_cannot_invent_sql_numbers_or_operators(self):
        for forged in (
            None,
            "SELECT",
            roles(status="clarify"),
            roles(op="gt", threshold=6),
            roles(threshold="N1", op="gte"),
            roles(op="gt", threshold="N2"),
            roles(op="gt", threshold="N1", sql="SELECT"),
            roles(op="gt", threshold="N1", age="N1"),
            roles(later="false"),
            roles(threshold=["N1"], op="gt"),
            roles(threshold="N1", op="gt", count=30),
        ):
            with self.subTest(forged=forged):
                self.http.read.return_value = response(forged)
                result = ask("Study above 6%", self.provider)
                self.assertNotIn("query", result)
                self.assertEqual(result["issue"], "review")

    def test_conflicting_roles_vetoed_on_free_phrasing(self):
        self.http.read.return_value = response(
            roles(repeat="N2", window="N1", later=True)
        )
        q = "In the study require 8 distinct days within 2 days"
        self.assertEqual(ask(q, self.provider)["issue"], "review")
        self.http.read.return_value = response(
            roles(threshold="N1", op="lt", later=True)
        )
        self.assertEqual(
            ask("How many in our study had HbA1c above 6%?", self.provider)["issue"],
            "review",
        )

    def test_refusal_malformed_or_timeout_uses_labelled_fallback(self):
        for data in (
            b"broken",
            b"{}",
            b"x" * 65537,
            b'{"status":"incomplete"}',
            b'{"status":"completed","output":[{"type":"message","content":[{"type":"refusal"}]}]}',
        ):
            self.http.read.return_value = data
            result = ask("Study above 6%", self.provider)
            self.assertEqual(result["mode"], "fallback")
            self.assertEqual(result["query"], ask("Study above 6%")["query"])
        self.client.request.side_effect = TimeoutError(self.key)
        result = ask("Study within 365 days", self.provider)
        self.assertEqual(result["mode"], "fallback")
        self.assertNotIn(self.key, json.dumps(result))

    def test_no_redirect_or_retry_after_budget_exhausted(self):
        provider = OpenAIPlanner(self.key, budget=1)
        self.http.status = 307
        for _ in range(2):
            self.assertEqual(ask("Study", provider)["mode"], "fallback")
        self.client.request.assert_called_once()
        self.http.read.assert_not_called()

    def test_explicit_account_listing_is_filtered_cached_and_does_not_send_questions(
        self,
    ):
        self.http.read.return_value = json.dumps(
            {
                "data": [
                    {"id": "gpt-6-luna"},
                    {"id": "gpt-4.1-mini"},
                    {"id": "gpt-image-1"},
                    {"id": "other", "owned_by": self.key},
                    {"id": "untrusted/<tag>"},
                ]
            }
        ).encode()
        info = self.provider.list_models()
        self.assertEqual(info["models"], ("gpt-6-luna", "gpt-4.1-mini"))
        self.assertEqual(self.provider.list_models(), info)
        self.client.request.assert_called_once()
        self.assertEqual(self.client.request.call_args.args, ("GET", "/v1/models"))
        self.assertNotIn(self.key, json.dumps(info))
        body = {"question": "Study", "use_ai": True, "model": "gpt-4.1-mini"}
        self.http.read.return_value = response(roles(later=True))
        self.assertEqual(plan(body, self.provider)["model"], body["model"])
        self.assertEqual(
            json.loads(self.client.request.call_args.args[2])["model"], body["model"]
        )

    def test_model_choice_is_per_request_and_rejects_unlisted_ids(self):
        body = {"question": "Study", "use_ai": True}
        for extra in (
            {"model": "unknown"},
            {"model": []},
            {"model": None},
            {"model": "gpt-6-luna", "use_ai": False},
        ):
            with self.assertRaises(InvalidQuery):
                plan(body | extra, self.provider)
        self.client.request.assert_not_called()
        self.http.read.return_value = response(roles(later=True))
        self.assertEqual(
            plan(body | {"model": "gpt-6.2-sol"}, self.provider)["model"], "gpt-6.2-sol"
        )
        self.assertEqual(plan(body, self.provider)["model"], "gpt-6-luna")

    def test_unavailable_model_is_never_silently_substituted(self):
        self.http.status = 403
        body = {"question": "Study", "use_ai": True, "model": "gpt-6.3-astra"}
        result = plan(body, self.provider)
        self.assertEqual((result["mode"], result["reason"]), ("fallback", "access"))
        self.assertNotIn("model", result)
        self.client.request.assert_called_once()
        self.assertEqual(self.provider.list_models(), {"issue": "access"})
        self.http.read.assert_not_called()

    def test_hidden_key_is_optional_and_never_a_command_line_argument(self):
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("sys.stdin.isatty", return_value=True),
        ):
            with patch("getpass.getpass", return_value="") as hidden:
                self.assertIsNone(optional_planner(False))
                hidden.assert_not_called()
                self.assertIsNone(optional_planner(True))
                hidden.assert_called_once()
            with (
                patch("sys.stdin.isatty", return_value=False),
                self.assertRaises(SystemExit),
            ):
                optional_planner(True)
