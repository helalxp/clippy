"""Durable local workbench jobs for reference-video analysis.

The store persists job state outside OUTPUT_DIR so normal output retention cannot
delete in-progress or completed reference analyses. Analysis itself is executed
by the API worker in a background thread.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .analysis import (
    ReferenceAnalysisCancelled,
    ReferenceAnalysisError,
    analyze_reference_video,
)
from .providers.reference_video import (
    DEFAULT_REFERENCE_GEMINI_MODEL,
    GeminiReferenceAnalyzer,
    GeminiReferenceAnalysisError,
)

_JOB_ID = re.compile(r"^tjob_[a-f0-9]{32}$")
_ALLOWED_SUFFIXES = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}
_LOCKS_GUARD = threading.Lock()
_LOCKS: dict[str, threading.RLock] = {}
logger = logging.getLogger("clippy.template_analysis")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_filename(value: str) -> str:
    name = re.split(r"[\\/]", str(value or "reference.mp4"))[-1]
    name = re.sub(r"[\x00-\x1f]", "_", name)
    return (name.strip(" .") or "reference.mp4")[:240]


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


class AnalysisJobStore:
    """Atomic JSON job manifests plus per-job source and evidence directories."""

    def __init__(self, root: str | Path):
        raw = Path(root).expanduser()
        raw.mkdir(parents=True, exist_ok=True)
        if raw.is_symlink():
            raise ValueError("template analysis root cannot be a symbolic link")
        self.root = raw.resolve(strict=True)
        self.jobs_root = self.root / "jobs"
        self.incoming_root = self.root / ".incoming"
        self.jobs_root.mkdir(mode=0o700, exist_ok=True)
        self.incoming_root.mkdir(mode=0o700, exist_ok=True)
        for directory in (self.jobs_root, self.incoming_root):
            if directory.is_symlink() or not directory.resolve().is_relative_to(self.root):
                raise ValueError("template analysis storage directory is unsafe")

    @classmethod
    def _lock(cls, key: str) -> threading.RLock:
        with _LOCKS_GUARD:
            return _LOCKS.setdefault(key, threading.RLock())

    def _job_dir(self, job_id: str) -> Path:
        if not isinstance(job_id, str) or not _JOB_ID.fullmatch(job_id):
            raise ValueError("invalid template analysis job id")
        path = self.jobs_root / job_id
        if path.is_symlink() or not path.resolve().is_relative_to(self.jobs_root):
            raise ValueError("template analysis job path is unsafe")
        return path

    def _manifest_path(self, job_id: str) -> Path:
        return self._job_dir(job_id) / "job.json"

    @staticmethod
    def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(
            prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(payload, stream, ensure_ascii=False, indent=2, allow_nan=False)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_name, path)
        except Exception:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise

    def new_upload_path(self, suffix: str) -> Path:
        suffix = str(suffix or "").lower()
        if suffix not in _ALLOWED_SUFFIXES:
            raise ValueError("unsupported reference video format")
        return self.incoming_root / f"upload_{uuid.uuid4().hex}{suffix}"

    def create(
        self,
        staged_path: str | Path,
        *,
        original_filename: str,
        name: str = "",
        category: str = "Uncategorized",
        gemini_consent: bool = False,
    ) -> dict[str, Any]:
        staged = Path(staged_path)
        if staged.is_symlink() or not staged.is_file():
            raise ValueError("staged reference upload is missing or unsafe")
        if staged.parent.resolve() != self.incoming_root.resolve():
            raise ValueError("staged reference upload is outside the incoming directory")
        suffix = staged.suffix.lower()
        if suffix not in _ALLOWED_SUFFIXES:
            raise ValueError("unsupported reference video format")
        size = staged.stat().st_size
        if size <= 0:
            raise ValueError("reference video is empty")

        job_id = f"tjob_{uuid.uuid4().hex}"
        directory = self._job_dir(job_id)
        directory.mkdir(mode=0o700)
        source_name = f"source{suffix}"
        source_target = directory / source_name
        try:
            os.replace(staged, source_target)
            payload = {
                "id": job_id,
                "schema_version": 1,
                "name": (str(name or "").strip()[:120] or Path(_safe_filename(original_filename)).stem or "Reference analysis"),
                "category": (str(category or "").strip()[:80] or "Uncategorized"),
                "original_filename": _safe_filename(original_filename),
                "source_file": source_name,
                "source_size_bytes": size,
                "source_sha256": _hash_file(source_target),
                "gemini_consent": bool(gemini_consent),
                "status": "queued",
                "stage": "queued",
                "progress": 0,
                "cancel_requested": False,
                "ai_status": "pending" if gemini_consent else "not_consented",
                "ai_error": None,
                "error": None,
                "created_at": _now(),
                "updated_at": _now(),
                "completed_at": None,
            }
            self._atomic_json(self._manifest_path(job_id), payload)
            return payload
        except Exception:
            shutil.rmtree(directory, ignore_errors=True)
            raise

    def get(self, job_id: str) -> dict[str, Any]:
        path = self._manifest_path(job_id)
        with self._lock(str(path.parent)):
            if path.is_symlink() or not path.is_file():
                raise FileNotFoundError(job_id)
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise ValueError("template analysis job manifest is corrupt") from exc
        if payload.get("id") != job_id:
            raise ValueError("template analysis job id does not match its manifest")
        return payload

    def update(self, job_id: str, **changes: Any) -> dict[str, Any]:
        allowed = {
            "status", "stage", "progress", "cancel_requested", "ai_status",
            "ai_error", "error", "completed_at", "retry_ai_only",
        }
        if set(changes) - allowed:
            raise ValueError("unsupported template analysis job field")
        path = self._manifest_path(job_id)
        with self._lock(str(path.parent)):
            if path.is_symlink() or not path.is_file():
                raise FileNotFoundError(job_id)
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload.update(changes)
            payload["updated_at"] = _now()
            self._atomic_json(path, payload)
            return payload

    def save_report(self, job_id: str, report: dict[str, Any]) -> None:
        directory = self._job_dir(job_id)
        path = directory / "report.json"
        with self._lock(str(directory)):
            self.get(job_id)
            if path.is_symlink():
                raise ValueError("analysis report path cannot be a symbolic link")
            self._atomic_json(path, report)

    def get_report(self, job_id: str) -> dict[str, Any] | None:
        path = self._job_dir(job_id) / "report.json"
        if path.is_symlink() or not path.is_file():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError("template analysis report is corrupt") from exc

    def source_path(self, job_id: str) -> Path:
        payload = self.get(job_id)
        source_name = payload.get("source_file")
        if not isinstance(source_name, str) or not re.fullmatch(
            r"source\.(?:mp4|mov|mkv|webm|m4v|avi)", source_name
        ):
            raise ValueError("reference source manifest path is unsafe")
        directory = self._job_dir(job_id).resolve(strict=True)
        path = directory / source_name
        if path.is_symlink() or not path.is_file():
            raise FileNotFoundError("reference source is no longer available")
        if not path.resolve(strict=True).is_relative_to(directory):
            raise ValueError("reference source path escapes its job directory")
        return path

    def evidence_path(self, job_id: str, asset_id: str) -> Path:
        if not re.fullmatch(r"reference_frame_[0-9]{3}", str(asset_id or "")):
            raise ValueError("invalid reference evidence asset id")
        path = self._job_dir(job_id) / "evidence" / f"frame_{asset_id.rsplit('_', 1)[1]}_" 
        directory = path.parent
        if directory.is_symlink() or not directory.is_dir():
            raise FileNotFoundError(asset_id)
        matches = list(directory.glob(f"{path.name}*.png"))
        if len(matches) != 1 or matches[0].is_symlink() or not matches[0].is_file():
            raise FileNotFoundError(asset_id)
        return matches[0]

    def get_review(self, job_id: str) -> dict[str, Any]:
        """Read and validate human-review decisions kept separately from the AI report."""
        from .reviews import ReviewDocument

        directory = self._job_dir(job_id)
        with self._lock(str(directory)):
            self.get(job_id)
            path = directory / "review.json"
            if path.is_symlink():
                raise ValueError("template review path cannot be a symbolic link")
            if not path.exists():
                return ReviewDocument(job_id=job_id).model_dump(mode="json")
            if not path.is_file():
                raise ValueError("template review path is not a file")
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                document = ReviewDocument.model_validate(payload)
            except Exception as exc:
                raise ValueError(f"template review document is invalid: {exc}") from exc
            if document.job_id != job_id:
                raise ValueError("template review job id does not match its directory")
            return document.model_dump(mode="json")

    def record_review(self, job_id: str, item: dict[str, Any]) -> dict[str, Any]:
        """Validate and atomically upsert one decision by finding type and ID."""
        from .reviews import ReviewDocument, ReviewItem

        directory = self._job_dir(job_id)
        try:
            reviewed_item = ReviewItem.model_validate(item)
        except Exception as exc:
            raise ValueError(f"template review item is invalid: {exc}") from exc

        with self._lock(str(directory)):
            self.get(job_id)
            path = directory / "review.json"
            if path.is_symlink():
                raise ValueError("template review path cannot be a symbolic link")
            if path.exists():
                if not path.is_file():
                    raise ValueError("template review path is not a file")
                try:
                    raw = json.loads(path.read_text(encoding="utf-8"))
                    document = ReviewDocument.model_validate(raw)
                except Exception as exc:
                    raise ValueError(f"template review document is invalid: {exc}") from exc
                if document.job_id != job_id:
                    raise ValueError("template review job id does not match its directory")
            else:
                document = ReviewDocument(job_id=job_id)

            payload = document.model_dump(mode="python")
            key = (reviewed_item.target_type, reviewed_item.target_id)
            matches = [
                index for index, current in enumerate(payload["items"])
                if (current.get("target_type"), current.get("target_id")) == key
            ]
            if len(matches) > 1:
                raise ValueError("template review document contains duplicate finding decisions")
            item_payload = reviewed_item.model_dump(mode="json")
            if matches:
                payload["items"][matches[0]] = item_payload
            else:
                payload["items"].append(item_payload)
            payload["updated_at"] = _now()
            validated = ReviewDocument.model_validate(payload)
            self._atomic_json(path, validated.model_dump(mode="json"))
            return validated.model_dump(mode="json")

    def choose_composition(self, job_id: str, composition_id: str) -> dict[str, Any]:
        """Save an explicit layout choice without rejecting other measured layouts."""
        from .reviews import ReviewDocument

        directory = self._job_dir(job_id)
        with self._lock(str(directory)):
            if self.get(job_id).get("status") in {"queued", "running"}:
                raise ValueError("Wait for the analysis before choosing a layout.")
            report = self.get_report(job_id) or {}
            choices = ((report.get("ai_report") or {}).get("compositions") or [])
            if not any(choice["id"] == composition_id for choice in choices):
                raise KeyError("This layout is no longer in the analysis.")
            payload = self.get_review(job_id)
            if any(x["target_type"] == "compositions" and x["target_id"] == composition_id
                   and x["decision"] == "rejected" for x in payload["items"]):
                raise ValueError("This layout was rejected in Evidence.")
            payload.update(preferred_composition_id=composition_id, layout=None, updated_at=_now())
            document = ReviewDocument.model_validate(payload).model_dump(mode="json")
            self._atomic_json(directory / "review.json", document)
            return document

    def choose_catalog_layout(self, job_id: str, layout: dict[str, Any] | None) -> dict[str, Any]:
        from .reviews import CatalogLayout, ReviewDocument

        selected = CatalogLayout.model_validate(layout) if layout is not None else None
        directory = self._job_dir(job_id)
        with self._lock(str(directory)):
            if self.get(job_id).get("status") in {"queued", "running"}:
                raise ValueError("Wait for the analysis before choosing a layout.")
            payload = self.get_review(job_id)
            payload.update(layout=selected.model_dump(mode="json") if selected else None, updated_at=_now())
            document = ReviewDocument.model_validate(payload).model_dump(mode="json")
            self._atomic_json(directory / "review.json", document)
            return document

    def list(self) -> list[dict[str, Any]]:
        jobs: list[dict[str, Any]] = []
        for directory in self.jobs_root.iterdir():
            if directory.is_symlink() or not directory.is_dir() or not _JOB_ID.fullmatch(directory.name):
                continue
            try:
                jobs.append(self.get(directory.name))
            except (OSError, ValueError):
                logger.warning(
                    "Skipping unreadable reference-analysis job manifest: job_id=%s",
                    directory.name,
                    exc_info=True,
                )
                continue
        return sorted(jobs, key=lambda item: item.get("created_at", ""), reverse=True)

    def delete(self, job_id: str) -> None:
        """Remove a terminal analysis job and all retained source/evidence assets."""
        directory = self._job_dir(job_id)
        with self._lock(str(directory)):
            if directory.is_symlink() or not directory.is_dir():
                raise FileNotFoundError(job_id)
            manifest = directory / "job.json"
            if manifest.is_symlink() or not manifest.is_file():
                raise ValueError("template analysis job manifest is missing or unsafe")
            try:
                payload = json.loads(manifest.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise ValueError("template analysis job manifest is corrupt") from exc
            if payload.get("id") != job_id:
                raise ValueError("template analysis job id does not match its directory")
            if payload.get("status") not in {"completed", "partial", "failed", "cancelled"}:
                raise ValueError("analysis jobs can only be deleted after they reach a terminal state")
            shutil.rmtree(directory)

    def queue_ai_retry(self, job_id: str) -> dict[str, Any]:
        """Queue a retry on the same report, without changing its saved evidence."""
        with self._lock(str(self._job_dir(job_id))):
            job = self.get(job_id)
            if not job.get("gemini_consent"):
                raise ValueError("This report was not authorized for Gemini analysis.")
            if (job.get("status") not in {"partial", "cancelled"}
                or job.get("ai_status") not in {"failed", "partial", "cancelled"}):
                raise ValueError("Only an incomplete AI analysis can be retried.")
            report = self.get_report(job_id)
            if not report or not report.get("deterministic", {}).get("samples"):
                raise ValueError("No saved local analysis is available to retry.")
            return self.update(job_id, status="queued", stage="queued", progress=85,
                               retry_ai_only=True, cancel_requested=False,
                               ai_status="pending", ai_error=None, error=None, completed_at=None)

    def request_cancel(self, job_id: str) -> dict[str, Any]:
        """Set cancellation under the same lock used by terminal finalization."""
        path = self._manifest_path(job_id)
        with self._lock(str(path.parent)):
            if path.is_symlink() or not path.is_file():
                raise FileNotFoundError(job_id)
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise ValueError("template analysis job manifest is corrupt") from exc
            if payload.get("id") != job_id:
                raise ValueError("template analysis job id does not match its manifest")
            if payload.get("status") in {"completed", "partial", "failed", "cancelled"}:
                return payload
            payload.update(
                cancel_requested=True,
                stage="cancelling",
                updated_at=_now(),
            )
            self._atomic_json(path, payload)
            return payload

    def finish(
        self,
        job_id: str,
        report: dict[str, Any],
        *,
        status: str,
        ai_status: str,
        ai_error: str | None = None,
    ) -> dict[str, Any]:
        """Atomically persist the final report and honor any concurrent cancel."""
        if status not in {"completed", "partial", "cancelled"}:
            raise ValueError("invalid terminal analysis status")
        if ai_status not in {"complete", "partial", "failed", "not_consented", "cancelled"}:
            raise ValueError("invalid terminal AI status")
        path = self._manifest_path(job_id)
        with self._lock(str(path.parent)):
            if path.is_symlink() or not path.is_file():
                raise FileNotFoundError(job_id)
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise ValueError("template analysis job manifest is corrupt") from exc
            if payload.get("id") != job_id:
                raise ValueError("template analysis job id does not match its manifest")

            final_report = dict(report)
            if payload.get("cancel_requested"):
                status = "cancelled"
                ai_status = "cancelled"
                ai_error = "Cancellation was requested while the analysis job was finalizing."
                if payload.get("retry_ai_only"):
                    previous = self.get_report(job_id)
                    if previous is not None:
                        final_report = previous
                else:
                    final_report["ai_report"] = None
                final_report["ai_status"] = "cancelled"
                final_report["ai_error"] = ai_error
            else:
                final_report["ai_status"] = ai_status
                final_report["ai_error"] = ai_error
                if ai_status not in {"complete", "partial"} and not payload.get("retry_ai_only"):
                    final_report["ai_report"] = None

            report_path = self._job_dir(job_id) / "report.json"
            if report_path.is_symlink():
                raise ValueError("analysis report path cannot be a symbolic link")
            self._atomic_json(report_path, final_report)

            payload.update(
                status=status,
                stage="cancelled" if status == "cancelled" else "complete",
                retry_ai_only=False,
                progress=100,
                ai_status=ai_status,
                ai_error=ai_error,
                error=None,
                completed_at=_now(),
                updated_at=_now(),
            )
            self._atomic_json(path, payload)
            return payload

    def is_cancel_requested(self, job_id: str) -> bool:
        return bool(self.get(job_id).get("cancel_requested"))

    def recover_interrupted(self) -> list[str]:
        """Re-queue interrupted work without resurrecting explicit cancellations."""
        resumed: list[str] = []
        for item in self.list():
            status = item.get("status")
            if status not in {"running", "queued"}:
                continue
            if item.get("cancel_requested"):
                report = self.get_report(item["id"])
                if report is not None:
                    report["ai_status"] = "cancelled"
                    report["ai_error"] = "The job was cancelled before the previous Clippy session shut down."
                    if not item.get("retry_ai_only"):
                        report["ai_report"] = None
                    self.save_report(item["id"], report)
                self.update(
                    item["id"],
                    status="cancelled",
                    stage="cancelled",
                    ai_status="cancelled",
                    ai_error="The job was cancelled before the previous Clippy session shut down.",
                    completed_at=_now(),
                )
                continue
            if status == "running":
                self.update(
                    item["id"], status="queued", stage="queued", progress=0,
                    cancel_requested=False,
                )
            resumed.append(item["id"])
        return resumed


def _add_local_font_matches(report, store, job_id):
    """Use an already-installed classifier; local matching never downloads a model."""
    if not report.get('ai_report'):
        return
    try:
        from clippy_local_models import models_root
        from .font_classifier import local_font_matches
        report['local_font_matches'] = local_font_matches(
            report['ai_report'], store, job_id, models_root() / 'font-classifier')
    except Exception:
        logger.warning('Local font matching unavailable for job %s', job_id, exc_info=True)


def execute_reference_analysis_job(
    store: AnalysisJobStore,
    job_id: str,
    *,
    analyzer_factory=None,
) -> None:
    """Run deterministic FFmpeg analysis then optional Gemini interpretation."""
    from .analysis import analyze_reference_video

    item = store.get(job_id)
    if item.get("retry_ai_only"):
        _execute_ai_retry(store, job_id, analyzer_factory=analyzer_factory)
        return
    if item.get("cancel_requested"):
        store.update(
            job_id,
            status="cancelled",
            stage="cancelled",
            progress=100,
            ai_status="cancelled",
            ai_error="Cancellation was requested before analysis began.",
            completed_at=_now(),
        )
        return
    source_path = store.source_path(job_id)
    job_directory = store._job_dir(job_id).resolve(strict=True)
    evidence_dir = job_directory / "evidence"
    if evidence_dir.is_symlink():
        raise ValueError("reference evidence directory cannot be a symbolic link")
    if evidence_dir.exists():
        if not evidence_dir.is_dir() or not evidence_dir.resolve(strict=True).is_relative_to(job_directory):
            raise ValueError("reference evidence directory is unsafe")
        # Replay from the retained source and remove only this job's derived
        # evidence so stale frame names cannot break a recovered attempt.
        shutil.rmtree(evidence_dir)
    evidence_dir.mkdir(mode=0o700, exist_ok=True)
    logger.info("Reference-analysis attempt started: job_id=%s gemini_consent=%s", job_id, bool(item.get("gemini_consent")))

    def cancelled() -> bool:
        return store.is_cancel_requested(job_id)

    last_logged_stage = None

    def progress(stage: str, fraction: float) -> None:
        nonlocal last_logged_stage
        current = store.get(job_id)
        if current.get("cancel_requested"):
            raise ReferenceAnalysisCancelled("reference analysis was cancelled")
        if stage != last_logged_stage:
            logger.info("Reference-analysis stage started: job_id=%s stage=%s", job_id, stage)
            last_logged_stage = stage
        store.update(
            job_id,
            status="running",
            stage=stage,
            progress=max(1, min(85, int(round(fraction * 85)))),
        )

    try:
        store.update(job_id, status="running", stage="probing", progress=1)
        analysis_result = analyze_reference_video(
            source_path,
            evidence_dir,
            progress_callback=progress,
            cancel_check=cancelled,
        )
        if cancelled():
            raise ReferenceAnalysisCancelled("reference analysis was cancelled")

        _, assets = analysis_result.to_template_parts()
        deterministic = {
            "technical": analysis_result.probe.to_dict(),
            "scene_boundaries_seconds": list(analysis_result.scene_boundaries_seconds),
            "scene_boundaries_ms": [
                int(round(value * 1000)) for value in analysis_result.scene_boundaries_seconds
            ],
            "samples": [
                {
                    "asset_id": asset.id,
                    "timestamp_ms": asset.source_timestamp_ms,
                    "width": asset.width,
                    "height": asset.height,
                    "sha256": asset.sha256,
                    "size_bytes": asset.size_bytes,
                }
                for asset in assets
            ],
            "visual_measurements": [
                measurement.to_dict() for measurement in analysis_result.visual_measurements
            ],
            "coverage": analysis_result.coverage,
            "status": analysis_result.status,
            "limitations": list(analysis_result.limitations) + (
                ["Audio content and audio-editing treatment are not analyzed in this visual-analysis milestone; only audio stream metadata is measured."]
                if getattr(analysis_result.probe, "has_audio", False) else []
            ),
        }

        try:
            from .layout_measurement import horizontal_boundary

            boundary = horizontal_boundary(getattr(analysis_result, "samples", ()), evidence_dir)
            if boundary is not None:
                deterministic["horizontal_boundary"] = boundary
        except (OSError, ValueError, ImportError):
            # The optional measurement must not fail otherwise useful analysis.
            logger.warning("Local layout measurement unavailable: job_id=%s", job_id, exc_info=True)

        ai_status = "pending" if item.get("gemini_consent") else "not_consented"
        ai_error = None
        report = {
            "schema_version": 1,
            "deterministic": deterministic,
            "ai_status": ai_status,
            "ai_error": None,
            "ai_report": None,
        }
        # Persist the deterministic work before making an optional network call.
        # Cancelling or losing Gemini must not discard the local analysis.
        store.save_report(job_id, report)

        if cancelled():
            report["ai_status"] = "cancelled"
            store.finish(
                job_id, report, status="cancelled", ai_status="cancelled",
                ai_error="Cancellation was requested before visual interpretation began.",
            )
            return

        ai_report = None
        if item.get("gemini_consent"):
            store.update(job_id, stage="gemini_interpretation", progress=88, ai_status="running")
            # Use the canonical assets returned above for metrics. Keeping
            # instrumentation on this stable boundary avoids requiring test
            # doubles (or future result adapters) to expose internal samples.
            evidence_bytes = sum(int(asset.size_bytes) for asset in assets)
            logger.info(
                "Gemini reference interpretation started: job_id=%s model=%s frame_count=%s evidence_bytes=%s",
                job_id, os.environ.get("GEMINI_MODEL") or DEFAULT_REFERENCE_GEMINI_MODEL,
                len(assets), evidence_bytes,
            )
            try:
                analyzer = (
                    analyzer_factory(consent_confirmed=True)
                    if analyzer_factory is not None
                    else GeminiReferenceAnalyzer(consent_confirmed=True)
                )
                ai_report = analyzer.analyze(
                    analysis_result, str(evidence_dir), cancel_check=cancelled,
                ).model_dump(mode="json")
                ai_status = "complete"
                logger.info("Gemini reference interpretation completed: job_id=%s", job_id)
            except ReferenceAnalysisCancelled:
                report["ai_status"] = "cancelled"
                store.finish(
                    job_id, report, status="cancelled", ai_status="cancelled",
                    ai_error="Cancellation was requested during visual interpretation.",
                )
                return
            except GeminiReferenceAnalysisError as exc:
                logger.warning("Gemini reference interpretation incomplete: job_id=%s", job_id, exc_info=True)
                ai_status = "failed"
                report["ai_completed_passes"] = list(exc.completed_passes)
                if exc.partial_report is not None:
                    ai_report = exc.partial_report.model_dump(mode="json")
                    ai_status = "partial"
                ai_error = str(exc)[:1000]
            except Exception as exc:
                logger.exception("Gemini reference interpretation failed: job_id=%s", job_id)
                ai_status = "failed"
                ai_error = f"{type(exc).__name__}: {str(exc)[:1000]}"

        # finish() and request_cancel() serialize on the same manifest lock.
        # A cancel arriving during the provider request or finalization wins.
        final_status = "completed" if ai_status == "complete" else "partial"
        report["ai_status"] = ai_status
        report["ai_error"] = ai_error
        report["ai_report"] = ai_report
        _add_local_font_matches(report, store, job_id)
        finished = store.finish(
            job_id, report, status=final_status,
            ai_status=ai_status, ai_error=ai_error,
        )
        logger.info("Reference-analysis job finished: job_id=%s status=%s ai_status=%s", job_id, finished.get("status"), finished.get("ai_status"))
    except ReferenceAnalysisCancelled:
        logger.info("Reference-analysis job cancelled: job_id=%s", job_id)
        store.update(
            job_id,
            status="cancelled",
            stage="cancelled",
            progress=100,
            ai_status="cancelled",
            ai_error="Analysis was cancelled before completion.",
            completed_at=_now(),
        )
    except Exception as exc:
        logger.exception("Reference analysis job failed: job_id=%s", job_id)
        store.update(
            job_id, status="failed", stage="failed",
            error=f"{type(exc).__name__}: {str(exc)[:1500]}",
            completed_at=_now(),
        )


def _saved_local_result(store: AnalysisJobStore, job_id: str, local: dict):
    """Recreate the provider input from the same persisted frames, never reprobe."""
    from .analysis import FrameSample, MediaProbe, ReferenceAnalysisResult
    from .visuals import ColorShare, FrameVisualMeasurement

    facts = dict(local["technical"])
    facts["source_fingerprint"] = facts["source_fingerprint"].removeprefix("sha256:")
    facts["other_stream_types"] = tuple(facts.get("other_stream_types", ()))
    samples = []
    for index, asset in enumerate(local["samples"], 1):
        asset_id = asset["asset_id"]
        if asset_id != f"reference_frame_{index:03d}":
            raise ValueError("saved evidence frame IDs are not sequential")
        path = store.evidence_path(job_id, asset_id)
        samples.append(FrameSample(timestamp_ms=asset["timestamp_ms"], relative_path=path.name,
                                   sha256=asset["sha256"], size_bytes=asset["size_bytes"],
                                   width=asset["width"], height=asset["height"]))
    measurements = tuple(
        FrameVisualMeasurement(**{**row, "dominant_colors": tuple(ColorShare(**color)
                                                                 for color in row["dominant_colors"])})
        for row in local.get("visual_measurements", ())
    )
    return ReferenceAnalysisResult(
        probe=MediaProbe(**facts), samples=tuple(samples),
        scene_boundaries_seconds=tuple(local.get("scene_boundaries_seconds", ())),
        coverage=local["coverage"], limitations=tuple(local["limitations"]),
        status=local["status"], visual_measurements=measurements,
    )


def _execute_ai_retry(store: AnalysisJobStore, job_id: str, *, analyzer_factory=None) -> None:
    report = store.get_report(job_id)
    if not report:
        raise ValueError("saved local analysis is unavailable")
    prior = report.get("ai_report") or None
    completed = report.get("ai_completed_passes")
    if completed is None and prior:
        # Legacy reports predate checkpoints. Only trust an explicitly named
        # failed pass, from the earlier sequential provider implementation.
        note = report.get("ai_error") or ""
        completed = []
        for label in ("composition and palette", "text and graphics", "motion and timing"):
            if label in note and "could not verify" not in note and "No " not in note:
                labels = ("composition and palette", "text and graphics", "motion and timing")
                completed = list(labels[:labels.index(label)])
                break

    review = store.get_review(job_id)
    if prior and (review.get("preferred_composition_id") or any(
        row.get("target_type") == "compositions" for row in review["items"]
    )):
        completed = set(completed or ()) | {"composition and palette"}

    cancelled = lambda: store.is_cancel_requested(job_id)
    store.update(job_id, status="running", stage="gemini_interpretation", progress=88, ai_status="running")
    ai_status, error = "complete", None
    try:
        if cancelled():
            raise ReferenceAnalysisCancelled("cancelled before Gemini retry")
        result = _saved_local_result(store, job_id, report["deterministic"])
        factory = analyzer_factory or GeminiReferenceAnalyzer
        analyzer = factory(consent_confirmed=True)
        output = analyzer.analyze(result, str(store._job_dir(job_id) / "evidence"),
                                  cancel_check=cancelled, resume_report=prior,
                                  completed_passes=completed or ())
        report["ai_report"] = output.model_dump(mode="json")
        report.pop("ai_completed_passes", None)
    except ReferenceAnalysisCancelled:
        store.finish(job_id, report, status="cancelled", ai_status="cancelled",
                     ai_error="The AI retry was cancelled. Previous results were kept.")
        return
    except GeminiReferenceAnalysisError as exc:
        logger.warning("Gemini-only retry incomplete: job_id=%s", job_id, exc_info=True)
        if exc.partial_report is not None:
            report["ai_report"] = exc.partial_report.model_dump(mode="json")
            report["ai_completed_passes"] = list(exc.completed_passes)
        ai_status = "partial" if report.get("ai_report") else "failed"
        error = str(exc)[:1000]
    except Exception:
        logger.exception("Gemini-only retry could not reuse saved evidence: job_id=%s", job_id)
        ai_status = "partial" if report.get("ai_report") else "failed"
        error = "Clippy could not reuse the saved evidence. See backend.log for details."
    _add_local_font_matches(report, store, job_id)
    store.finish(job_id, report, status="completed" if ai_status == "complete" else "partial",
                 ai_status=ai_status, ai_error=error)
