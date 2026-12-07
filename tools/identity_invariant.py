"""Authoritative-source item identity invariant for cross-source mapping (#329).

Rule: an exact-slug fallback from RBLXValue (or any secondary source) must
never turn an authoritative BloxSwaps Pet/non-weapon identity into a
Knife/Gun weapon. Name or slug similarity is never sufficient evidence to
override the authoritative type.

This module is pure: no I/O, no network, no scanner imports. It is designed
to be wrapped around the existing crosswalk builders so the invariant is
enforced in one auditable place.

Fail-closed behavior:
- A Pet/non-weapon authoritative record always stays non-weapon, even when a
  weapon record with a colliding slug/name exists in a secondary source.
- Missing or conflicting type/category data is rejected (returned as
  ``rejected``), never coerced.
- Valid weapon↔weapon mappings pass unchanged.
"""
from __future__ import annotations

WEAPON_TYPES = frozenset({"knife", "gun"})
REJECTED = "rejected"
ACCEPTED = "accepted"


def _type_of(record):
    if not isinstance(record, dict):
        return None
    kind = str(record.get("type") or record.get("item_type") or "").strip().casefold()
    return kind or None


def _category_of(record):
    if not isinstance(record, dict):
        return None
    category = str(record.get("category") or record.get("item_rarity") or record.get("rarity") or "").strip().casefold()
    return category or None


def classify_authoritative_type(authoritative_record):
    """Classify the authoritative BloxSwaps record.

    Returns ``"weapon"``, ``"non_weapon"``, or ``"unknown"``. A missing type
    is ``unknown`` — the caller must fail closed, never assume weapon.
    """
    kind = _type_of(authoritative_record)
    if kind is None:
        return "unknown"
    return "weapon" if kind in WEAPON_TYPES else "non_weapon"


def guard_cross_source_mapping(authoritative_record, proposed_mapping):
    """Decide whether a secondary-source mapping may override the identity.

    ``proposed_mapping`` is a dict with at least ``type`` (and optionally
    ``category``) from the secondary source (e.g. RBLXValue).

    Returns a decision dict:
    - ``{"decision": "accepted", ...}`` — mapping may proceed; both sides are
      weapons with compatible types.
    - ``{"decision": "rejected", "reason": ...}`` — fail closed:
      * authoritative record is a non-weapon (Pet etc.) — similarity to a
        weapon never overrides it;
      * authoritative type is unknown/missing — cannot verify weapon status;
      * proposed mapping is not a weapon, or its type conflicts with the
        authoritative weapon type;
      * inputs are malformed.
    """
    if not isinstance(proposed_mapping, dict):
        return {"decision": REJECTED, "reason": "malformed proposed mapping"}
    authoritative_class = classify_authoritative_type(authoritative_record)
    if authoritative_class == "non_weapon":
        return {
            "decision": REJECTED,
            "reason": (
                "authoritative BloxSwaps record is a non-weapon (e.g. Pet); "
                "cross-source slug/name similarity never overrides it"
            ),
        }
    if authoritative_class == "unknown":
        return {
            "decision": REJECTED,
            "reason": "authoritative record has no type; failing closed",
        }
    proposed_type = _type_of(proposed_mapping)
    if proposed_type is None:
        return {
            "decision": REJECTED,
            "reason": "proposed mapping has no type; failing closed",
        }
    if proposed_type not in WEAPON_TYPES:
        return {
            "decision": REJECTED,
            "reason": "proposed mapping is not a weapon; authoritative weapon cannot become non-weapon",
        }
    authoritative_type = _type_of(authoritative_record)
    if authoritative_type != proposed_type:
        return {
            "decision": REJECTED,
            "reason": "weapon type conflict (knife vs gun); rejecting rather than coercing",
        }
    authoritative_category = _category_of(authoritative_record)
    proposed_category = _category_of(proposed_mapping)
    if (
        authoritative_category
        and proposed_category
        and authoritative_category != proposed_category
        and not (authoritative_category == "classic" and proposed_category == "vintage")
    ):
        return {
            "decision": REJECTED,
            "reason": "category conflict between authoritative and secondary sources",
        }
    return {"decision": ACCEPTED, "reason": "compatible weapon mapping"}


def filter_crosswalk(crosswalk_rows):
    """Apply the invariant to a list of crosswalk rows.

    Each row is ``{"authoritative": record, "proposed": mapping}``. Returns
    ``(accepted_rows, rejected_rows)`` where rejected rows keep their reason
    for the audit trail. Never mutates inputs; never coerces a rejected row
    into an accepted one.
    """
    accepted, rejected = [], []
    for row in crosswalk_rows or []:
        if not isinstance(row, dict):
            rejected.append({"decision": REJECTED, "reason": "malformed row"})
            continue
        decision = guard_cross_source_mapping(
            row.get("authoritative"), row.get("proposed")
        )
        if decision["decision"] == ACCEPTED:
            accepted.append(row)
        else:
            rejected.append({**row, **decision})
    return accepted, rejected