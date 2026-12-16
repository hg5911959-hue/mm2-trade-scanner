import os
import json
import tempfile
import unittest
from test_support import IsolatedDataTestCase
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from tools.preflight import collect_preflight_checks, send_daily_notice, main, check_telegram_connection


class PreflightTests(IsolatedDataTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.now = datetime(2026, 11, 14, tzinfo=UTC)
        checked = self.now.isoformat().replace("+00:00", "Z")
        snapshot = {
            "schema_version": 6,
            "source": "https://robase.gg/",
            "fetched_at_utc": checked,
            "price_basis": "chromas_gg_7d_price",
            "catalog_expected_count": 222,
            "catalog_complete": True,
            "items": [
                {
                    "name": f"Item {index}", "robase_slug": f"item-{index}", "robase_category": "Godly",
                    "cash_price_usd": 1.0, "price_display": "$1.00",
                    "marketplace_prices": {
                        "chromas.gg": {"marketplace": "chromas.gg", "price_usd": 1.0,
                                       "price_display": "$1.00", "sold_7d": 10},
                    },
                    "selected_marketplace": "chromas.gg",
                    "selected_marketplace_sold_7d": 10,
                    "price_window_days": 7,
                    "sold_7d": 10, "sold_30d": 20, "status": "verified",
                    "source": f"https://robase.gg/item/item-{index}",
                    "last_checked_at_utc": checked, "price_updated_at_utc": checked,
                }
                for index in range(222)
            ],
        }
        (self.root / "robase_prices.json").write_text(json.dumps(snapshot), encoding="utf-8")
        (self.root / "api_key_blocked.json").write_text(json.dumps({
            "permanent": False, "blocked_until_epoch": self.now.timestamp() - 1,
        }), encoding="utf-8")
        self.env = {"TELEGRAM_BOT_TOKEN": "not-a-real-token", "TELEGRAM_CHAT_ID": "123",
                    "CASH_MIN_VERIFIED_ROWS": "8", "CASH_MAX_AGE_DAYS": "1", "CASH_FILTER": "true"}

    def _checks(self, **kwargs):
        return collect_preflight_checks(
            self.root, env=kwargs.pop("env", self.env), now=self.now,
            state_checker=kwargs.pop("state_checker", lambda: True), **kwargs,
        )["checks"]


    def test_telegram_connection_check_verifies_bot_and_chat_without_sending(self):
        class Response:
            status = 200
            def __init__(self, payload):
                self.payload = payload
            def read(self, limit):
                return json.dumps(self.payload).encode("utf-8")
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        output_path = self.root / "github-output.txt"
        env = {**self.env, "GITHUB_OUTPUT": str(output_path)}
        with patch(
            "tools.preflight.TELEGRAM_OPENER.open",
            side_effect=[Response({"ok": True, "result": {"id": 1}}),
                         Response({"ok": True, "result": {"id": 123, "type": "private", "username": "must-not-leak"}})],
        ) as opener:
            self.assertEqual(check_telegram_connection(env=env), [])
        self.assertEqual(opener.call_count, 2)
        self.assertEqual(output_path.read_text(encoding="utf-8"), "telegram_chat_type=private\n")
        self.assertNotIn("must-not-leak", output_path.read_text(encoding="utf-8"))
        self.assertIn("/getMe", opener.call_args_list[0].args[0].full_url)
        self.assertIn("/getChat?chat_id=123", opener.call_args_list[1].args[0].full_url)

    def test_telegram_connection_check_retries_one_transient_chat_failure(self):
        class Response:
            status = 200
            def __init__(self, payload):
                self.payload = payload
            def read(self, limit):
                return json.dumps(self.payload).encode("utf-8")
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        with (
            patch(
                "tools.preflight.TELEGRAM_OPENER.open",
                side_effect=[
                    Response({"ok": True, "result": {"id": 1}}),
                    TimeoutError("temporary Telegram edge timeout"),
                    Response({"ok": True, "result": {"id": 123, "type": "private"}}),
                ],
            ) as opener,
            patch("tools.preflight.time.sleep") as sleep,
        ):
            self.assertEqual(check_telegram_connection(env=self.env), [])
        self.assertEqual(opener.call_count, 3)
        sleep.assert_called_once_with(0.5)

    def test_telegram_connection_check_does_not_label_transport_failure_as_access_denied(self):
        class Response:
            status = 200
            def read(self, limit):
                return b'{"ok":true,"result":{"id":1}}'
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        with (
            patch(
                "tools.preflight.TELEGRAM_OPENER.open",
                side_effect=[Response(), TimeoutError("temporary"), TimeoutError("still unavailable")],
            ) as opener,
            patch("tools.preflight.time.sleep"),
        ):
            checks = check_telegram_connection(env=self.env)
        self.assertEqual(
            checks,
            ["Telegram target-chat check could not be completed (network, timeout, or invalid JSON response)"],
        )
        self.assertEqual(opener.call_count, 3)

    def test_telegram_connection_check_reports_invalid_token_or_chat(self):
        class Response:
            status = 200
            def read(self, limit):
                return b'{"ok":false,"description":"Unauthorized"}'
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        with patch("tools.preflight.TELEGRAM_OPENER.open", return_value=Response()) as opener:
            checks = check_telegram_connection(env=self.env)
        self.assertEqual(checks, ["Telegram bot token is invalid or revoked (Unauthorized)"])
        self.assertEqual(opener.call_count, 1)

    def test_telegram_connection_check_classifies_http_401_without_leaking_token(self):
        import urllib.error

        error = urllib.error.HTTPError(
            "https://api.telegram.org/botsecret-token/getMe",
            401,
            "Unauthorized",
            {},
            None,
        )
        with patch("tools.preflight.TELEGRAM_OPENER.open", side_effect=error):
            checks = check_telegram_connection(env=self.env)
        self.assertEqual(
            checks,
            ["Telegram bot token is invalid or revoked (HTTP 401 Unauthorized)"],
        )
        self.assertNotIn("secret-token", " ".join(checks))

    def test_daily_notice_failure_is_not_recorded_and_can_retry(self):
        with patch("tools.preflight.TELEGRAM_OPENER.open", side_effect=OSError("network down")):
            sent = send_daily_notice(
                ["API key warning"], data_dir=self.root,
                env={"TELEGRAM_BOT_TOKEN": "placeholder", "TELEGRAM_CHAT_ID": "123"},
                now=self.now,
            )
        self.assertFalse(sent)
        self.assertFalse((self.root / "maintenance_alerts.json").exists())

    def test_daily_notice_is_recorded_only_after_successful_delivery(self):
        class Response:
            status = 200
            def read(self, limit):
                return b'{"ok":true}'
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        with patch("tools.preflight.TELEGRAM_OPENER.open", return_value=Response()):
            sent = send_daily_notice(
                ["API key warning"], data_dir=self.root,
                env={"TELEGRAM_BOT_TOKEN": "placeholder", "TELEGRAM_CHAT_ID": "123"},
                now=self.now,
            )
        self.assertTrue(sent)
        state = json.loads((self.root / "maintenance_alerts.json").read_text(encoding="utf-8"))
        self.assertEqual(state["preflight-daily"], self.now.timestamp())

    def test_preflight_telegram_redirect_handler_rejects_redirects(self):
        from tools.telegram_transport import RejectTelegramRedirects
        import urllib.request

        handler = RejectTelegramRedirects()
        request = urllib.request.Request(
            "https://api.telegram.org/botplaceholder/sendMessage", data=b"chat_id=123"
        )
        self.assertIsNone(handler.redirect_request(
            request, None, 302, "Found", {}, "https://attacker.example/collect"
        ))


    def test_dry_run_suppresses_preflight_telegram_notice(self):
        with (
            patch.dict(os.environ, {"PREFLIGHT_SEND_NOTICES": "false"}),
            patch("tools.preflight.collect_preflight_checks", return_value={"checks": ["test warning"]}),
            patch("tools.preflight.send_daily_notice") as notice,
        ):
            self.assertEqual(main(["--warn"]), 0)
        notice.assert_not_called()

    def test_healthy_fixture_passes(self):
        self.assertEqual(self._checks(), [])

    def test_preflight_counts_only_prices_with_three_or_more_chroma_sales(self):
        path = self.root / "robase_prices.json"
        snapshot = json.loads(path.read_text(encoding="utf-8"))
        for row in snapshot["items"][:215]:
            row["selected_marketplace_sold_7d"] = 2
            row["marketplace_prices"]["chromas.gg"]["sold_7d"] = 2
        path.write_text(json.dumps(snapshot), encoding="utf-8")
        checks = self._checks()
        self.assertTrue(any(
            "fresh cash-eligible ROBASE prices (at least 3 Sold (7d)): 7 / 8" in x
            for x in checks
        ))

    def test_preflight_handles_a_fresh_catalogue_with_no_chroma_sales(self):
        path = self.root / "robase_prices.json"
        snapshot = json.loads(path.read_text(encoding="utf-8"))
        for row in snapshot["items"]:
            row["cash_price_usd"] = None
            row["price_display"] = ""
            row["selected_marketplace"] = None
            row["selected_marketplace_sold_7d"] = 0
            row["marketplace_prices"]["chromas.gg"]["price_usd"] = None
            row["marketplace_prices"]["chromas.gg"]["price_display"] = ""
            row["marketplace_prices"]["chromas.gg"]["sold_7d"] = 0
        path.write_text(json.dumps(snapshot), encoding="utf-8")
        checks = self._checks()
        self.assertTrue(any(
            "fresh cash-eligible ROBASE prices (at least 3 Sold (7d)): 0 / 8" in x
            for x in checks
        ))
        self.assertFalse(any("snapshot unavailable or invalid" in x for x in checks))

    def test_each_required_preflight_failure_is_reported(self):
        self.assertTrue(any("fresh cash-eligible ROBASE prices (at least 3 Sold (7d))" in x for x in self._checks(env={**self.env, "CASH_MIN_VERIFIED_ROWS": "223"})))
        (self.root / "api_key_blocked.json").write_text(json.dumps({"permanent": True}), encoding="utf-8")
        self.assertTrue(any("API key is blocked" in x for x in self._checks()))
        (self.root / "api_key_blocked.json").write_text(json.dumps({"permanent": False}), encoding="utf-8")
        # Cash mode uses only fresh ROBASE prices; legacy Supreme cache is irrelevant.
        (self.root / "supreme_values.json").write_text(json.dumps({"fetched_at": (self.now - timedelta(days=30)).timestamp()}), encoding="utf-8")
        self.assertFalse(any("Supreme cache" in x for x in self._checks()))
        (self.root / "supreme_values.json").unlink()
        self.assertFalse(any("Supreme cache" in x for x in self._checks()))
        self.assertTrue(any("Telegram credentials" in x for x in self._checks(env={})))
        self.assertTrue(any("state branch is unreadable" in x for x in self._checks(state_checker=lambda: False)))


if __name__ == "__main__":
    unittest.main()
