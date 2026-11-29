"""Conservative, shared FFmpeg thread limits for Clippy's desktop runtime.

The policy limits decoder, filter, and (for libx264) encoder worker pools. It
does not change codecs, presets, CRF, pixel formats, filters, timestamps, or
stream mapping. Every FFmpeg invocation should pass through this module or
through gpu_decode.run(), which normalizes both GPU and CPU retry commands.
"""
from __future__ import annotations

import atexit
import ntpath
import os
import subprocess
import threading
from collections.abc import Sequence
from typing import Any


_DEFAULT_CLIP_WORKERS = 6
_MAX_AUTO_THREADS = 2
_LOG_LOCK = threading.Lock()
_LOG_STATS = {
    "policy_logged": False,
    "commands_seen": 0,
    "commands_limited": 0,
    "decoder_limits_added": 0,
    "decoder_limits_preserved": 0,
    "filter_limits_added": 0,
    "complex_filter_limits_added": 0,
    "encoder_limits_requested": 0,
}


def _desktop_mode_enabled() -> bool:
    value = os.environ.get("CLIPPY_DESKTOP_MODE", "").strip().lower()
    return value in {"1", "true", "yes"}


def _policy_details() -> tuple[int, str, int, int]:
    """Return (limit, source, logical CPUs, clip workers) for diagnostics."""
    logical_cpus = os.cpu_count() or 4
    try:
        workers = max(1, int(os.environ.get("CLIP_WORKERS", str(_DEFAULT_CLIP_WORKERS))))
    except (TypeError, ValueError):
        workers = _DEFAULT_CLIP_WORKERS

    override = os.environ.get("FFMPEG_THREADS")
    if override is not None:
        try:
            value = int(override.strip())
        except (TypeError, ValueError):
            value = -1
        if value == 0:
            return 0, "override-disabled", logical_cpus, workers
        if value > 0:
            return min(value, 64), "override", logical_cpus, workers
        invalid_override = True
    else:
        invalid_override = False

    if not _desktop_mode_enabled():
        source = "invalid-override-non-desktop" if invalid_override else "non-desktop-disabled"
        return 0, source, logical_cpus, workers

    automatic = max(1, min(_MAX_AUTO_THREADS, logical_cpus // (workers * 2)))
    source = "auto-invalid-override" if invalid_override else "auto"
    return automatic, source, logical_cpus, workers


def ffmpeg_thread_limit() -> int:
    """Return the configured per-pool limit, or 0 when limits are disabled.

    FFMPEG_THREADS remains the explicit override:
      - unset: auto limit in the packaged desktop runtime only
      - positive integer: use that limit in any runtime
      - 0: disable the limits, preserving the historical behavior

    The desktop default divides logical processors by twice the configured
    clip-worker count and clamps the per-pool value to 1-2. Since each FFmpeg
    process can have several active pools and multiple clip workers overlap,
    this is a conservative per-pool guardrail, not a hard system-wide CPU quota.
    """
    return _policy_details()[0]


def _log_policy_once() -> None:
    limit, source, logical_cpus, workers = _policy_details()
    with _LOG_LOCK:
        if _LOG_STATS["policy_logged"]:
            return
        _LOG_STATS["policy_logged"] = True
    print(
        "[ffmpeg-threads] policy "
        f"mode={'desktop' if _desktop_mode_enabled() else 'non-desktop'} "
        f"source={source} threads={limit} "
        f"logical_cpus={logical_cpus} clip_workers={workers} "
        "scope=video-decoder+filters+desktop-libx264-encoder",
        flush=True,
    )


def _log_command_result(*, inputs: int, decoder_added: int,
                        decoder_preserved: int, filter_added: bool,
                        complex_filter_added: bool, limit: int) -> None:
    with _LOG_LOCK:
        _LOG_STATS["commands_seen"] += 1
        command_number = _LOG_STATS["commands_seen"]
        if limit > 0 and (
            decoder_added or decoder_preserved or filter_added or complex_filter_added
        ):
            _LOG_STATS["commands_limited"] += 1
        _LOG_STATS["decoder_limits_added"] += decoder_added
        _LOG_STATS["decoder_limits_preserved"] += decoder_preserved
        _LOG_STATS["filter_limits_added"] += int(filter_added)
        _LOG_STATS["complex_filter_limits_added"] += int(complex_filter_added)
        should_log = command_number <= 3 or command_number % 50 == 0

    # No command arguments, media paths, filter text, or user data are logged.
    if should_log:
        print(
            "[ffmpeg-threads] command "
            f"number={command_number} inputs={inputs} limit={limit} "
            f"decoder_added={decoder_added} decoder_preserved={decoder_preserved} "
            f"filter_added={int(filter_added)} "
            f"complex_filter_added={int(complex_filter_added)}",
            flush=True,
        )


def _log_encoder_limit(requested: bool, threads: int) -> None:
    with _LOG_LOCK:
        _LOG_STATS["encoder_limits_requested"] += int(requested)
        count = _LOG_STATS["encoder_limits_requested"]
    if requested:
        _log_policy_once()
        if count == 1 or count % 50 == 0:
            print(
                f"[ffmpeg-threads] encoder kind=libx264 scope=video threads={threads}",
                flush=True,
            )


def _log_summary() -> None:
    with _LOG_LOCK:
        if not _LOG_STATS["commands_seen"] and not _LOG_STATS["encoder_limits_requested"]:
            return
        snapshot = dict(_LOG_STATS)
    print(
        "[ffmpeg-threads] summary "
        + " ".join(f"{key}={value}" for key, value in snapshot.items()
                   if key != "policy_logged"),
        flush=True,
    )


atexit.register(_log_summary)


def _as_text(value: Any) -> str:
    return os.fsdecode(value)


def _flag_like(command: Sequence[Any], value: str) -> Any:
    """Match bytes argv (used by the editor's Unicode-safe launch path)."""
    if command and isinstance(command[0], bytes):
        return value.encode("ascii")
    return value


def prepare_ffmpeg_command(command: Sequence[Any]) -> list[Any]:
    """Apply decoder and filter limits to an FFmpeg argv without shell parsing.

    A separate decoder limit is placed immediately before every \`-i\`.
    Filter limits are global and added once. Existing caller-specified thread
    flags are respected. FFprobe and non-FFmpeg commands are returned as-is.
    """
    argv = list(command)
    if not argv:
        return argv

    executable = ntpath.basename(_as_text(argv[0])).lower()
    if executable not in {"ffmpeg", "ffmpeg.exe"}:
        return argv

    threads, _, _, _ = _policy_details()
    flag = lambda item: _flag_like(argv, item)
    existing_flags = {_as_text(item) for item in argv}
    filter_added = threads > 0 and "-filter_threads" not in existing_flags
    complex_filter_added = threads > 0 and "-filter_complex_threads" not in existing_flags
    additions: list[Any] = []
    if filter_added:
        additions.extend((flag("-filter_threads"), flag(str(threads))))
    if complex_filter_added:
        additions.extend((flag("-filter_complex_threads"), flag(str(threads))))
    if additions:
        argv[1:1] = additions

    # Input codec options apply to the immediately following input. Track the
    # options since the previous -i so an explicit per-input -threads wins.
    normalized: list[Any] = [argv[0]]
    pending_input_options: list[str] = []
    inputs = 0
    decoder_added = 0
    decoder_preserved = 0
    for item in argv[1:]:
        text = _as_text(item)
        if text == "-i":
            inputs += 1
            if threads > 0:
                if "-threads" not in pending_input_options and "-threads:v" not in pending_input_options:
                    normalized.extend((flag("-threads:v"), flag(str(threads))))
                    decoder_added += 1
                else:
                    decoder_preserved += 1
            normalized.append(item)
            pending_input_options = []
        else:
            normalized.append(item)
            pending_input_options.append(text)

    _log_policy_once()
    _log_command_result(
        inputs=inputs,
        decoder_added=decoder_added,
        decoder_preserved=decoder_preserved,
        filter_added=filter_added,
        complex_filter_added=complex_filter_added,
        limit=threads,
    )
    return normalized


def encoder_thread_args() -> list[str]:
    """Limit software video encoding in desktop mode only.

    Container deployments may already use FFMPEG_THREADS for the existing
    decoder/filter wrapper. Do not silently change their encoder scheduling.
    """
    if not _desktop_mode_enabled():
        _log_encoder_limit(False, 0)
        return []
    threads = ffmpeg_thread_limit()
    enabled = threads > 0
    _log_policy_once()
    _log_encoder_limit(enabled, threads)
    return ["-threads:v", str(threads)] if enabled else []


def run_ffmpeg(command: Sequence[Any], *args: Any, **kwargs: Any) -> subprocess.CompletedProcess:
    """Run an FFmpeg command with the shared thread policy."""
    return subprocess.run(prepare_ffmpeg_command(command), *args, **kwargs)


def popen_ffmpeg(command: Sequence[Any], *args: Any, **kwargs: Any) -> subprocess.Popen:
    """Start an FFmpeg process with the shared thread policy."""
    return subprocess.Popen(prepare_ffmpeg_command(command), *args, **kwargs)


