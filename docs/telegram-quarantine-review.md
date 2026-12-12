# Telegram uncertain-delivery quarantine — review design

**Status:** design only; no report command or reconciliation action is implemented here.  
**Checkpoint:** 2026-12-12. The durable state snapshot contained five unresolved IDs and five matching context records.

## Purpose

Provide an operator with a read-only inventory of Telegram sends whose request outcome was uncertain. A lost response, timeout, or connection reset is not proof that Telegram rejected a message. Resending could create a duplicate trade alert, so uncertainty remains quarantined.

## Source state and expected shape

- `data/telegram_uncertain.json`: versioned state with an `ids` collection and creation metadata.
- `data/telegram_uncertain_context.json`: versioned `details` mapping keyed by uncertain ID.
- Each context entry may include `attempted_at_utc`, `delivery_path`, `listing_url`, `owner_url`, `source`, and `source_ad_id`.

The report must validate both files and their matching IDs. Corrupt, missing, or mismatched state must be shown as **incomplete / review blocked**, not interpreted as an empty quarantine.

## Read-only report specification

A future report should:

1. Load both files without importing or calling scanner reconciliation functions.
2. Display the total unresolved count and one row per unresolved ID.
3. Show a short ID fingerprint, attempted timestamp, delivery path, source, source-ad ID, and whether listing/owner context is present.
4. Show whether the ID also appears in confirmed-sent history, but never use that fact to mutate quarantine state.
5. Flag missing context, invalid timestamps, duplicate IDs, orphan context, and malformed state.
6. Include the input file hashes and report-generation timestamp for auditability.
7. Omit bot tokens, request headers, full Telegram payloads, and unrelated user data.
8. Write output only to stdout or a separate audit artifact. It must not write to either quarantine file, the alerted set, metrics, or scanner state.

The report must not call `reconcile_uncertain_quarantine`, `record_uncertain_context`, `append_history`, or any send/retry function.

## Manual-review procedure

For each row, an operator records one of three outcomes in a separate audit note:

- **Confirmed delivered:** locate the matching Telegram message and record its message link/ID and evidence. Keep the quarantine entry unchanged until a separately approved state-reconciliation procedure exists.
- **Confirmed not delivered:** record the evidence, then re-check that the exact listing is still available and still passes every current eligibility gate. Do not resend from the report; request explicit owner approval for any manual recovery.
- **Indeterminate / insufficient context:** leave the entry and context untouched. Do not resend.

Before and after review, record the two state-file hashes and unresolved-ID count. Any unexpected change blocks the review and must be investigated. No automatic cleanup is allowed for the five unresolved records.

## Safety invariants

- No report action may clear or modify an unresolved ID or its context.
- No automatic or blind resend.
- No change to Telegram idempotency, confirmed-delivery handling, or the existing maintenance-alert cooldown.
- No use of live RBLXValue calls or price-source changes.
- The existing code may reconcile an ID only when it is already present in confirmed-sent state; that is distinct from the five unresolved IDs and must not be weakened or repurposed.
