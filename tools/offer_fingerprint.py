"""Offer-substance fingerprints for MM2 cash re-alert decisions (#332).

Separates a *material* offer change (items/quantities changed) from a
*timestamp-only refresh* (``posted_at`` bumped by the source with the offer
substance unchanged). A timestamp-only refresh must never resend an already
alerted Cash opportunity; a material change may re-qualify and re-alert only
under the configured policy.

The module is pure: no I/O, no scanner imports, no global state. Callers must
fail closed — an offer that cannot be fingerprinted losslessly never triggers
a re-alert.
"""
from __future__ import annotations

import hashlib
import json

NEW = "new"
UNCHANGED = "unchanged"
MATERIAL_CHANGE = "material_change"
UNKNOWN = "unknown"


def _offer_pairs(items):
    """Normalize one side of an offer into sorted (name, quantity) pairs.

    Returns ``None`` when any item cannot be represented losslessly: missing
    name, missing/uncertain quantity, or a non-integer quantity. Sorting makes
    the fingerprint immune to item reordering in the feed payload.
    """
    pairs = []
    for item in items or []:
        if not isinstance(item, dict):
            return None
        name = item.get("name")
        quantity = item.get("quantity")
        if not isinstance(name, str) or not name.strip():
            return None
        if (
            quantity is None
            or isinstance(quantity, bool)
            or not isinstance(quantity, int)
        ):
            return None
        pairs.append((name.strip().casefold(), int(quantity)))
    pairs.sort()
    return pairs


def offer_fingerprint(listing):
    """Hash the offer substance only: trade ID + sorted give/receive pairs.

    Returns ``None`` when the offer cannot be fingerprinted losslessly
    (missing identifier, uncertain quantities, malformed items). ``None`` is
    a valid fail-closed result, never a reason to guess.

    ``posted_at`` and other metadata are deliberately excluded so a pure
    source-side timestamp refresh produces an identical fingerprint.
    """
    if not isinstance(listing, dict):
        return None
    trade_id = listing.get("id")
    if not isinstance(trade_id, (str, int)) or isinstance(trade_id, bool):
        return None
    if isinstance(trade_id, str) and not trade_id.strip():
        return None
    give = _offer_pairs(listing.get("give"))
    receive = _offer_pairs(listing.get("receive"))
    if give is None or receive is None:
        return None
    payload = {
        "id": str(trade_id).strip(),
        "give": give,
        "receive": receive,
    }
    blob = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def realert_decision(prior_offer_fingerprint, current_offer_fingerprint):
    """Decide whether a previously seen listing may re-alert.

    - ``NEW``: no prior fingerprint persisted → genuinely new listing; the
      caller's normal first-alert path applies unchanged.
    - ``UNCHANGED``: identical substance (covers timestamp-only refreshes and
      item reorderings) → re-evaluate if desired, but never resend.
    - ``MATERIAL_CHANGE``: substance differs → re-qualification runs; resend
      only if the caller's configured policy proves a materially better or
      new opportunity.
    - ``UNKNOWN``: either side is un-fingerprintable → fail closed to
      no resend, never a guess.
    """
    if prior_offer_fingerprint is None and current_offer_fingerprint is None:
        return UNKNOWN
    if prior_offer_fingerprint is None:
        return NEW
    if current_offer_fingerprint is None:
        return UNKNOWN
    if not (
        isinstance(prior_offer_fingerprint, str)
        and isinstance(current_offer_fingerprint, str)
    ):
        return UNKNOWN
    if prior_offer_fingerprint == current_offer_fingerprint:
        return UNCHANGED
    return MATERIAL_CHANGE