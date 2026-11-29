"""Conservative, shared FFmpeg thread limits for Clippy's desktop runtime.

The policy limits decoder, filter, and (for libx264) encoder worker pools. It
does not change codecs, presets, CRF, pixel formats, filters, timestamps, or
stream mapping. Every FFmpeg invocation should pass through this module or
through gpu_decode.run(), which normalizes both GPU and CPU retry commands.
"""
from __future__ import annotations

import ntpath
import os
import subprocess
from collections.abc import Sequence
from typing import Any


_DEFAULT_CLIP_WORKERS = 6
_MAX_AUTO_THREADS = 2


def ffmpeg_thread_limit() -> int:
    """Return the configured per-pool limit, or 0 when limits are disabled.

    FFMPEG_THREADS remains the explicit override:
      - unset: auto limit in the packaged desktop runtime only
      - positive integer: use that limit in any runtime
      - 0: disable the limits, preserving the historical behavior

    The desktop default reserves roughly half the logical CPU capacity for
    foreground work by dividing logical processors across twice the configured
    clip-worker count. The automatic per-pool value is deliberately capped at
    two; this is a guardrail, not a claim that FFmpeg can never saturate a PC.
    """
    override = os.environ.get("FFMPEG_THREADS")
    if override is not None:
        try:
            value = int(override.strip())
        except (TypeError, ValueError):
            value = -1
        if value == 0:
            return 0
        if value > 0:
            return min(value, 64)

    desktop_mode = os.environ.get("CLIPPY_DESKTOP_MODE", "").strip().lower()
    if desktop_mode not in {"1", "true", "yes"}:
        return 0

    try:
        workers = int(os.environ.get("CLIP_WORKERS", str(_DEFAULT_CLIP_WORKERS)))
    except (TypeError, ValueError):
        workers = _DEFAULT_CLIP_WORKERS
    workers = max(1, workers)

    logical_cpus = os.cpu_count() or 4
    return max(1, min(_MAX_AUTO_THREADS, logical_cpus // (workers * 2)))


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

    threads = ffmpeg_thread_limit()
    if threads <= 0:
        return argv

    value = str(threads)
    flag = lambda item: _flag_like(argv, item)
    additions: list[Any] = []
    existing_flags = {_as_text(item) for item in argv}
    if "-filter_threads" not in existing_flags:
        additions.extend((flag("-filter_threads"), flag(value)))
    if "-filter_complex_threads" not in existing_flags:
        additions.extend((flag("-filter_complex_threads"), flag(value)))
    if additions:
        argv[1:1] = additions

    # Input codec options apply to the immediately following input. Track the
    # options since the previous -i so an explicit per-input -threads wins.
    normalized: list[Any] = [argv[0]]
    pending_input_options: list[str] = []
    for item in argv[1:]:
        text = _as_text(item)
        if text == "-i":
            if "-threads" not in pending_input_options and "-threads:v" not in pending_input_options:
                normalized.extend((flag("-threads:v"), flag(value)))
            normalized.append(item)
            pending_input_options = []
        else:
            normalized.append(item)
            pending_input_options.append(text)

    return normalized


def encoder_thread_args() -> list[str]:
    """Return the libx264 output-thread option, or an empty list when disabled."""
    threads = ffmpeg_thread_limit()
    return ["-threads:v", str(threads)] if threads > 0 else []


def run_ffmpeg(command: Sequence[Any], *args: Any, **kwargs: Any) -> subprocess.CompletedProcess:
    """Run an FFmpeg command with the shared thread policy."""
    return subprocess.run(prepare_ffmpeg_command(command), *args, **kwargs)


def popen_ffmpeg(command: Sequence[Any], *args: Any, **kwargs: Any) -> subprocess.Popen:
    """Start an FFmpeg process with the shared thread policy."""
    return subprocess.Popen(prepare_ffmpeg_command(command), *args, **kwargs)


def check_output_ffmpeg(command: Sequence[Any], *args: Any, **kwargs: Any) -> Any:
    """Run FFmpeg and return stdout, matching subprocess.check_output semantics."""
    return subprocess.check_output(prepare_ffmpeg_command(command), *args, **kwargs)
