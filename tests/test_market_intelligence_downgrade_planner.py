import json
import unittest
from datetime import datetime, timezone

from test_support import IsolatedDataTestCase
from market_intelligence.downgrade_planner import plan_downgrade_chain
from market_intelligence.portfolio import new_portfolio, record_purchase
from test_market_intelligence_trading import snapshot as base_snapshot

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
STAMP = "2026-12-03T12:00:00Z"


def priced_item(name, slug, price, sold):
    return {
        "name": name,
        "robase_slug": slug,
        "bloxswaps_slug": f"{slug}-g",
        "robase_category": "Godly",
        "source": f"https://robase.gg/item/{slug}",
        "price_basis": "chromas_gg_7d_price",
        "status": "verified",
        "selected_marketplace": "chromas.gg",
        "price_window_days": 7,
        "selected_marketplace_sold_7d": sold,
        "marketplace_prices": {
            "chromas.gg": {
                "marketplace": "chromas.gg",
                "sold_7d": sold,
                "price_usd": price,
            }
        },
        "cash_price_usd": price,
        "last_checked_at_utc": STAMP,
    }


def chain_snapshot():
    data = base_snapshot()
    data["items"] = data["items"][:4] + [
        priced_item("Soul", "soul", 15.00, 10),
        priced_item("Heat", "heat", 25.00, 20),
        priced_item("Luger", "luger", 15.00, 15),
    ] + data["items"][7:]
    return data


def turkey_portfolio():
    return record_purchase(
        new_portfolio(created_at_utc=STAMP),
        "Turkey",
        1,
        "31.00",
        occurred_at_utc=STAMP,
    )


class MultiStageDowngradePlannerTests(IsolatedDataTestCase):
    def test_turkey_31_dollar_position_chains_two_profitable_downgrades(self):
        portfolio = turkey_portfolio()
        original = json.dumps(portfolio, sort_keys=True)
        offers = [
            {
                "id": "trade-a",
                "owner": "seller-a",
                "url": "https://bloxswaps.com/trade/offer-a",
                "age_seconds": 20,
                "give": [{"name": "Turkey", "quantity": 1}],
                "receive": [{"name": "Raygun"}, {"name": "Soul"}],
                "cash_add_usd": "0",
            },
            {
                "id": "trade-b",
                "owner": "seller-b",
                "age_seconds": 10,
                "give": [{"name": "Raygun", "quantity": 1}],
                "receive": [{"name": "Heat"}, {"name": "Luger"}],
                "cash_add_usd": "0",
            },
        ]

        plan = plan_downgrade_chain(portfolio, offers, chain_snapshot(), now=NOW)

        self.assertEqual(plan["status"], "complete")
        self.assertEqual(plan["price_basis"], "chromas_gg_7d_price")
        self.assertEqual(plan["stage_count"], 2)
        self.assertEqual(plan["stop_reason"], "no_improving_offer")
        self.assertEqual([row["offer_id"] for row in plan["stages"]], ["trade-a", "trade-b"])
        self.assertEqual([row["owner"] for row in plan["stages"]], ["seller-a", "seller-b"])
        self.assertEqual(plan["stages"][0]["offer_url"], "https://bloxswaps.com/trade/offer-a")
        self.assertEqual([row["cash_delta_usd"] for row in plan["stages"]], ["17.38", "8.52"])
        self.assertEqual(plan["total_cash_spread_usd"], "25.90")
        self.assertEqual(plan["starting_market_value_net_7d_usd"], "29.10")
        self.assertEqual(plan["ending_market_value_net_7d_usd"], "55.00")
        self.assertEqual(plan["starting_cost_basis_usd"], "31.00")
        self.assertEqual(plan["ending_unrealized_profit_usd"], "24.00")
        self.assertEqual(
            {row["name"].casefold() for row in plan["final_positions"]},
            {"soul", "heat", "luger"},
        )
        self.assertEqual(len(plan["simulated_portfolio"]["ledger"]), 3)
        self.assertEqual(json.dumps(portfolio, sort_keys=True), original)

    def test_cash_add_and_additions_or_offers_are_never_planned(self):
        offers = [
            {
                "id": "cash-add",
                "give": [{"name": "Turkey"}],
                "receive": [{"name": "Raygun"}],
                "cash_add_usd": "5",
            },
            {
                "id": "contains-offers",
                "give": [{"name": "Turkey"}],
                "receive": [{"name": "Raygun"}],
                "contains_offers": True,
            },
        ]
        plan = plan_downgrade_chain(turkey_portfolio(), offers, chain_snapshot(), now=NOW)
        self.assertEqual(plan["stage_count"], 0)
        self.assertEqual(plan["stop_reason"], "no_improving_offer")
        self.assertEqual(plan["skipped_offer_counts"]["cash_add"], 1)
        self.assertEqual(plan["skipped_offer_counts"]["additions_or_offers"], 1)

    def test_offer_must_use_items_currently_in_inventory(self):
        offers = [{
            "id": "not-owned",
            "give": [{"name": "Raygun"}],
            "receive": [{"name": "Heat"}, {"name": "Luger"}],
        }]
        plan = plan_downgrade_chain(turkey_portfolio(), offers, chain_snapshot(), now=NOW)
        self.assertEqual(plan["stage_count"], 0)
        self.assertEqual(plan["skipped_offer_counts"]["not_owned"], 1)

    def test_negative_spread_is_classified_as_below_minimum_profit(self):
        offers = [{
            "id": "negative-spread",
            "give": [{"name": "Turkey"}],
            "receive": [{"name": "Soul"}],
        }]
        plan = plan_downgrade_chain(turkey_portfolio(), offers, chain_snapshot(), now=NOW)
        self.assertEqual(plan["stage_count"], 0)
        self.assertEqual(plan["skipped_offer_counts"]["below_minimum_profit"], 1)
        self.assertEqual(plan["skipped_offer_counts"]["invalid_offer"], 0)

    def test_liquidity_floor_can_reject_a_profitable_but_slower_trade(self):
        offers = [{
            "id": "low-liquidity",
            "give": [{"name": "Turkey"}],
            "receive": [{"name": "Raygun"}],
        }]
        plan = plan_downgrade_chain(
            turkey_portfolio(), offers, chain_snapshot(),
            now=NOW, min_liquidity_ratio="0.80",
        )
        self.assertEqual(plan["stage_count"], 0)
        self.assertEqual(plan["skipped_offer_counts"]["low_liquidity"], 1)

    def test_stale_snapshot_fails_closed(self):
        data = chain_snapshot()
        data["fetched_at_utc"] = "2026-12-03T10:00:00Z"
        with self.assertRaisesRegex(ValueError, "stale or from the future"):
            plan_downgrade_chain(turkey_portfolio(), [], data, now=NOW)

    def test_stage_limit_uses_full_safe_offer_bound_not_arbitrary_50_stage_cap(self):
        plan = plan_downgrade_chain(
            turkey_portfolio(), [], chain_snapshot(), now=NOW, max_stages=51
        )
        self.assertEqual(plan["stage_count"], 0)
        with self.assertRaisesRegex(ValueError, "max_stages must be between"):
            plan_downgrade_chain(
                turkey_portfolio(), [], chain_snapshot(), now=NOW, max_stages=2001
            )

    def test_max_stage_exit_is_reported(self):
        offers = [{
            "id": "trade-a",
            "give": [{"name": "Turkey"}],
            "receive": [{"name": "Raygun"}, {"name": "Soul"}],
        }]
        plan = plan_downgrade_chain(
            turkey_portfolio(), offers, chain_snapshot(), now=NOW, max_stages=1
        )
        self.assertEqual(plan["stage_count"], 1)
        self.assertEqual(plan["stop_reason"], "max_stages_reached")


if __name__ == "__main__":
    unittest.main()
