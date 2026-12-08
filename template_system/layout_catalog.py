"""Translate reviewed semantic observations into a renderable layout choice."""
import re


def _panel_split(regions):
    if len(regions) != 2:
        return None
    try:
        top, bottom = sorted(regions, key=lambda box: box["y"])
        near = lambda a, b: abs(float(a) - float(b)) < .025
        if (all(near(box["x"], 0) and near(box["width"], 1) for box in regions)
                and near(top["y"], 0) and near(top["height"], bottom["y"])
                and near(bottom["y"] + bottom["height"], 1)):
            return round(bottom["y"] * 100)
    except (KeyError, TypeError, ValueError):
        pass
    return None


def suggested_layout(report, review, boundary=None, *, include_unreviewed=False):
    """Return an explicit choice or a single, sufficiently supported suggestion.

    A person's box is not necessarily a panel boundary. Only use two contiguous
    full-width boxes to measure a split; otherwise leave its size unspecified.
    """
    if review.get("layout") is not None:
        return review["layout"]
    accepted = {item.get("target_id") for item in review.get("items", [])
                if item.get("target_type") == "compositions" and item.get("decision") == "accepted"}
    if include_unreviewed:
        decided = {item.get("target_id") for item in review.get("items", [])
                   if item.get("target_type") == "compositions"}
        accepted.update(item.get("id") for item in report.get("compositions", [])
                        if item.get("id") not in decided)
    compositions = [item for item in report.get("compositions", []) if item.get("id") in accepted]
    preferred = review.get("preferred_composition_id")
    if preferred is not None:
        compositions = [item for item in compositions if item.get("id") == preferred]
    if preferred is None and len(compositions) > 1:
        stable = set((boundary or {}).get("supporting_asset_ids") or ())
        supported = [
            item for item in compositions
            if item.get("kind") in {"stacked", "split_screen"}
            and item.get("confidence") in {"high", "medium"}
            and len(stable.intersection(row.get("asset_id") for row in item.get("evidence", []))) >= 2
        ]
        if len(supported) == 1:
            compositions = supported
    if len(compositions) != 1:
        return None
    item = compositions[0]
    kind = item.get("catalog_kind")
    correction = next((row.get("correction") or {} for row in review.get("items", [])
                       if row.get("target_type") == "compositions" and row.get("target_id") == item.get("id")
                       and row.get("decision") == "accepted"), {})
    regions = correction.get("subject_regions", item.get("subject_regions")) or []
    percent = _panel_split(regions)
    measured = (boundary or {}).get("top_percent")
    has_stacked_geometry = percent is not None or (
        item.get("kind") == "stacked"
        and not correction.get("subject_regions") and type(measured) is int and 18 <= measured <= 82)
    if kind in (None, "unknown", "picture_in_picture", "two_speakers_stacked") and has_stacked_geometry:
        # A PiP label conflicts with full-frame panel geometry. Resolve it only
        # when the description identifies which panel holds camera and content.
        description = item.get("description", "").lower()
        camera = r"(?:camera|webcam|facecam|streamer|presenter|speaker)"
        content = r"(?:gameplay|game|screen|content|footage)"
        clauses = re.split(r"\band\b|[,.;]", description)
        has = lambda subject, place: any(re.search(subject, clause) and re.search(place, clause) for clause in clauses)
        above = has(camera, r"\b(?:upper|top|above)\b") and has(content, r"\b(?:lower|bottom|below)\b")
        below = has(camera, r"\b(?:lower|bottom|below)\b") and has(content, r"\b(?:upper|top|above)\b")
        if above != below:
            kind = "camera_above_content" if above else "camera_below_content"
        elif kind == "picture_in_picture":
            return None
    if (kind not in {"full_frame", "camera_above_content", "camera_below_content",
                     "picture_in_picture", "two_speakers_stacked", "two_speakers_side_by_side"}
            or item.get("confidence") not in {"high", "medium"}):
        return None
    top_percent = None
    if kind in {"camera_above_content", "camera_below_content", "two_speakers_stacked"} and percent is not None:
        lower, upper = ((10, 75) if kind == "camera_above_content" else
                        (25, 90) if kind == "camera_below_content" else (50, 50))
        if lower <= percent <= upper:
            top_percent = percent
    if (kind in {"camera_above_content", "camera_below_content", "two_speakers_stacked"}
            and (item.get("kind") == "stacked" or (item.get("kind") in {"picture_in_picture", "split_screen"} and percent is not None))
            and not correction.get("subject_regions") and type(measured) is int and 18 <= measured <= 82):
        lower, upper = ((10, 75) if kind == "camera_above_content" else
                        (25, 90) if kind == "camera_below_content" else (50, 50))
        if lower <= measured <= upper:
            top_percent = measured
    return {"kind": kind, "top_percent": top_percent}
