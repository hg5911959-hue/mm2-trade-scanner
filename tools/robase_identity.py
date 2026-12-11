"""Identity-only ROBASE/BloxSwaps crosswalk; no third-party value data."""
import re
import unicodedata

ALIASES = {"classic": "vintage"}


def _slug(value):
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(c for c in text if not unicodedata.combining(c)).casefold()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def _name(value):
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(c for c in text if not unicodedata.combining(c)).casefold()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def match_robase_row(row, item_map):
    """Match one ROBASE row to one BloxSwaps weapon, rejecting ambiguity."""
    raw_name = str(row.get("name") or "").strip()
    category = str(row.get("robase_category") or "").strip().casefold()
    chroma = category == "chroma" or raw_name.casefold().startswith("chroma ")
    base_name = raw_name[7:].strip() if raw_name.casefold().startswith("chroma ") else raw_name
    expected_rarity = ALIASES.get(category, category)
    image_slug = _slug(row.get("og_image_slug") or row.get("bloxswaps_slug") or "")
    image_type = None
    image_year = None
    if image_slug:
        if re.search(r"(?:^|-)(?:g|gun)(?:-|$)", image_slug) or "gun" in image_slug:
            image_type = "gun"
        elif re.search(r"(?:^|-)(?:k|knife)(?:-|$)", image_slug) or "knife" in image_slug:
            image_type = "knife"
        year_match = re.search(r"(?<!\d)(20\d{2})(?!\d)", image_slug)
        if year_match:
            image_year = int(year_match.group(1))
    robase_slug = _slug(row.get("robase_slug") or "")
    hints = {v for v in (image_slug, robase_slug) if v}

    # An exact source slug is stronger evidence than a name/rarity fallback.
    # Never let iteration order select a Knife/Gun when the same exact identity
    # is also represented by a Pet, an untyped record, or conflicting metadata.
    exact_records = [
        details
        for details in (item_map or {}).values()
        if isinstance(details, dict)
        and _slug(details.get("slug")) in hints
        and _name(details.get("displayName")) == _name(base_name)
    ]
    if exact_records:
        non_weapons = [
            details
            for details in exact_records
            if str(details.get("type") or "").strip().casefold() not in {"knife", "gun"}
        ]
        if non_weapons:
            if len(exact_records) == 1:
                details = non_weapons[0]
                source = (
                    "robase_image_slug"
                    if _slug(details.get("slug")) == image_slug
                    else "robase_item_slug"
                )
                return details, source
            return None, "ambiguous"

        eligible = []
        for details in exact_records:
            detail_type = str(details.get("type") or "").strip().casefold()
            is_chroma = details.get("chroma") is True
            rarity = str(details.get("rarity") or "").strip().casefold()
            detail_year = details.get("year")
            year_matches = (
                image_year is None
                or detail_year is None
                or str(detail_year) == str(image_year)
            )
            category_matches = (
                (chroma and is_chroma)
                or (not chroma and not is_chroma and rarity == expected_rarity)
            )
            if (
                category_matches
                and (not image_type or detail_type == image_type)
                and year_matches
            ):
                eligible.append(details)
        if len(eligible) == 1:
            details = eligible[0]
            source = (
                "robase_image_slug"
                if _slug(details.get("slug")) == image_slug
                else "robase_item_slug"
            )
            return details, source
        if len(eligible) > 1:
            return None, "ambiguous"

        # Explicit image type/year hints cannot be contradicted by a name fallback.
        if image_type and any(
            str(details.get("type") or "").strip().casefold() != image_type
            for details in exact_records
        ):
            return None, "missing"
        if image_year is not None and any(
            details.get("year") is not None
            and str(details.get("year")) != str(image_year)
            for details in exact_records
        ):
            return None, "missing"

    # A same-name authoritative Pet/untyped record blocks name-only fallback.
    # Otherwise a different Knife/Gun slug could be selected solely because
    # its display name and rarity happen to resemble the ROBASE row.
    same_name_records = [
        details
        for details in (item_map or {}).values()
        if isinstance(details, dict)
        and _name(details.get("displayName")) == _name(base_name)
    ]
    if any(
        str(details.get("type") or "").strip().casefold() not in {"knife", "gun"}
        for details in same_name_records
    ):
        return None, "ambiguous"

    candidates = []
    for details in (item_map or {}).values():
        if not isinstance(details, dict):
            continue
        kind = str(details.get("type") or "").strip().casefold()
        rarity = str(details.get("rarity") or "").strip().casefold()
        is_chroma = details.get("chroma") is True
        if kind not in {"knife", "gun"} or _name(details.get("displayName")) != _name(base_name):
            continue
        if (chroma and not is_chroma) or (not chroma and (is_chroma or rarity != expected_rarity)):
            continue
        if image_type and kind != image_type:
            continue
        if image_year is not None and details.get("year") is not None:
            try:
                if int(details.get("year")) != image_year:
                    continue
            except (TypeError, ValueError):
                continue
        candidates.append(details)
    exact = [d for d in candidates if _slug(d.get("slug")) in hints]
    if len(exact) == 1:
        return exact[0], "robase_slug"
    if len(candidates) == 1:
        return candidates[0], "unique_name_rarity_type"
    return None, "ambiguous" if candidates else "missing"


def build_robase_bloxswaps_map(cash_catalog, item_map):
    """Build exact BloxSwaps slug -> ROBASE row mapping from identity metadata only."""
    rows = list((cash_catalog or {}).get("items_by_slug", {}).values())
    mapped, missing, ambiguous, non_weapons = {}, [], [], []
    collisions = set()
    for row in rows:
        label = str(row.get("name") or row.get("robase_slug") or "Unknown")
        details, source = match_robase_row(row, item_map)
        if details is None:
            (ambiguous if source == "ambiguous" else missing).append(label)
            continue
        kind = str(details.get("type") or "").strip().casefold()
        if kind not in {"knife", "gun"}:
            non_weapons.append(label)
            continue
        slug = _slug(details.get("slug"))
        if not slug:
            missing.append(label)
            continue
        if slug in mapped:
            collisions.add(slug)
            ambiguous.extend([mapped[slug]["robase_name"], label])
            mapped.pop(slug, None)
            continue
        mapped[slug] = {
            "bloxswaps_slug": slug,
            "robase_slug": _slug(row.get("robase_slug")),
            "robase_name": str(row.get("name") or ""),
            "robase_identity_source": source,
            "bloxswaps_type": kind,
            "bloxswaps_rarity": str(details.get("rarity") or "").strip().casefold(),
            "bloxswaps_chroma": details.get("chroma") is True,
            "bloxswaps_tradable": details.get("tradable") is True,
            "bloxswaps_year": details.get("year"),
        }
    for slug in collisions:
        mapped.pop(slug, None)
    return {
        "bloxswaps_exact_map": mapped,
        "robase_total": len(rows),
        "expected": len(mapped) + len(set(missing)) + len(set(ambiguous)),
        "exact": len(mapped),
        "missing": sorted(set(missing)),
        "ambiguous": sorted(set(ambiguous)),
        "non_weapons": sorted(set(non_weapons)),
    }
