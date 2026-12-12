"""Isolated, dependency-injected Telegram delivery for qualified opportunities.

This module owns the last-mile idempotency and delivery state transitions. It
has no scanner imports, network setup, or global state; callers supply the
state stores and side-effect callbacks explicitly.
"""
from __future__ import annotations

import math
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any


@dataclass(frozen=True)
class DeliveryContext:
    watch_state: dict[str, Any]
    values: dict[str, Any]
    aliases: dict[str, Any]
    cash_catalog: dict[str, Any]
    alerted_set: set[str]
    uncertain_ids: set[str]
    testing_mode: bool
    cash_filter: bool
    telegram_market_info: dict[str, Any]
    outcome_ledger: Any
    listing_watch_fingerprints: Callable[..., Any]
    watch_variant_changed: Callable[..., Any]
    last_cash_profit_for_listing: Callable[..., Any]
    update_watch_entry: Callable[..., Any]
    build_telegram_message: Callable[..., Any]
    record_uncertain_context: Callable[..., Any]
    save_uncertain_ids: Callable[..., Any]
    on_send_attempt: Callable[..., Any]
    send_telegram: Callable[..., Any]
    delivery_uncertain_error: type[BaseException]
    redact: Callable[..., Any]
    mark_seen_ad: Callable[..., Any]
    mark_pending: Callable[..., Any]
    finalize_confirmed_delivery: Callable[..., Any]
    clear_uncertain_context: Callable[..., Any]
    mark_alerted: Callable[..., Any]
    append_history: Callable[..., Any]
    parse_feed_timestamp: Callable[..., Any]
    update_metrics: Callable[..., Any]


def deliver_opportunity(
    opportunity: dict[str, Any],
    context: DeliveryContext,
    *,
    send: bool = True,
    delivery_confirmed: bool = False,
) -> bool:
    """Deliver/finalize one qualified opportunity; return True when finalized."""
    listing = opportunity["listing"]
    trade_id = listing["id"]

    # Re-check immediately before every non-idempotent send. A previously
    # alerted stable ad may be sent again only when its content or value
    # fingerprint changed; uncertain Telegram deliveries remain quarantined.
    watch_id = str(listing.get("source_ad_id") or "")
    previous_watch = context.watch_state.get(watch_id, {})
    current_content_hash, current_values_hash = context.listing_watch_fingerprints(
        listing, context.values, context.aliases, context.cash_catalog
    )
    legacy_cash_watch = (
        context.cash_filter
        and not context.testing_mode
        and (
            not previous_watch
            or previous_watch.get("cash_source_version") != 2
        )
    )
    variant_changed = context.watch_variant_changed(
        previous_watch,
        current_content_hash,
        current_values_hash,
        cash_filter=(context.cash_filter and not context.testing_mode),
    )
    last_alerted_content_hash = previous_watch.get("last_alerted_content_hash")
    if not isinstance(last_alerted_content_hash, str) or not last_alerted_content_hash:
        last_alerted_content_hash = previous_watch.get("content_hash")
    if (
        trade_id in context.alerted_set
        and isinstance(last_alerted_content_hash, str)
        and last_alerted_content_hash
        and current_content_hash != last_alerted_content_hash
    ):
        # Compare against the last delivered offer, not the last observed listing:
        # an unqualified refresh must not erase a material change before it qualifies.
        variant_changed = True
    if legacy_cash_watch and trade_id in context.alerted_set and not variant_changed:
        previous_cash_profit = context.last_cash_profit_for_listing(trade_id)
        if (
            previous_cash_profit is not None
            and opportunity.get("cash_profit_worst", 0) > previous_cash_profit + 0.009
        ):
            variant_changed = True

    watch_updated_for_guard = False
    if (
        not delivery_confirmed
        and trade_id in context.alerted_set
        and context.cash_filter
        and not context.testing_mode
        and variant_changed
    ):
        # Item/quantity changes describe a materially new offer. A values-only
        # fingerprint change (for example a refreshed Chroma price) is not a
        # new offer: re-alert only when its conservative cash profit improves.
        previous_content_hash = last_alerted_content_hash
        content_changed = bool(previous_content_hash) and (
            previous_content_hash != current_content_hash
        )
        if not content_changed:
            previous_cash_profit = previous_watch.get("last_alerted_cash_profit_usd")
            try:
                previous_profit_number = (
                    float(previous_cash_profit)
                    if not isinstance(previous_cash_profit, bool)
                    and isinstance(previous_cash_profit, (int, float))
                    else None
                )
            except OverflowError:
                previous_profit_number = None
            if (
                previous_profit_number is None
                or not math.isfinite(previous_profit_number)
                or previous_profit_number < 0
            ):
                previous_cash_profit = context.last_cash_profit_for_listing(trade_id)
                try:
                    previous_profit_number = (
                        float(previous_cash_profit)
                        if not isinstance(previous_cash_profit, bool)
                        and isinstance(previous_cash_profit, (int, float))
                        else None
                    )
                except OverflowError:
                    previous_profit_number = None
            current_cash_profit = opportunity.get("cash_profit_worst")
            try:
                current_profit_number = (
                    float(current_cash_profit)
                    if not isinstance(current_cash_profit, bool)
                    and isinstance(current_cash_profit, (int, float))
                    else None
                )
            except OverflowError:
                current_profit_number = None
            valid_previous_profit = (
                previous_profit_number is not None
                and math.isfinite(previous_profit_number)
                and previous_profit_number >= 0
            )
            valid_current_profit = (
                current_profit_number is not None
                and math.isfinite(current_profit_number)
                and current_profit_number >= 0
            )
            if (
                not valid_previous_profit
                or not valid_current_profit
                or previous_profit_number is None
                or current_profit_number is None
                or current_profit_number <= previous_profit_number + 0.009
            ):
                context.update_watch_entry(
                    context.watch_state,
                    listing,
                    context.values,
                    context.aliases,
                    context.cash_catalog,
                )
                watch_updated_for_guard = True
                variant_changed = False
                print(
                    f"[dedupe] Suppressing values-only re-alert for {trade_id}; "
                    "no verified cash-profit improvement over the last delivered alert."
                )

    if not delivery_confirmed and (
        (trade_id in context.alerted_set and not variant_changed)
        or trade_id in context.uncertain_ids
    ):
        if (
            legacy_cash_watch
            and trade_id in context.alerted_set
            and not watch_updated_for_guard
        ):
            # One-time source migration: update the fingerprint without replaying old alerts.
            context.update_watch_entry(
                context.watch_state,
                listing,
                context.values,
                context.aliases,
                context.cash_catalog,
            )
        print(f"[dedupe] Skipping unchanged or uncertain listing {trade_id} before Telegram send.")
        context.outcome_ledger.record(
            trade_id,
            "delivery_quarantined" if trade_id in context.uncertain_ids else "delivery_guard_skipped",
        )
        return False

    if (
        not delivery_confirmed
        and os.environ.get("DRY_RUN", "").strip().casefold() == "true"
    ):
        print(f"[dry-run] would send: {trade_id} profit={opportunity['difference']:g}")
        context.outcome_ledger.record(trade_id, "dry_run_preview")
        return False

    if send or not listing.get("alert_attempted_at_utc"):
        listing["alert_attempted_at_utc"] = datetime.now(UTC).isoformat()
    message = context.build_telegram_message(
        opportunity, context.telegram_market_info, context.values
    )

    if send:
        if listing.get("valuation_mode") == "cash":
            print(
                f"[telegram] Sending immediate cash trade id={trade_id}; "
                f"cash_profit_usd={opportunity['cash_profit_worst']:g}"
            )
        else:
            print(
                f"[telegram] Sending ranked value trade id={trade_id}; "
                f"profit={opportunity['difference']:g}"
            )

        # Persist a delivery guard before the non-idempotent Telegram request.
        context.uncertain_ids.add(trade_id)
        context.record_uncertain_context(listing, trade_id, "individual")
        context.save_uncertain_ids(context.uncertain_ids)
        context.on_send_attempt()
        try:
            context.send_telegram(message)
        except context.delivery_uncertain_error as exc:
            source_id = listing.get("source_ad_id") or "unknown"
            print(
                f"[telegram] Delivery uncertain for listing {trade_id}; source_ad_id={source_id}; "
                f"reason={context.redact(exc)[:180]}; quarantined, skipping this message."
            )
            context.mark_seen_ad(listing)
            context.outcome_ledger.record(trade_id, "delivery_quarantined")
            return False
        except Exception as exc:
            context.uncertain_ids.discard(trade_id)
            context.save_uncertain_ids(context.uncertain_ids)
            context.clear_uncertain_context(trade_id)
            context.mark_pending(listing, reason="telegram_failure")
            print(
                f"[telegram] Definite send failure for listing {trade_id}: "
                f"{type(exc).__name__}; queued for a later scan and continuing the batch."
            )
            context.outcome_ledger.record(trade_id, "delivery_failed_queued")
            return False
    else:
        print(f"[telegram] Finalizing listing {trade_id} already delivered in the digest.")

    context.finalize_confirmed_delivery(
        trade_id,
        context.uncertain_ids,
        context.mark_alerted,
        lambda: context.update_watch_entry(
            context.watch_state,
            listing,
            context.values,
            context.aliases,
            context.cash_catalog,
            cash_profit_worst=(
                opportunity.get("cash_profit_worst")
                if context.cash_filter and not context.testing_mode
                else None
            ),
            alerted=True,
        ),
        context.save_uncertain_ids,
        context.clear_uncertain_context,
    )
    context.mark_seen_ad(listing)
    listing["alerted_at_utc"] = datetime.now(UTC).isoformat()
    if listing.get("source") != "discord":
        context.append_history(listing, opportunity)

    scanner_first_seen_raw = (
        listing.get("first_seen_at_utc")
        if listing.get("source") == "discord"
        else listing.get("scanner_first_seen_at_utc") or listing.get("first_seen_at_utc")
    )
    feed_first_seen_raw = (
        listing.get("feed_first_seen_at_utc")
        or listing.get("posted_at")
    )
    first_seen_ts = context.parse_feed_timestamp(scanner_first_seen_raw)
    refreshed_ts = context.parse_feed_timestamp(feed_first_seen_raw)
    alerted_ts = context.parse_feed_timestamp(listing["alerted_at_utc"])
    detection_latency = (
        alerted_ts - first_seen_ts
        if first_seen_ts is not None and alerted_ts is not None and alerted_ts >= first_seen_ts
        else None
    )
    refresh_latency = (
        alerted_ts - refreshed_ts
        if refreshed_ts is not None and alerted_ts is not None and alerted_ts >= refreshed_ts
        else None
    )
    detection_label = f"{detection_latency:.2f}s" if detection_latency is not None else "unknown"
    refresh_label = f"{refresh_latency:.2f}s" if refresh_latency is not None else "unknown"
    print(
        f"[timing] listing={listing.get('source_ad_id') or trade_id} "
        f"first_seen={listing.get('first_seen_at_utc', 'unknown')} "
        f"scanner_first_seen={scanner_first_seen_raw or 'unknown'} "
        f"feed_first_seen={feed_first_seen_raw or 'unknown'} "
        f"alerted={listing['alerted_at_utc']} "
        f"scanner_first_seen_to_alert={detection_label} "
        f"feed_refresh_to_alert={refresh_label} "
        f"scanner_observed_to_alert={detection_label} "
        f"feed_age_at_alert={refresh_label}"
    )
    metric_increments = {"alerts_sent": 1}
    if listing.get("source") != "discord":
        if refresh_latency is not None:
            metric_increments["feed_age_at_alert_seconds_total"] = int(round(refresh_latency))
            metric_increments["feed_age_at_alert_samples"] = 1
        if detection_latency is not None:
            metric_increments["scanner_observed_to_alert_seconds_total"] = int(round(detection_latency))
            metric_increments["scanner_observed_to_alert_samples"] = 1
    context.update_metrics(increments=metric_increments)
    context.outcome_ledger.record(trade_id, "alert_sent")
    return True
