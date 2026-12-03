# Trading Intelligence Foundation

This change adds isolated, deterministic primitives for the operator's manual MM2 trading workflow. It does not alter the production BloxSwaps scanner, cash alert thresholds, Telegram delivery, ROBASE refresh schedule, or RBLXValue request budget.

## Chroma.gg price semantics

The evaluator accepts only complete ROBASE snapshots whose price basis is chromas_gg_7d_price. It requires the declared and actual catalogue size to be exactly 222, every row to be verified, unique item names, ROBASE slugs, and BloxSwaps weapon slugs, valid weapon categories, canonical ROBASE item URLs, and the matching row-level price basis. It uses the selected chromas.gg 7-day completed-sale seller-proceeds field and requires at least three sales per item. It rejects stale/future snapshots, incomplete or contradictory catalogues, low-sample items, and other-market rows. These values are historical seller proceeds, not live buyer quotes, asking prices, or guaranteed liquidation values.

The public Chromas marketplace exposes current asking listings. The documented Reseller API is invite-only and is an order-fulfilment integration, not a general public read-only price API. Do not add reseller credentials or purchase/delivery calls to this project. A future public-listing collector must be separately reviewed, read-only, rate-limited, tested against live page changes, and kept separate from the completed-sales valuation.

## Trade evaluator

market_intelligence.trading.evaluate_trade compares give/receive baskets using the validated 7-day seller-proceeds snapshot. It returns incomplete when any item lacks a verified eligible price. value_portfolio marks current inventory to the same seller-proceeds basis and reports open cost basis, estimated market value, and unrealized profit only when every held item is priced. Supreme values and Stability are intentionally not converted into cash or used to override the result.

## Portfolio ledger

market_intelligence.portfolio provides an append-only event history with current inventory and cost basis. Purchases add cost basis; trades transfer outgoing basis to incoming items using explicit positive allocation weights, recording per-item basis released and allocated in the ledger; sales release proportional basis and record realized profit/loss. Relative allocation weights retain decimal precision, and cumulative rounding ensures allocations reconcile exactly to the transferred basis without negative residuals. The input portfolio is not mutated. JSON writes use a temporary file and atomic replacement.

The ledger stores financial information and should remain private. Do not commit a user's real portfolio file or trade history to the public repository. Integrate it later through a private GitHub Actions artifact/secret-backed store or a user-controlled local file, with explicit access controls and backup/restore tests.

## Deliberate non-goals

- No automated trading or purchase actions.
- No Discord self-bot or personal-account scraping.
- No use of Supreme's website as a direct source; RBLXValue remains the authorized Supreme-derived reference.
- No changes to production cash qualification.
- No guarantee that a 7-day average can be realized for a new listing.
