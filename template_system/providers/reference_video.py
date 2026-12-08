"""Gemini visual interpreter for bounded reference-video evidence frames."""
from __future__ import annotations

import json
import logging
import os
import time

from pydantic import ValidationError

from ..reference_report import EvidenceFrame, ReferenceStyleReport, validate_report_evidence
from ..analysis import ReferenceAnalysisCancelled, ReferenceAnalysisResult

logger = logging.getLogger("clippy.template_analysis")
metrics_logger = logging.getLogger("uvicorn.error").getChild("clippy.template_analysis")
DEFAULT_REFERENCE_GEMINI_MODEL = "gemini-3.5-flash-lite"


class GeminiReferenceAnalysisError(RuntimeError):
    partial_report: ReferenceStyleReport | None = None
    completed_passes: tuple[str, ...] = ()


def _gemini_report_schema(fields=None):
    """Simplify the Gemini schema while keeping strict local validation.

    Keep the local report model strict; only the schema sent to Gemini is
    relaxed. The response is always validated against ReferenceStyleReport.
    """
    from google.genai import types
    from google.genai._transformers import t_schema

    schema = t_schema(None, ReferenceStyleReport).model_dump(by_alias=True, exclude_none=True)

    def remove_unsupported(value):
        if isinstance(value, dict):
            return {
                key: remove_unsupported(item)
                for key, item in value.items()
                if key not in {
                    "additionalProperties", "additional_properties", "minItems", "maxItems",
                    "min_items", "max_items", "minimum", "maximum", "pattern",
                    "minLength", "maxLength", "min_length", "max_length",
                }
            }
        if isinstance(value, list):
            return [remove_unsupported(item) for item in value]
        return value

    schema = remove_unsupported(schema)

    def advertise_frame_ids_only(node):
        if isinstance(node, dict):
            properties = node.get("properties", {})
            if "asset_id" in properties and "timestamp_ms" in properties:
                properties.pop("timestamp_ms")
                if "required" in node:
                    node["required"] = [k for k in node["required"] if k != "timestamp_ms"]
            for child in node.values():
                advertise_frame_ids_only(child)
        elif isinstance(node, list):
            for child in node:
                advertise_frame_ids_only(child)

    advertise_frame_ids_only(schema)
    if fields is not None:
        schema["properties"] = {key: value for key, value in schema["properties"].items() if key in fields}
        if "required" in schema:
            schema["required"] = [key for key in schema["required"] if key in fields]
    return types.Schema.model_validate(schema)


def _resolve_response_evidence(payload, frame_times):
    """Resolve exact supplied frame IDs; never pick a replacement by timestamp."""
    def resolve(citations):
        if not isinstance(citations, list) or not 1 <= len(citations) <= 12:
            return None
        resolved = []
        for citation in citations:
            if not isinstance(citation, dict) or citation.keys() - {"asset_id", "timestamp_ms"}:
                return None
            asset_id = citation.get("asset_id")
            if not isinstance(asset_id, str) or asset_id not in frame_times:
                return None
            resolved.append({"asset_id": asset_id, "timestamp_ms": frame_times[asset_id]})
        return resolved

    dropped = 0
    overview_fields = ("summary", "visual_identity", "editorial_style", "overall_pacing")
    if payload.get("overview_evidence") or any(
        payload.get(key) not in (None, "", "unknown") for key in overview_fields
    ):
        overview = resolve(payload.get("overview_evidence"))
        if overview is None:
            for key in (*overview_fields, "overview_evidence"):
                payload.pop(key, None)
            dropped += 1
        else:
            payload["overview_evidence"] = overview

    for section in (
        "color_palette", "backgrounds", "compositions", "text_regions",
        "graphic_overlays", "effects", "transitions", "scenes",
    ):
        findings = payload.get(section)
        if not isinstance(findings, list):
            continue
        supported = []
        for finding in findings:
            if not isinstance(finding, dict):
                supported.append(finding)  # Let the existing report schema reject a malformed object.
                continue
            citations = resolve(finding.get("evidence"))
            if citations is None:
                dropped += 1
            else:
                supported.append({**finding, "evidence": citations})
        payload[section] = supported
    return dropped


def _keep_temporally_supported_findings(payload, cut_candidates):
    """Never promote a single still or a gap between samples to a timed edit."""
    for text in payload.get("text_regions", []):
        times = sorted({item["timestamp_ms"] for item in text["evidence"]})
        close_sequence = any(times[i+2] - times[i] <= 500 for i in range(max(0, len(times)-2)))
        if text.get("animation") not in (None, "none", "unknown") and not close_sequence:
            text["animation"] = "unknown"
            text.pop("animation_notes", None)

    def can_classify(transition):
        kind = transition["kind"]
        times = sorted({item["timestamp_ms"] for item in transition["evidence"]})
        at = transition["at_ms"]
        if not times or not times[0] <= at <= times[-1]:
            return False
        if kind == "uncertain":
            return True
        if len(times) < 2 or not times[0] < at < times[-1]:
            return False
        if kind == "cut":
            return (times[-1] - times[0] <= 500
                    and any(abs(at - t*1000) <= 250 for t in cut_candidates))
        return len(times) >= 3 and times[-1] - times[0] <= 1000

    if "transitions" in payload:
        payload["transitions"] = [t for t in payload["transitions"] if can_classify(t)]


def _merge_pass_findings(previous, current):
    """Retain validated findings across a correction, replacing matching IDs."""
    merged = dict(previous)
    for field, value in current.items():
        if field not in {"compositions", "text_regions", "graphic_overlays"} or not isinstance(value, list):
            merged[field] = value
            continue
        old = list(merged.get(field) or [])
        incoming_ids = {row.get("id") for row in value if isinstance(row, dict) and row.get("id")}
        merged[field] = [row for row in old if not isinstance(row, dict) or row.get("id") not in incoming_ids] + value
    return merged


def _valid_findings_without_bad_boxes(payload, errors, allowed, cut_candidates):
    """Drop whole findings with invalid boxes; never repair or guess coordinates."""
    bad = {}
    box_types = {"greater_than", "greater_than_equal", "less_than", "less_than_equal", "normalized_box_overflow"}
    for error in errors:
        loc = error["loc"]
        if (error["type"] not in box_types or len(loc) < 3 or not isinstance(loc[1], int)
                or loc[0] not in {"compositions", "text_regions", "graphic_overlays"}
                or not ("box" in loc or "subject_regions" in loc)):
            return None
        bad.setdefault(loc[0], set()).add(loc[1])
    if not bad:
        return None
    valid = {field: ([item for i, item in enumerate(value) if i not in bad[field]]
                     if field in bad else value) for field, value in payload.items()}
    ReferenceStyleReport.model_validate(valid)
    _keep_temporally_supported_findings(valid, cut_candidates)
    validate_report_evidence(ReferenceStyleReport.model_validate(valid), allowed)
    return valid


class GeminiReferenceAnalyzer:
    """Analyze sampled frames only; the original video is never uploaded."""

    def __init__(
        self, *, client=None, api_key: str | None = None,
        model: str | None = None, consent_confirmed: bool = False,
    ):
        if consent_confirmed is not True:
            raise GeminiReferenceAnalysisError(
                "explicit consent is required before sending sampled frames to Google"
            )
        self.model = model or os.environ.get("GEMINI_MODEL") or DEFAULT_REFERENCE_GEMINI_MODEL
        if client is not None:
            self.client = client
            return
        key = api_key or os.environ.get("GEMINI_API_KEY")
        if not key:
            raise GeminiReferenceAnalysisError(
                "GEMINI_API_KEY is required for visual reference analysis"
            )
        try:
            from google import genai
        except ImportError as exc:
            raise GeminiReferenceAnalysisError("google-genai is not installed") from exc
        self.client = genai.Client(api_key=key)

    @staticmethod
    def _prompt(result: ReferenceAnalysisResult, supplied_frames) -> str:
        frames = [
            {"asset_id": frame.asset_id, "timestamp_ms": frame.timestamp_ms}
            for frame in supplied_frames
        ]
        return (
            "Analyze this finished reference for a Clippy render template. Return findings as JSON. "
            "Cite only supplied asset IDs in evidence; Clippy inserts timestamps. "
            "Every box must use normalized source-frame fractions, origin top left, and fit inside 0..1. "
            "Do not guess exact timing; omit absent or uncertain findings. "
            "Ignore introductions, branded endings, watermarks and gameplay HUD. "
            "Do not describe grading, transitions, effects, pacing, or irrelevant graphics. "
            "Use unique finding IDs and concise findings backed by visible evidence. "
            f"Supplied frames: {json.dumps(frames)}"
        )

    def _generate_with_retry(self, *, contents, config, cancel_check=None):
        """Retry only temporary Gemini server errors, without switching models."""
        from google.genai import errors

        for attempt in range(3):
            if cancel_check and cancel_check():
                raise ReferenceAnalysisCancelled("reference analysis was cancelled")
            try:
                return self.client.models.generate_content(
                    model=self.model, contents=contents, config=config,
                )
            except errors.ServerError as exc:
                if exc.code not in (502, 503, 504) or attempt == 2:
                    raise
                logger.warning("Gemini temporarily unavailable; retrying attempt %s of 3", attempt + 2)
                # Short waits let a user cancellation stop retries promptly.
                for _ in range((2 ** (attempt + 1)) * 4):
                    if cancel_check and cancel_check():
                        raise ReferenceAnalysisCancelled("reference analysis was cancelled")
                    time.sleep(0.25)

    def analyze(self, result: ReferenceAnalysisResult, evidence_root: str, *, cancel_check=None, resume_report=None, completed_passes=()) -> ReferenceStyleReport:
        try:
            from google.genai import errors, types
            from ..interpretation import _load_interpretation_frames
        except ImportError as exc:
            raise GeminiReferenceAnalysisError(
                "google-genai dependencies are unavailable"
            ) from exc

        _, assets = result.to_template_parts()
        try:
            frames = _load_interpretation_frames(
                result.samples, assets, evidence_root,
                max_frames=24,
                max_frame_bytes=12 * 1024 * 1024,
                max_total_bytes=64 * 1024 * 1024,
            )
        except Exception as exc:
            raise GeminiReferenceAnalysisError(
                f"Could not prepare bounded visual evidence: {exc}"
            ) from exc

        from ..layout_measurement import horizontal_boundary
        try:
            boundary = horizontal_boundary(result.samples, evidence_root) or {}
        except (OSError, TypeError, ValueError):
            boundary = {}
        stable = set(boundary.get("supporting_asset_ids", ()))
        main_frames = [frame for frame in frames if frame.asset_id in stable]
        # Preserve the full sample when geometry cannot establish a dominant stack.
        if len(main_frames) >= 4:
            frames = main_frames

        passes = (
            # Keep legacy pass IDs so existing partial jobs still resume.
            ("composition and palette", ("schema_version", "summary", "overview_evidence", "compositions", "limitations")),
            ("text and graphics", ("text_regions",)),
        )
        schemas = [
            json.dumps(_gemini_report_schema(fields).model_dump(by_alias=True, exclude_none=True),
                       separators=(",", ":"))
            for _, fields in passes
        ]

        # Gemini's inline limit is 20 MB for the entire request. Account for JSON
        # escaping and base64 expansion before sending; reserve space for the
        # SDK's JSON envelope, configuration and each part's metadata.
        box_correction = (
            "\n\nCorrect this pass: normalize x, y, width, and height to fractions of "
            "frame dimensions from 0 to 1; do not use pixel coordinates. Ensure x+width<=1 and y+height<=1. Return only the "
            "corrected findings with supplied evidence, and omit uncertain boxes."
        )
        json_correction = (
            "\n\nReturn exactly one compact, valid JSON object. Double-quote property names. "
            "Do not include markdown, comments, or trailing commas. Omit uncertain or repetitive findings."
        )
        config = types.GenerateContentConfig(response_mime_type="application/json", temperature=0.1)
        done = set(completed_passes)
        prior = resume_report or {}
        combined = {key: value for key, value in prior.items()
                    if key in ReferenceStyleReport.model_fields}
        dropped_findings = 0
        unresolved_boxes = 0
        try:
            for (label, fields), schema in zip(passes, schemas):
                if label in done:
                    continue
                salvaged = {field: combined[field] for field in fields
                            if field in {"compositions", "text_regions", "graphic_overlays"} and field in combined}
                pending_box_ids = set()
                from ..evidence_selection import select_frames, PASS_LIMITS
                for limit in range(min(PASS_LIMITS[label], len(frames)), 0, -1):
                    supplied = select_frames(frames, label, limit, getattr(result, 'scene_boundaries_seconds', ()))
                    labels = [f"Evidence frame asset_id={frame.asset_id}; timestamp_ms={frame.timestamp_ms}"
                              for frame in supplied]
                    prompt = (self._prompt(result, supplied)
                              + ("\n\nReport one dominant layout using only catalog_kind values in the schema. "
                                  "A streamer webcam above gameplay is camera_above_content, not a podcast. "
                                  "Specify what is in each panel and cite at least two visible samples. "
                                  "Only report full-width panel bounds when visible; never guess a ratio."
                                  if label == "composition and palette" else
                                  "\n\nPrioritize spoken-dialogue captions, including subtitles found on the seam. "
                                  "Track changing dialogue text across frames rather than titles or HUD. Report one "
                                  "finding per caption style with tight boxes, normalized position and size, actual "
                                  "base fill, outline and alignment. Give up to two visually plausible fonts, not "
                                  "an exact identification, and omit names when uncertain. A separate opening hook "
                                  "is optional only when high-confidence and visibly independent of dialogue. "
                                  "Do not transcribe reference words. Omit timing and animation unless evidenced.")
                              + "\nReturn only fields in this pass. If none apply, return {}.\nJSON schema:\n" + schema)
                    image_bytes = sum(4 * ((len(frame.image_bytes) + 2) // 3) + len(json.dumps(text)) + 512
                                      for frame, text in zip(supplied, labels))
                    prompt_bytes = max(len(json.dumps(prompt + correction))
                                       for correction in (box_correction, json_correction))
                    if image_bytes + prompt_bytes + 4096 <= 20_000_000:
                        break
                else:
                    raise GeminiReferenceAnalysisError("No sampled frame fits Gemini's inline request limit.")
                parts = []
                for frame, text in zip(supplied, labels):
                    parts.append(types.Part.from_text(text=text))
                    parts.append(types.Part.from_bytes(data=frame.image_bytes, mime_type=frame.media_type))
                allowed = [EvidenceFrame(asset_id=frame.asset_id, timestamp_ms=frame.timestamp_ms) for frame in supplied]
                frame_times = {frame.asset_id: frame.timestamp_ms for frame in allowed}
                metrics_logger.info("Gemini %s submitted evidence selection: frames=%d", label, len(supplied))
                correction = ""
                for correction_attempt in range(2):
                    try:
                        response = self._generate_with_retry(
                            contents=[*parts, types.Part.from_text(text=prompt + correction)],
                            config=config, cancel_check=cancel_check,
                        )
                    except ReferenceAnalysisCancelled:
                        raise
                    except errors.ServerError as exc:
                        if exc.code in (502, 503, 504):
                            raise GeminiReferenceAnalysisError(
                                "Gemini is temporarily unavailable after three attempts. "
                                f"The {label} pass did not finish; try again later."
                            ) from exc
                        raise GeminiReferenceAnalysisError(f"Gemini {label} analysis failed: {exc}") from exc
                    except errors.ClientError as exc:
                        if exc.code == 404:
                            raise GeminiReferenceAnalysisError(
                                f"Gemini model {self.model!r} returned 404 during {label} analysis. "
                                "The model or another requested resource was not found; check model "
                                "availability and access for this API key. Local analysis was saved."
                            ) from exc
                        raise GeminiReferenceAnalysisError(f"Gemini {label} analysis failed: {exc}") from exc
                    except Exception as exc:
                        raise GeminiReferenceAnalysisError(f"Gemini {label} analysis failed: {exc}") from exc

                    usage = getattr(response, "usage_metadata", None)
                    if usage is not None:
                        metrics_logger.info("Gemini %s usage: input=%s output=%s thought=%s", label,
                                    getattr(usage, "prompt_token_count", None),
                                    getattr(usage, "candidates_token_count", None),
                                    getattr(usage, "thoughts_token_count", None))
                    try:
                        parsed = getattr(response, "parsed", None)
                        if parsed is not None:
                            payload = parsed.model_dump(exclude_unset=True) if hasattr(parsed, "model_dump") else parsed
                        else:
                            response_text = getattr(response, "text", None)
                            if not response_text or len(response_text.encode("utf-8")) > 2 * 1024 * 1024:
                                raise ValueError("empty or oversized response")
                            payload = json.loads(response_text)
                        if not isinstance(payload, dict):
                            raise ValueError("response must be a JSON object")
                        received = set(payload)
                        unexpected = received.difference(fields)
                        if unexpected:
                            if unexpected.difference(ReferenceStyleReport.model_fields) or received == unexpected:
                                raise ValueError("response contains fields outside this analysis pass")
                            # A pass may echo known metadata or other sections. They
                            # cannot overwrite findings validated by another pass.
                            logger.warning("Ignoring out-of-pass fields in Gemini %s: %s", label, sorted(unexpected))
                            payload = {key: value for key, value in payload.items() if key in fields}
                        if label == "text and graphics" and isinstance(payload.get("text_regions"), list):
                            payload["text_regions"] = [region for region in payload["text_regions"]
                                                       if isinstance(region, dict) and (
                                                           region.get("role") == "caption" or
                                                           (region.get("role") == "hook" and region.get("confidence") == "high")
                                                       )]
                        for region in payload.get("text_regions", []):
                            if isinstance(region, dict) and isinstance(region.get("typography"), dict):
                                typography = region["typography"]
                                if typography.get("outline_strength") == "thick":
                                    typography["outline_strength"] = "heavy"
                        discarded = _resolve_response_evidence(payload, frame_times)
                        ReferenceStyleReport.model_validate(payload)
                        _keep_temporally_supported_findings(payload, getattr(result, "scene_boundaries_seconds", ()))
                        validate_report_evidence(ReferenceStyleReport.model_validate(payload), allowed)
                        if discarded:
                            logger.warning("Gemini %s: discarded %d finding(s) with unverifiable frame IDs", label, discarded)
                            dropped_findings += discarded
                        corrected_ids = {(field, item.get("id")) for field in ("compositions", "text_regions", "graphic_overlays")
                                         for item in payload.get(field, []) if isinstance(item, dict) and item.get("id")}
                        unresolved = pending_box_ids - corrected_ids
                        unresolved_boxes += len(unresolved)
                        payload = _merge_pass_findings(salvaged, payload)
                        for field in fields:
                            combined.pop(field, None)
                        combined.update(payload)
                        if not discarded and not unresolved:
                            done.add(label)
                        break
                    except json.JSONDecodeError as exc:
                        if not correction_attempt:
                            logger.warning("Gemini %s returned malformed JSON; requesting one correction", label)
                            correction = json_correction
                            continue
                        raise GeminiReferenceAnalysisError(
                            f"Gemini {label} response does not match the report schema: invalid JSON after one correction. "
                            "Earlier findings were kept if available."
                        ) from exc
                    except ValidationError as exc:
                        invalid_box = any(
                            error["type"] in {"greater_than", "greater_than_equal", "less_than", "less_than_equal", "normalized_box_overflow"}
                            and ("box" in error["loc"] or "subject_regions" in error["loc"])
                            for error in exc.errors(include_url=False, include_context=False, include_input=False)
                        )
                        if invalid_box:
                            for error in exc.errors(include_url=False, include_context=False, include_input=False):
                                loc = error["loc"]
                                if len(loc) >= 3 and isinstance(loc[1], int) and loc[0] in {"compositions", "text_regions", "graphic_overlays"} and ("box" in loc or "subject_regions" in loc):
                                    rows = payload.get(loc[0], [])
                                    if isinstance(rows, list) and loc[1] < len(rows) and isinstance(rows[loc[1]], dict):
                                        pending_box_ids.add((loc[0], rows[loc[1]].get("id") or f"__missing_{loc[1]}"))
                            try:
                                valid = _valid_findings_without_bad_boxes(
                                    payload, exc.errors(include_url=False, include_context=False, include_input=False),
                                    allowed, getattr(result, "scene_boundaries_seconds", ()),
                                )
                                if valid is not None:
                                    salvaged = _merge_pass_findings(salvaged, valid)
                                    combined.update(salvaged)
                            except (ValueError, KeyError, TypeError):
                                logger.warning("Gemini %s contained other invalid findings; keeping earlier results", label)
                            if not correction_attempt:
                                logger.warning("Gemini %s returned an invalid box; requesting one correction", label)
                                correction = box_correction
                                continue
                            raise GeminiReferenceAnalysisError(
                                f"Gemini {label} returned out-of-bounds boxes after one correction. "
                                "Earlier findings were kept if available."
                            ) from exc
                        raise GeminiReferenceAnalysisError(
                            f"Gemini {label} response does not match the report schema: {exc}"
                        ) from exc
                    except Exception as exc:
                        raise GeminiReferenceAnalysisError(
                            f"Gemini {label} response does not match the report schema: {exc}"
                        ) from exc

        except GeminiReferenceAnalysisError as exc:
            exc.completed_passes = tuple(label for label, _ in passes if label in done)
            report = ReferenceStyleReport.model_validate(combined)
            if self._has_findings(report):
                exc.partial_report = report
            raise

        report = ReferenceStyleReport.model_validate(combined)
        if unresolved_boxes:
            exc = GeminiReferenceAnalysisError(
                f"Gemini left {unresolved_boxes} out-of-bounds finding(s) uncorrected; valid findings were kept."
            )
            exc.completed_passes = tuple(label for label, _ in passes if label in done)
            if self._has_findings(report):
                exc.partial_report = report
            raise exc
        if dropped_findings:
            exc = GeminiReferenceAnalysisError(
                f"Clippy could not verify the evidence for {dropped_findings} AI finding(s) and left them out."
            )
            exc.completed_passes = tuple(label for label, _ in passes if label in done)
            if self._has_findings(report):
                exc.partial_report = report
            raise exc
        if not self._has_findings(report):
            raise GeminiReferenceAnalysisError(
                "Gemini returned no evidence-backed findings. The local analysis was saved."
            )
        return report

    @staticmethod
    def _has_findings(report: ReferenceStyleReport) -> bool:
        return bool(
            report.summary or report.visual_identity or report.editorial_style
            or report.overall_pacing not in {"", "unknown"}
            or report.color_palette or report.backgrounds or report.compositions
            or report.text_regions or report.graphic_overlays or report.effects
            or report.transitions or report.scenes
        )
