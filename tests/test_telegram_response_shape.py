import json
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch
from test_support import IsolatedDataTestCase
from tools.telegram_delivery import TelegramDeliveryUncertain, TelegramHTML, send_telegram


class _Response:
    def __init__(self, payload):
        self.payload = payload

    def read(self):
        return self.payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _Opener:
    def __init__(self, payload):
        self.payload = payload
        self.request = None

    def open(self, request, timeout):
        self.request = request
        return _Response(self.payload)


class TelegramResponseShapeTests(IsolatedDataTestCase):
    def _send(self, payload):
        return send_telegram(
            "test alert",
            robase_attribution="ROBASE source",
            rblxvalue_attribution="RBLXValue source",
            max_chars=4000,
            bot_token="placeholder",
            chat_id="123",
            opener=_Opener(payload),
            wait_for_rate_limit=lambda: None,
            send_part=lambda message: None,
        )

    def _captured_message(self, message):
        opener = _Opener(b'{"ok": true, "result": {"message_id": 77}}')
        send_telegram(
            message,
            robase_attribution="Prices: chromas.gg Price (7d) via ROBASE",
            rblxvalue_attribution="Data from rblxvalue.com",
            max_chars=4000,
            bot_token="placeholder",
            chat_id="123",
            opener=opener,
            wait_for_rate_limit=lambda: None,
            send_part=lambda part: None,
        )
        return json.loads(opener.request.data.decode("utf-8"))

    def test_cash_alert_with_rblxvalue_reference_info_includes_both_credits(self):
        message = TelegramHTML(
            "💵 <b>EST. CASH PROFIT: +$2.50</b>\n"
            "┌─ 📊 <b>REFERENCE INFO ONLY</b>\n"
            "│ Supreme 100 · Stability Stable\n"
            "└ <i>RBLXValue · not used in cash filters</i>"
        )
        payload = self._captured_message(message)
        self.assertIn("Prices: chromas.gg Price (7d) via ROBASE", payload["text"])
        self.assertIn("Data from rblxvalue.com", payload["text"])
        self.assertIn('<a href="https://rblxvalue.com">Data from rblxvalue.com</a>', payload["text"])
        self.assertEqual(payload["parse_mode"], "HTML")

    def test_cash_alert_without_rblxvalue_data_omits_unneeded_rblxvalue_credit(self):
        payload = self._captured_message(TelegramHTML("💵 <b>EST. CASH PROFIT: +$2.50</b>"))
        self.assertIn("Prices: chromas.gg Price (7d) via ROBASE", payload["text"])
        self.assertNotIn("Data from rblxvalue.com", payload["text"])

    def test_non_cash_value_alert_keeps_rblxvalue_credit(self):
        payload = self._captured_message(TelegramHTML("💎 <b>MM2 TRADE ALERT</b>"))
        self.assertIn("Data from rblxvalue.com", payload["text"])
        self.assertIn('<a href="https://rblxvalue.com">Data from rblxvalue.com</a>', payload["text"])

    def test_maintenance_notice_does_not_claim_an_unrelated_rblxvalue_source(self):
        payload = self._captured_message(
            "MM2 SCANNER MAINTENANCE\\nBloxSwaps returned an unknown itemDetailsId."
        )
        self.assertNotIn("Data from rblxvalue.com", payload["text"])
        self.assertNotIn("chromas.gg", payload["text"])

    def test_valid_non_object_json_is_quarantined_as_uncertain(self):
        for payload in ([], None, "unexpected", 42):
            with self.subTest(payload=payload):
                with self.assertRaisesRegex(TelegramDeliveryUncertain, "not an object"):
                    self._send(json.dumps(payload).encode("utf-8"))

    def test_object_without_boolean_ok_flag_is_quarantined_as_uncertain(self):
        for payload in (
            {"description": "message accepted?"},
            {"ok": "true"},
            {"ok": 1},
        ):
            with self.subTest(payload=payload):
                with self.assertRaisesRegex(TelegramDeliveryUncertain, "valid ok flag"):
                    self._send(json.dumps(payload).encode("utf-8"))

    def test_confirmed_success_is_accepted(self):
        self.assertIsNone(self._send(b'{"ok": true, "result": {"message_id": 77}}'))

    def test_confirmed_success_logs_request_round_trip_latency(self):
        output = StringIO()
        with patch("tools.telegram_delivery.monotonic_time", side_effect=[10.0, 10.125]):
            with redirect_stdout(output):
                self._send(b'{"ok": true, "result": {"message_id": 77}}')
        self.assertIn("[telegram-timing] confirmed_request_ms=125.0", output.getvalue())

    def test_explicit_api_rejection_remains_a_definite_failure(self):
        with self.assertRaisesRegex(RuntimeError, "API rejected message: blocked"):
            self._send(b'{"ok": false, "description": "blocked", "error_code": 403}')


if __name__ == "__main__":
    unittest.main()
