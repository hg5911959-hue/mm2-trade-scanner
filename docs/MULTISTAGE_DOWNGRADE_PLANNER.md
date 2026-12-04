# Multi-stage downgrade planner

`market_intelligence.downgrade_planner.plan_downgrade_chain` is a read-only simulation utility for chained MM2 downgrades.

## Rules

- Uses only verified ROBASE Chroma.gg 7-day seller proceeds after fees.
- Requires every item on both sides to have a fresh, eligible price and at least 3 sales in the 7-day window.
- Each accepted stage must improve the estimated seller-proceeds spread by at least **$2.00** by default.
- Cash additions and offers containing `ajouts` / `offres` are excluded.
- A configurable liquidity floor compares incoming 7-day sales with outgoing 7-day sales (default ratio: 0.50).
- Ranking prioritizes estimated spread, then liquidity, then younger listings.
- The planner transfers the original portfolio cost basis to received items and detects repeated inventory states.
- It continues through as many distinct qualifying offers as are supplied, stopping when no qualifying offer remains. The safety bound is 2,000 input offers; the planner no longer imposes an arbitrary 50-stage cap.

## Input

The caller supplies the current portfolio, a fresh ROBASE Chroma.gg 7D snapshot, and normalized BloxSwaps offers:

- `id` (or `ad_id`), optional `owner`, `url` / `discussion_url`, and `age_seconds`
- `give` and `receive`: arrays of `{name, quantity}`
- optional `cash_add_usd`, `contains_additions`, and `contains_offers`

The planner does not fetch listings, submit trades, or save the portfolio. It returns the proposed chain and a simulated portfolio for review.

## Interpretation

The spread is based on historical Chroma.gg seller proceeds. It is **not realized cash profit**, a live bid, or a guaranteed liquidation value. Confirm each listing is still active and re-evaluate prices before executing a stage.

## Catalogue scope

The current Chroma.gg price snapshot validates 222 rows, while the exact BloxSwaps weapon crosswalk contains 214 weapons and 8 non-weapon pet rows. The current evaluator accepts the full 222-row snapshot. Until the trading universe is explicitly changed, pass only weapon offers to this planner to match the production scanner's weapon-only scope.

The planner's selected stage list is advisory: re-fetch and re-evaluate the source listing immediately before accepting it.
