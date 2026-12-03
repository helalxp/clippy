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
DEFAULT_REFERENCE_GEMINI_MODEL = "gemini-3.5-flash-lite"


class GeminiReferenceAnalysisError(RuntimeError):
    partial_report: ReferenceStyleReport | None = None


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
    if fields is not None:
        schema["properties"] = {key: value for key, value in schema["properties"].items() if key in fields}
        if "required" in schema:
            schema["required"] = [key for key in schema["required"] if key in fields]
    return types.Schema.model_validate(schema)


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
        _, assets = result.to_template_parts()
        supplied = {(frame.asset_id, frame.timestamp_ms) for frame in supplied_frames}
        frames = [
            {
                "asset_id": asset.id,
                "timestamp_ms": asset.source_timestamp_ms,
                "width": asset.width,
                "height": asset.height,
            }
            for asset in assets
            if (asset.id, asset.source_timestamp_ms) in supplied
        ]
        timestamps = {frame.timestamp_ms for frame in supplied_frames}
        measurements = [item.to_dict() for item in result.visual_measurements if item.timestamp_ms in timestamps]
        return (
            "You are a forensic short-form video editor analyzing a FINISHED reference video. "
            "Describe the editing and graphic treatment visible in the supplied sampled frames. "
            "Return a JSON object containing findings, not the schema itself.\n\n"
            "Evidence rules:\n"
            "- Every finding must cite exact supplied asset_id and timestamp_ms pairs.\n"
            "- Do not invent unseen events, exact durations, or hidden transitions. If timing "
            "cannot be established from sampled frames, leave time fields null or describe it as unknown.\n"
            "- A frame sample is evidence of appearance at that instant, not proof that an element "
            "is continuously visible between samples.\n"
            "- Bounding boxes are estimates in normalized source-frame coordinates (0..1), with "
            "origin at top-left. For every box (including each subject region), divide horizontal "
            "pixel positions and widths by frame width, and vertical positions and heights by frame "
            "height. Example: y=280 px on a 1024 px frame is y=0.2734. Never output pixel values "
            "for box coordinates. Include boxes only when visible.\n"
            "- Font names are visual candidates, NOT verified font identification. Give a short "
            "ranked candidate list and explain the visual basis. Use no candidate when uncertain.\n"
            "- Estimate typography, alignment, fill, outline, shadow, backing, line count and "
            "placement. Separate visually observed facts from uncertain interpretation in notes.\n"
            "- Identify scene content and editorial purpose at a broad level; do not identify "
            "real people or guess private attributes.\n"
            "- Identify visible motion/effects and transition types only when evidence supports them.\n"
            "- Describe background treatment explicitly: original footage, blurred duplicate, solid fill, gradient, image/video background, or unknown.\n"
            "- Describe composition explicitly: subject framing, split/stacked/screen/picture-in-picture arrangements, with normalized subject-region boxes where visible.\n"
            "- For text, report entrance/reveal animation only when sampled evidence supports it; otherwise use unknown.\n"
            "- For each palette color, provide a valid hex value, a visual role (background/accent/caption/hook/overlay/dominant/other), confidence and frame evidence.\n"
            "- Omit absent properties. Never fill a field with a guess to satisfy the schema.\n"
            "- Keep IDs stable and unique within each list. Use concise, useful descriptions.\n\n"
            "- If you provide any summary, visual_identity, editorial_style or overall_pacing conclusion, cite its supporting frames in overview_evidence. Do not provide unsupported global conclusions.\n"
            "- Do not return audio_treatment; audio is outside this visual analysis.\n\n"
            "- For every time-bounded text, effect or scene finding, cited frame timestamps must fall inside the claimed interval.\n"
            "- A transition timestamp must fall between its cited surrounding frames. If only one frame supports a transition, use that exact timestamp.\n\n"
            f"VIDEO FACTS:\n{json.dumps(result.probe.to_dict(), sort_keys=True)}\n\n"
            f"DETERMINISTIC CUT CANDIDATES (seconds):\n{json.dumps(list(result.scene_boundaries_seconds))}\n\n"
            f"SUPPLIED FRAMES (only valid evidence references):\n{json.dumps(frames, sort_keys=True)}\n\n"
            f"DETERMINISTIC PIXEL MEASUREMENTS (do not call these semantic detections):\n"
            f"{json.dumps(measurements, sort_keys=True)}\n\n"
            f"ANALYSIS LIMITATIONS:\n{json.dumps(list(result.limitations))}"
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

    def analyze(self, result: ReferenceAnalysisResult, evidence_root: str, *, cancel_check=None) -> ReferenceStyleReport:
        try:
            from google.genai import errors, types
            from ..interpretation import _load_interpretation_frames, _selected_indices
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

        passes = (
            ("composition and palette", ("schema_version", "summary", "visual_identity", "editorial_style", "overall_pacing", "overview_evidence", "color_palette", "backgrounds", "compositions", "limitations")),
            ("text and graphics", ("text_regions", "graphic_overlays")),
            ("motion and timing", ("effects", "transitions", "scenes")),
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
            "frame dimensions from 0 to 1; do not use pixel coordinates. Return only the "
            "corrected findings with supplied evidence, and omit uncertain boxes."
        )
        for limit in range(max(1, len(frames)), 0, -1):
            supplied = [frames[i] for i in _selected_indices(len(frames), limit)]
            labels = [
                f"Evidence frame asset_id={frame.asset_id}; timestamp_ms={frame.timestamp_ms}"
                for frame in supplied
            ]
            prompt = self._prompt(result, supplied)
            prompts = [
                prompt + f"\n\nAnalyze only {label}; return only fields in this pass's schema. Do not repeat metadata or findings for another pass. If this pass has no findings, return {{}}.\nJSON schema:\n" + schema
                for (label, _), schema in zip(passes, schemas)
            ]
            image_and_label_bytes = sum(
                4 * ((len(frame.image_bytes) + 2) // 3) + len(json.dumps(label)) + 512
                for frame, label in zip(supplied, labels)
            )
            if image_and_label_bytes + max(len(json.dumps(p + box_correction)) for p in prompts) + 4096 <= 20_000_000:
                break
        else:
            raise GeminiReferenceAnalysisError("No sampled frame fits Gemini's inline request limit.")

        parts = []
        for frame, label in zip(supplied, labels):
            parts.append(types.Part.from_text(text=label))
            parts.append(types.Part.from_bytes(data=frame.image_bytes, mime_type=frame.media_type))
        allowed = [EvidenceFrame(asset_id=frame.asset_id, timestamp_ms=frame.timestamp_ms) for frame in supplied]
        config = types.GenerateContentConfig(response_mime_type="application/json", temperature=0.1)
        combined = {}
        try:
            for (label, fields), prompt in zip(passes, prompts):
                for correction_attempt in range(2):
                    try:
                        response = self._generate_with_retry(
                            contents=[*parts, types.Part.from_text(text=prompt + (box_correction if correction_attempt else ""))],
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
                        validated = ReferenceStyleReport.model_validate(payload)
                        validate_report_evidence(validated, allowed)
                        combined.update(payload)
                        break
                    except ValidationError as exc:
                        invalid_box = any(
                            error["type"] in {"greater_than", "greater_than_equal", "less_than", "less_than_equal"}
                            and ("box" in error["loc"] or "subject_regions" in error["loc"])
                            for error in exc.errors(include_url=False, include_context=False, include_input=False)
                        )
                        if invalid_box:
                            if not correction_attempt:
                                logger.warning("Gemini %s returned an invalid box; requesting one correction", label)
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
            report = ReferenceStyleReport.model_validate(combined)
            if self._has_findings(report):
                exc.partial_report = report
            raise

        report = ReferenceStyleReport.model_validate(combined)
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
