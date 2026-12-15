import io
import json
import subprocess
import sys
import tempfile
import time
from datetime import datetime
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from test_support import IsolatedDataTestCase

import tools.rblxvalue_daily as daily
from rblxvalue_guard import RblxValueAdRenewalRequired, RblxValueBudgetExceeded, RblxValueKeyBlocked, reserve_request
from tools.rblxvalue_daily import RBLXValueClient, candidate_matches, build_snapshot, normalize_name, parse_number, EXACT_IDENTITY_ALIASES, write_ad_renewal_marker

class RBLXValueDailyTests(IsolatedDataTestCase):
    def identity(self, name="Bat", slug="bat", rarity="godly", kind="knife", chroma=False):
        return {"robase_slug":slug,"robase_name":name,"bloxswaps_slug":slug,"bloxswaps_rarity":rarity,"bloxswaps_type":kind,"bloxswaps_chroma":chroma}
    def source(self, name="Bat", slug="bat", category="godly", kind="Knife", **extra):
        return {"name":name,"slug":slug,"category":category,"type":kind,"value":155,"value_source_a":150,"value_source_b":160,"stability":"Stable","demand":5,"rarity":4,"range":"150-165","last_updated":"2026-11-25 05:00:00",**extra}
    def test_fetch_dataset_uses_canonical_response_fixtures_and_detects_schema_drift(self):
        fixture_dir = Path(__file__).parent / "fixtures"
        meta = json.loads((fixture_dir / "rblxvalue_meta_response.json").read_text(encoding="utf-8"))
        sample = json.loads((fixture_dir / "rblxvalue_item_response.json").read_text(encoding="utf-8"))
        items = [
            {**sample, "name": f"Weapon {index}", "slug": f"weapon-{index}"}
            for index in range(214)
        ]
        client = RBLXValueClient("fixture-key")
        with patch.object(daily, "PAGE_SIZE", 214), patch.object(
            client, "_get_json", side_effect=[meta, {"items": items}]
        ):
            fetched, metadata = client.fetch_dataset()
        self.assertEqual(len(fetched), 214)
        self.assertEqual(metadata["total_items"], 214)

        for field in ("value_source_b", "stability"):
            changed = [dict(item) for item in items]
            for item in changed:
                item.pop(field, None)
            with self.subTest(field=field), patch.object(
                daily, "PAGE_SIZE", 214
            ), patch.object(client, "_get_json", side_effect=[meta, {"items": changed}]):
                with self.assertRaisesRegex(daily.RblxValueSchemaError, field):
                    client.fetch_dataset()

        changed = [dict(item) for item in items]
        changed[0].pop("category")
        with patch.object(daily, "PAGE_SIZE", 214), patch.object(
            client, "_get_json", side_effect=[meta, {"items": changed}]
        ):
            with self.assertRaisesRegex(daily.RblxValueSchemaError, "category"):
                client.fetch_dataset()

    def test_fetch_dataset_stops_before_pagination_when_remaining_budget_cannot_finish(self):
        with tempfile.TemporaryDirectory() as directory:
            budget = Path(directory) / "rblxvalue_request_budget.json"
            blocked = Path(directory) / "api_key_blocked.json"
            now = time.time()
            with (
                patch.object(daily.rblxvalue_guard, "BUDGET_FILE", budget),
                patch.object(daily.rblxvalue_guard, "BLOCK_FILE", blocked),
                patch.object(daily.rblxvalue_guard, "DAILY_REQUEST_LIMIT", 30),
            ):
                for _ in range(24):
                    reserve_request(
                        now=now - 30,
                        key="rbx_test_key",
                        budget_path=budget,
                        block_path=blocked,
                        workflow="prior collector run",
                    )
                client = RBLXValueClient("rbx_test_key", sleep=lambda _seconds: None)
                calls = []

                def fake_get_json(path, params=None):
                    calls.append((path, params))
                    if path != "/meta":
                        raise AssertionError("pagination must not start without full capacity")
                    reserve_request(
                        key="rbx_test_key",
                        budget_path=budget,
                        block_path=blocked,
                        workflow="RBLXValue Daily Weapon History",
                    )
                    return {"meta": {"last_updated": "today", "totals": {"items": 1091}}}

                with patch.object(client, "_get_json", side_effect=fake_get_json):
                    with self.assertRaises(RblxValueBudgetExceeded):
                        client.fetch_dataset()

            self.assertEqual(calls, [("/meta", None)])
            ledger = json.loads(budget.read_text(encoding="utf-8"))
            self.assertEqual(len(ledger["request_timestamps_epoch"]), 25)

    def test_fetch_dataset_skips_item_pages_but_budgets_the_metadata_request(self):
        class Response:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self, _limit):
                return b'{"last_updated":"2026-12-15 12:02:00","totals":{"items":1091,"sets":48}}'

        with tempfile.TemporaryDirectory() as directory:
            budget = Path(directory) / "rblxvalue_request_budget.json"
            blocked = Path(directory) / "api_key_blocked.json"
            client = RBLXValueClient("rbx_test_key", sleep=lambda _seconds: None)
            with (
                patch.object(daily.rblxvalue_guard, "BUDGET_FILE", budget),
                patch.object(daily.rblxvalue_guard, "BLOCK_FILE", blocked),
                patch.object(daily.API_OPENER, "open", return_value=Response()) as request,
            ):
                items, meta = client.fetch_dataset(
                    previous_last_updated="2026-12-15 12:02:00",
                    previous_total_items=1091,
                )
            self.assertIsNone(items)
            self.assertTrue(meta["unchanged"])
            self.assertEqual(meta["total_items"], 1091)
            request.assert_called_once()
            self.assertTrue(request.call_args.args[0].full_url.endswith("/meta"))
            ledger = json.loads(budget.read_text(encoding="utf-8"))
            self.assertEqual(len(ledger["request_timestamps_epoch"]), 1)
            self.assertEqual(
                ledger["request_counts_by_workflow"],
                {"RBLXValue Daily Weapon History": 1},
            )

    def test_fetch_dataset_does_not_skip_when_source_item_count_changes(self):
        client = RBLXValueClient("rbx_test_key", sleep=lambda _seconds: None)
        metadata = {
            "last_updated": "2026-12-15 12:02:00",
            "totals": {"items": 214, "sets": 48},
        }
        items = [
            {"name": f"Weapon {index}", "slug": f"weapon-{index}", "category": "godly", "type": "knife"}
            for index in range(214)
        ]
        with patch.object(daily, "PAGE_SIZE", 214), patch.object(
            client, "_get_json", side_effect=[metadata, {"items": items}]
        ) as request, patch.object(daily.rblxvalue_guard, "ensure_request_capacity"):
            fetched, meta = client.fetch_dataset(
                previous_last_updated="2026-12-15 12:02:00",
                previous_total_items=213,
            )
        self.assertEqual(len(fetched), 214)
        self.assertFalse(meta.get("unchanged", False))
        self.assertEqual(request.call_count, 2)
        self.assertEqual(request.call_args_list[1].args[0], "/items")

    def test_corrupt_previous_snapshot_fails_closed_before_source_request(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            identity_path = root / "identities.json"
            previous_path = root / "previous.json"
            identity_path.write_text(json.dumps({"bat": self.identity()}), encoding="utf-8")
            previous_path.write_text(
                json.dumps({
                    "source": "RBLXValue official API v2",
                    "expected_weapons": 214,
                    "dataset_last_updated": "2026-12-15 12:02:00",
                    "items": [],
                }),
                encoding="utf-8",
            )
            with patch.object(daily, "RBLXValueClient") as client:
                with self.assertRaisesRegex(ValueError, "validated 214-weapon"):
                    daily.collect_snapshot(
                        identity_path,
                        "rbx_test_key",
                        previous_snapshot_path=previous_path,
                    )
            client.assert_not_called()

    def test_exact_name_category_and_type_match(self):
        self.assertEqual(len(candidate_matches(self.identity(),[self.source()])),1)

    def test_explicit_aliases_require_exact_slug_name_category_and_type(self):
        self.assertEqual(len(EXACT_IDENTITY_ALIASES), 9)
        for robase_slug, alias in EXACT_IDENTITY_ALIASES.items():
            identity = {
                "robase_slug": robase_slug,
                "robase_name": alias["robase_name"],
                "bloxswaps_slug": alias["bloxswaps_slug"],
                "bloxswaps_type": alias["type"],
                "bloxswaps_rarity": alias["category"],
                "bloxswaps_chroma": False,
            }
            source = {
                "name": alias["name"],
                "slug": alias["slug"],
                "category": alias["category"],
                "type": alias["type"].title(),
            }
            self.assertEqual(candidate_matches(identity, [source]), [source], robase_slug)
            wrong_slug = dict(source, slug="not-the-reviewed-slug")
            self.assertEqual(candidate_matches(identity, [wrong_slug]), [], robase_slug)
            wrong_type = dict(source, type="Gun" if alias["type"] == "knife" else "Knife")
            self.assertEqual(candidate_matches(identity, [wrong_type]), [], robase_slug)
            wrong_category = dict(source, category="ancient")
            self.assertEqual(candidate_matches(identity, [wrong_category]), [], robase_slug)

    def test_zero_supreme_source_is_not_counted_as_a_supreme_value(self):
        identity = {
            "ghost-g-2026": {
                "robase_slug": "ghost-1149",
                "robase_name": "Ghost",
                "bloxswaps_slug": "ghost-g-2026",
                "bloxswaps_type": "gun",
                "bloxswaps_rarity": "uncommon",
                "bloxswaps_chroma": False,
            }
        }
        source = [{
            "name": "Ghost Gun",
            "slug": "ghost-gun",
            "category": "uncommon",
            "type": "Gun",
            "value": 10,
            "value_source_a": 10,
            "value_source_b": 0,
            "stability": "Stable",
            "demand": 3,
            "rarity": 3,
            "last_updated": "2026-11-25 12:00:00",
        }]
        snapshot = build_snapshot(
            identity, source, {"total_items": 1, "last_updated": "2026-11-25 12:00:00"},
            snapshot_date="2026-11-25", fetched_at_utc="2026-11-25T12:00:00+00:00", expected_count=1,
        )
        row = snapshot["items"][0]
        self.assertEqual(row["status"], "matched_missing_supreme_value")
        self.assertEqual(snapshot["counts"]["with_supreme_value"], 0)
        self.assertEqual(snapshot["counts"]["with_stability"], 1)
        self.assertEqual(row["identity_method"], "explicit_verified_alias")
        self.assertIn("/item/ghost-gun", row["identity_source_url"])
    def test_slug_match_still_requires_category_and_type(self):
        self.assertEqual(len(candidate_matches(self.identity(name="Renamed Bat"),[self.source()])),1)
        self.assertEqual(len(candidate_matches(self.identity(),[self.source(category="ancient")])),0)
        self.assertEqual(len(candidate_matches(self.identity(),[self.source(kind="Gun")])),0)
    def test_ambiguous_candidates_are_not_guessed(self):
        self.assertEqual(len(candidate_matches(self.identity(),[self.source(slug="bat-a"),self.source(slug="bat-b")])),2)
    def test_chroma_requires_chroma_category(self):
        ident=self.identity(name="Chroma Bat",slug="chroma-bat",chroma=True)
        self.assertEqual(len(candidate_matches(ident,[self.source(name="Chroma Bat",slug="chroma-bat",category="chroma")])),1)
        self.assertEqual(len(candidate_matches(ident,[self.source(name="Chroma Bat",slug="chroma-bat",category="godly")])),0)
    def test_name_normalization_is_not_fuzzy(self):
        self.assertEqual(normalize_name("Vampire's Gun"),"vampire gun")
        self.assertNotEqual(normalize_name("Bat"),normalize_name("Batwing"))
    def test_number_parser_does_not_coerce_invalid_values(self):
        self.assertEqual(parse_number("1,250"),1250); self.assertIsNone(parse_number("x3")); self.assertIsNone(parse_number(-1)); self.assertIsNone(parse_number("155.5"))
    def test_script_entrypoint_can_import_root_request_guard(self):
        script = Path(daily.__file__).resolve()
        result = subprocess.run(
            [sys.executable, str(script), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--identity-map", result.stdout)

    def test_api_key_is_required(self):
        with self.assertRaisesRegex(ValueError,"RBLXVALUE_API_KEY"): RBLXValueClient("")
    def test_client_persists_every_http_attempt_in_the_rolling_budget(self):
        class Response:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self, _limit):
                return b'{"meta":{"last_updated":"today"}}'

        with tempfile.TemporaryDirectory() as directory:
            budget = Path(directory) / "rblxvalue_request_budget.json"
            blocked = Path(directory) / "api_key_blocked.json"
            retry_after = Message()
            first_error = HTTPError(
                "https://api.rblxvalue.com/v2/meta",
                429,
                "Too Many Requests",
                retry_after,
                io.BytesIO(b'Too Many Requests'),
            )
            client = RBLXValueClient("rbx_test_key", sleep=lambda _seconds: None)
            with (
                patch.object(daily.rblxvalue_guard, "BUDGET_FILE", budget),
                patch.object(daily.rblxvalue_guard, "BLOCK_FILE", blocked),
                patch.object(daily.API_OPENER, "open", side_effect=[first_error, Response()]) as request,
            ):
                self.assertEqual(client._get_json("/meta")["meta"]["last_updated"], "today")
            self.assertEqual(request.call_count, 2)
            ledger = json.loads(budget.read_text(encoding="utf-8"))
            self.assertEqual(len(ledger["request_timestamps_epoch"]), 2)
            self.assertEqual(ledger["request_counts_by_workflow"], {
                "RBLXValue Daily Weapon History": 2,
            })

    def test_403_ad_view_gate_is_not_persisted_as_a_dead_api_key(self):
        with tempfile.TemporaryDirectory() as directory:
            budget = Path(directory) / "rblxvalue_request_budget.json"
            blocked = Path(directory) / "api_key_blocked.json"
            error = HTTPError(
                "https://api.rblxvalue.com/v2/meta",
                403,
                "Forbidden",
                Message(),
                io.BytesIO(b"Your API key has expired. Complete an ad view to renew access."),
            )
            client = RBLXValueClient("rbx_test_key", sleep=lambda _seconds: None)
            with (
                patch.object(daily.rblxvalue_guard, "BUDGET_FILE", budget),
                patch.object(daily.rblxvalue_guard, "BLOCK_FILE", blocked),
                patch.object(daily.API_OPENER, "open", side_effect=error) as request,
            ):
                with self.assertRaises(RblxValueAdRenewalRequired):
                    client._get_json("/meta")
            request.assert_called_once()
            self.assertFalse(blocked.exists())
            self.assertEqual(
                len(json.loads(budget.read_text(encoding="utf-8"))["request_timestamps_epoch"]),
                1,
            )

    def test_401_opens_persistent_key_breaker_without_retry(self):
        with tempfile.TemporaryDirectory() as directory:
            budget = Path(directory) / "rblxvalue_request_budget.json"
            blocked = Path(directory) / "api_key_blocked.json"
            error = HTTPError(
                "https://api.rblxvalue.com/v2/meta",
                401,
                "Unauthorized",
                Message(),
                io.BytesIO(b"Unauthorized"),
            )
            client = RBLXValueClient("rbx_test_key", sleep=lambda _seconds: None)
            with (
                patch.object(daily.rblxvalue_guard, "BUDGET_FILE", budget),
                patch.object(daily.rblxvalue_guard, "BLOCK_FILE", blocked),
                patch.object(daily.API_OPENER, "open", side_effect=error) as request,
            ):
                with self.assertRaises(RblxValueKeyBlocked):
                    client._get_json("/meta")
            request.assert_called_once()
            state = json.loads(blocked.read_text(encoding="utf-8"))
            self.assertEqual(state["consecutive_blocks"], 1)
            self.assertEqual(state["blocked_seconds"], 6 * 3600)
            self.assertFalse(state["permanent"])
            ledger = json.loads(budget.read_text(encoding="utf-8"))
            self.assertEqual(len(ledger["request_timestamps_epoch"]), 1)

    def test_http_200_credential_error_payload_opens_breaker(self):
        class Response:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self, _limit):
                return b'{"error":"API key inactive"}'

        with tempfile.TemporaryDirectory() as directory:
            budget = Path(directory) / "rblxvalue_request_budget.json"
            blocked = Path(directory) / "api_key_blocked.json"
            client = RBLXValueClient("rbx_test_key", sleep=lambda _seconds: None)
            with (
                patch.object(daily.rblxvalue_guard, "BUDGET_FILE", budget),
                patch.object(daily.rblxvalue_guard, "BLOCK_FILE", blocked),
                patch.object(daily.API_OPENER, "open", return_value=Response()),
            ):
                with self.assertRaises(RblxValueKeyBlocked):
                    client._get_json("/meta")
            state = json.loads(blocked.read_text(encoding="utf-8"))
            self.assertEqual(state["consecutive_blocks"], 1)
            self.assertEqual(state["blocked_seconds"], 6 * 3600)

    def test_successful_authenticated_response_clears_previous_breaker(self):
        class Response:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self, _limit):
                return b'{"meta":{"last_updated":"today"}}'

        with tempfile.TemporaryDirectory() as directory:
            budget = Path(directory) / "rblxvalue_request_budget.json"
            blocked = Path(directory) / "api_key_blocked.json"
            daily.rblxvalue_guard.mark_key_blocked(
                "HTTP 401", now=time.time() - 7 * 3600,
                key="rbx_test_key", block_path=blocked,
            )
            client = RBLXValueClient("rbx_test_key", sleep=lambda _seconds: None)
            with (
                patch.object(daily.rblxvalue_guard, "BUDGET_FILE", budget),
                patch.object(daily.rblxvalue_guard, "BLOCK_FILE", blocked),
                patch.object(daily.API_OPENER, "open", return_value=Response()),
            ):
                self.assertEqual(client._get_json("/meta")["meta"]["last_updated"], "today")
            self.assertFalse(blocked.exists())

    def test_credential_redirects_are_refused(self):
        handler = daily._RejectCredentialRedirects()
        with self.assertRaisesRegex(RuntimeError, "redirect refused"):
            handler.redirect_request(
                None, None, 302, "Found", {}, "https://attacker.example/collect"
            )

    def test_exhausted_rolling_budget_stops_before_network_io(self):
        with tempfile.TemporaryDirectory() as directory:
            budget = Path(directory) / "rblxvalue_request_budget.json"
            blocked = Path(directory) / "api_key_blocked.json"
            now = time.time()
            with (
                patch.object(daily.rblxvalue_guard, "BUDGET_FILE", budget),
                patch.object(daily.rblxvalue_guard, "BLOCK_FILE", blocked),
            ):
                for _ in range(daily.rblxvalue_guard.DAILY_REQUEST_LIMIT):
                    reserve_request(
                        now=now,
                        key="rbx_test_key",
                        budget_path=budget,
                        block_path=blocked,
                        workflow="prior archive run",
                    )
                client = RBLXValueClient("rbx_test_key", sleep=lambda _seconds: None)
                with patch.object(daily.API_OPENER, "open") as request:
                    with self.assertRaises(RblxValueBudgetExceeded):
                        client._get_json("/meta")
                    request.assert_not_called()

    def test_full_214_weapon_snapshot_keeps_both_value_sources(self):
        identities={f"weapon-{i}":self.identity(name=f"Weapon {i}",slug=f"weapon-{i}") for i in range(214)}
        items=[self.source(name=f"Weapon {i}",slug=f"weapon-{i}") for i in range(214)]
        result=build_snapshot(identities,items,{"last_updated":"2026-11-25 05:00:00","total_items":214},snapshot_date="2026-11-25",fetched_at_utc="2026-11-25T04:00:00+00:00")
        self.assertEqual(result["counts"]["matched"],214); self.assertEqual(result["items"][0]["value"],155); self.assertEqual(result["items"][0]["value_source_b"],160); self.assertEqual(result["items"][0]["stability"],"Stable"); self.assertEqual(result["policy"]["production"],"value_source_b (Supreme) is used only for the item-value non-loss eligibility gate alongside Chroma 7d cash profit; it is never used to calculate cash prices or cash profit")
    def test_missing_values_remain_null(self):
        result=build_snapshot({"bat":self.identity()},[self.source(value=None,value_source_b=None,stability=None)],{"last_updated":"update","total_items":1},snapshot_date="2026-11-25",fetched_at_utc="2026-11-25T04:00:00+00:00",expected_count=1)
        row=result["items"][0]; self.assertIsNone(row["value"]); self.assertIsNone(row["value_source_b"]); self.assertEqual(row["status"],"matched_missing_blended_value")
    def test_duplicate_source_assignment_is_rejected(self):
        identities={"bat":self.identity(),"bat-alt":self.identity(slug="bat-alt")}
        result=build_snapshot(identities,[self.source()],{"last_updated":"update","total_items":1},snapshot_date="2026-11-25",fetched_at_utc="2026-11-25T04:00:00+00:00",expected_count=2)
        self.assertEqual(result["counts"]["ambiguous"],2); self.assertIsNone(result["items"][0]["value"])
    def test_source_count_mismatch_fails_closed(self):
        with self.assertRaisesRegex(ValueError,"count"):
            build_snapshot({"bat":self.identity()},[self.source()],{"last_updated":"update","total_items":2},snapshot_date="2026-11-25",fetched_at_utc="2026-11-25T04:00:00+00:00",expected_count=1)

    def test_ad_renewal_marker_is_secret_free_and_timezone_aware(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "rblxvalue_ad_renewal_required.json"
            detected_at = datetime.fromisoformat("2026-12-06T12:00:00+00:00")
            result = write_ad_renewal_marker(marker, now=detected_at)
            self.assertEqual(result, marker)
            payload = json.loads(marker.read_text(encoding="utf-8"))
            self.assertEqual(payload["status"], "manual_ad_renewal_required")
            self.assertEqual(payload["detected_at_utc"], "2026-12-06T12:00:00+00:00")
            self.assertIn("confirm_ad_renewal=true", payload["action"])
            self.assertIn("View the provider's ad in a browser", payload["action"])
            self.assertNotIn("api_key", payload)
            self.assertNotIn("token", payload)
            self.assertFalse(marker.with_name(marker.name + ".tmp").exists())

if __name__ == "__main__": unittest.main()
