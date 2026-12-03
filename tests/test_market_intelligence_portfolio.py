import json
import tempfile
import unittest
from pathlib import Path

from test_support import IsolatedDataTestCase
from market_intelligence.portfolio import (
    load_portfolio, new_portfolio, record_purchase, record_sale, record_trade,
    save_portfolio, summarize_portfolio,
)

STAMP = "2026-12-03T12:00:00Z"


class PortfolioLedgerTests(IsolatedDataTestCase):
    def test_new_portfolio_is_empty(self):
        result = summarize_portfolio(new_portfolio(created_at_utc=STAMP))
        self.assertEqual(result["position_count"], 0)
        self.assertEqual(result["open_cost_basis_usd"], "0.00")

    def test_portfolio_rejects_boolean_schema_version(self):
        portfolio = new_portfolio(created_at_utc=STAMP)
        portfolio["schema_version"] = True
        with self.assertRaisesRegex(ValueError, "schema"):
            summarize_portfolio(portfolio)

    def test_portfolio_rejects_non_usd_currency(self):
        portfolio = new_portfolio(created_at_utc=STAMP)
        portfolio["currency"] = "EUR"
        with self.assertRaisesRegex(ValueError, "currency must be USD"):
            summarize_portfolio(portfolio)

    def test_portfolio_rejects_missing_required_timestamps(self):
        portfolio = new_portfolio(created_at_utc=STAMP)
        del portfolio["updated_at_utc"]
        with self.assertRaisesRegex(ValueError, "updated_at_utc is missing"):
            summarize_portfolio(portfolio)

    def test_portfolio_rejects_malformed_ledger_entries(self):
        portfolio = new_portfolio(created_at_utc=STAMP)
        portfolio["ledger"].append({"type": "transfer"})
        with self.assertRaisesRegex(ValueError, "ledger entry"):
            summarize_portfolio(portfolio)

    def test_ledger_rejects_malformed_purchase_amount(self):
        portfolio = new_portfolio(created_at_utc=STAMP)
        portfolio["ledger"].append({
            "type": "purchase", "item": "Turkey", "quantity": 1,
            "occurred_at_utc": STAMP,
        })
        with self.assertRaisesRegex(ValueError, "purchase cost"):
            summarize_portfolio(portfolio)

    def test_ledger_sale_profit_must_reconcile(self):
        portfolio = record_purchase(new_portfolio(), "Turkey", 1, "31", occurred_at_utc=STAMP)
        portfolio = record_sale(portfolio, "Turkey", 1, "27", occurred_at_utc=STAMP)
        portfolio["ledger"][-1]["realized_profit_usd"] = "-3.00"
        with self.assertRaisesRegex(ValueError, "does not reconcile"):
            summarize_portfolio(portfolio)

    def test_aggregate_realized_profit_must_match_sale_ledger(self):
        portfolio = record_purchase(new_portfolio(), "Turkey", 1, "31", occurred_at_utc=STAMP)
        portfolio = record_sale(portfolio, "Turkey", 1, "27", occurred_at_utc=STAMP)
        portfolio["realized_profit_usd"] = "100.00"
        with self.assertRaisesRegex(ValueError, "realized profit does not reconcile"):
            summarize_portfolio(portfolio)

    def test_trade_ledger_allocations_must_reconcile(self):
        portfolio = record_purchase(new_portfolio(), "Turkey", 1, "31", occurred_at_utc=STAMP)
        portfolio = record_trade(
            portfolio, [{"name": "Turkey"}], [{"name": "Raygun"}, {"name": "Soul"}],
            {"Raygun": "30", "Soul": "10"}, occurred_at_utc=STAMP,
        )
        portfolio["ledger"][-1]["receive"][0]["cost_basis_allocated_usd"] = "20.00"
        with self.assertRaisesRegex(ValueError, "allocations do not reconcile"):
            summarize_portfolio(portfolio)

    def test_non_string_portfolio_item_names_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "name must be a string"):
            record_purchase(new_portfolio(), 123, 1, "31", occurred_at_utc=STAMP)

    def test_portfolio_rejects_unhashable_ledger_event_type(self):
        portfolio = new_portfolio(created_at_utc=STAMP)
        portfolio["ledger"].append({"type": ["purchase"], "occurred_at_utc": STAMP})
        with self.assertRaisesRegex(ValueError, "ledger entry"):
            summarize_portfolio(portfolio)

    def test_trade_rejects_non_mapping_weights_and_entries(self):
        portfolio = record_purchase(new_portfolio(), "Turkey", 1, "31", occurred_at_utc=STAMP)
        with self.assertRaisesRegex(ValueError, "allocation weights must be a mapping"):
            record_trade(portfolio, [{"name": "Turkey"}], [{"name": "Raygun"}], [])
        with self.assertRaisesRegex(ValueError, "give entries must be objects"):
            record_trade(portfolio, ["Turkey"], [{"name": "Raygun"}], {"Raygun": 1})
        with self.assertRaisesRegex(ValueError, "receive entries must be objects"):
            record_trade(portfolio, [{"name": "Turkey"}], ["Raygun"], {"Raygun": 1})

    def test_money_rejects_amounts_outside_decimal_precision(self):
        with self.assertRaisesRegex(ValueError, "supported monetary precision"):
            record_purchase(new_portfolio(), "Turkey", 1, "1e100000", occurred_at_utc=STAMP)

    def test_purchase_records_cost_basis_and_quantity(self):
        portfolio = record_purchase(new_portfolio(), "Turkey", 1, "31.00",
                                    occurred_at_utc=STAMP)
        self.assertEqual(portfolio["positions"]["turkey"]["quantity"], 1)
        self.assertEqual(portfolio["positions"]["turkey"]["cost_basis_usd"], "31.00")

    def test_repeated_purchase_accumulates_basis(self):
        portfolio = record_purchase(new_portfolio(), "Turkey", 1, "31", occurred_at_utc=STAMP)
        portfolio = record_purchase(portfolio, " turkey ", 1, "29", occurred_at_utc=STAMP)
        self.assertEqual(portfolio["positions"]["turkey"]["quantity"], 2)
        self.assertEqual(portfolio["positions"]["turkey"]["cost_basis_usd"], "60.00")

    def test_trade_transfers_basis_using_explicit_weights(self):
        portfolio = record_purchase(new_portfolio(), "Turkey", 1, "31", occurred_at_utc=STAMP)
        portfolio = record_trade(portfolio, [{"name": "Turkey"}],
                                 [{"name": "Raygun"}, {"name": "Soul"}],
                                 {"Raygun": "30", "Soul": "10"}, occurred_at_utc=STAMP)
        self.assertNotIn("turkey", portfolio["positions"])
        self.assertEqual(portfolio["positions"]["raygun"]["cost_basis_usd"], "23.25")
        self.assertEqual(portfolio["positions"]["soul"]["cost_basis_usd"], "7.75")
        self.assertEqual(summarize_portfolio(portfolio)["open_cost_basis_usd"], "31.00")
        trade_event = portfolio["ledger"][-1]
        self.assertEqual(trade_event["give"][0]["cost_basis_released_usd"], "31.00")
        self.assertEqual(
            sum(float(row["cost_basis_allocated_usd"]) for row in trade_event["receive"]),
            31.00,
        )

    def test_trade_accepts_fractional_relative_allocation_weights(self):
        portfolio = record_purchase(new_portfolio(), "Turkey", 1, "31",
                                    occurred_at_utc=STAMP)
        portfolio = record_trade(
            portfolio, [{"name": "Turkey"}],
            [{"name": "Raygun"}, {"name": "Soul"}],
            {"Raygun": "0.001", "Soul": "0.002"},
            occurred_at_utc=STAMP,
        )
        self.assertEqual(portfolio["positions"]["raygun"]["cost_basis_usd"], "10.33")
        self.assertEqual(portfolio["positions"]["soul"]["cost_basis_usd"], "20.67")

    def test_trade_rounding_never_creates_negative_cost_basis(self):
        portfolio = record_purchase(new_portfolio(), "Tiny Item", 1, "0.03",
                                    occurred_at_utc=STAMP)
        incoming = [{"name": f"Item {index}"} for index in range(5)]
        weights = {entry["name"]: "1" for entry in incoming}
        portfolio = record_trade(portfolio, [{"name": "Tiny Item"}], incoming,
                                 weights, occurred_at_utc=STAMP)
        allocated = [
            float(row["cost_basis_usd"])
            for row in portfolio["positions"].values()
        ]
        self.assertTrue(all(value >= 0 for value in allocated))
        self.assertEqual(round(sum(allocated), 2), 0.03)

    def test_trade_requires_allocation_weights_and_does_not_mutate_input(self):
        original = record_purchase(new_portfolio(), "Turkey", 1, "31", occurred_at_utc=STAMP)
        before = json.dumps(original, sort_keys=True)
        with self.assertRaises(ValueError):
            record_trade(original, [{"name": "Turkey"}], [{"name": "Raygun"}], {})
        self.assertEqual(json.dumps(original, sort_keys=True), before)

    def test_trade_rejects_insufficient_inventory(self):
        with self.assertRaisesRegex(ValueError, "insufficient inventory"):
            record_trade(new_portfolio(), [{"name": "Turkey"}],
                         [{"name": "Raygun"}], {"Raygun": 1})

    def test_partial_sale_releases_proportional_basis(self):
        portfolio = record_purchase(new_portfolio(), "Soul", 2, "20", occurred_at_utc=STAMP)
        portfolio = record_sale(portfolio, "Soul", 1, "13", occurred_at_utc=STAMP)
        self.assertEqual(portfolio["positions"]["soul"]["quantity"], 1)
        self.assertEqual(portfolio["positions"]["soul"]["cost_basis_usd"], "10.00")
        self.assertEqual(portfolio["realized_profit_usd"], "3.00")

    def test_loss_is_recorded_as_negative_profit(self):
        portfolio = record_purchase(new_portfolio(), "Turkey", 1, "31", occurred_at_utc=STAMP)
        portfolio = record_sale(portfolio, "Turkey", 1, "27", occurred_at_utc=STAMP)
        self.assertEqual(portfolio["realized_profit_usd"], "-4.00")
        self.assertEqual(summarize_portfolio(portfolio)["position_count"], 0)

    def test_sale_rejects_quantity_above_inventory(self):
        portfolio = record_purchase(new_portfolio(), "Turkey", 1, "31", occurred_at_utc=STAMP)
        with self.assertRaisesRegex(ValueError, "insufficient inventory"):
            record_sale(portfolio, "Turkey", 2, "50")

    def test_sale_rejects_negative_proceeds(self):
        portfolio = record_purchase(new_portfolio(), "Turkey", 1, "31", occurred_at_utc=STAMP)
        with self.assertRaisesRegex(ValueError, "non-negative"):
            record_sale(portfolio, "Turkey", 1, "-1")

    def test_save_and_load_round_trip(self):
        portfolio = record_purchase(new_portfolio(), "Turkey", 1, "31", occurred_at_utc=STAMP)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "private" / "portfolio.json"
            save_portfolio(portfolio, path)
            self.assertEqual(load_portfolio(path), portfolio)

    def test_corrupt_portfolio_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "portfolio.json"
            path.write_text("{broken", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "missing or invalid"):
                load_portfolio(path)

    def test_unsupported_schema_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "unsupported"):
            summarize_portfolio({"schema_version": 999, "positions": {}, "ledger": []})

    def test_invalid_purchase_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "greater than zero"):
            record_purchase(new_portfolio(), "Turkey", 1, 0)

    def test_purchase_does_not_mutate_original(self):
        original = new_portfolio()
        changed = record_purchase(original, "Turkey", 1, 31, occurred_at_utc=STAMP)
        self.assertEqual(original["positions"], {})
        self.assertIn("turkey", changed["positions"])


if __name__ == "__main__":
    unittest.main()
