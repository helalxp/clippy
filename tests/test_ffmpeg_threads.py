import subprocess

import ffmpeg_threads
import ffmpeg_utils


def _enable_desktop(monkeypatch, *, cpus=16, workers=6):
    monkeypatch.setenv("CLIPPY_DESKTOP_MODE", "1")
    monkeypatch.delenv("FFMPEG_THREADS", raising=False)
    monkeypatch.setenv("CLIP_WORKERS", str(workers))
    monkeypatch.setattr(ffmpeg_threads.os, "cpu_count", lambda: cpus)


def test_thread_policy_is_off_outside_desktop_by_default(monkeypatch):
    monkeypatch.delenv("CLIPPY_DESKTOP_MODE", raising=False)
    monkeypatch.delenv("FFMPEG_THREADS", raising=False)
    assert ffmpeg_threads.ffmpeg_thread_limit() == 0


def test_desktop_default_divides_cpu_budget_across_clip_workers(monkeypatch):
    _enable_desktop(monkeypatch, cpus=16, workers=6)
    assert ffmpeg_threads.ffmpeg_thread_limit() == 1

    _enable_desktop(monkeypatch, cpus=32, workers=6)
    assert ffmpeg_threads.ffmpeg_thread_limit() == 2


def test_explicit_thread_override_takes_precedence(monkeypatch):
    monkeypatch.delenv("CLIPPY_DESKTOP_MODE", raising=False)
    monkeypatch.setenv("FFMPEG_THREADS", "3")
    assert ffmpeg_threads.ffmpeg_thread_limit() == 3


def test_zero_override_disables_thread_limits(monkeypatch):
    _enable_desktop(monkeypatch)
    monkeypatch.setenv("FFMPEG_THREADS", "0")
    assert ffmpeg_threads.ffmpeg_thread_limit() == 0


def test_prepare_adds_decoder_and_filter_limits_for_each_input(monkeypatch):
    monkeypatch.setenv("FFMPEG_THREADS", "2")
    command = [
        "ffmpeg", "-y",
        "-i", "input.mp4",
        "-i", "logo.png",
        "-filter_complex", "[0:v][1:v]overlay",
        "-c:v", "libx264", "out.mp4",
    ]

    assert ffmpeg_threads.prepare_ffmpeg_command(command) == [
        "ffmpeg",
        "-filter_threads", "2",
        "-filter_complex_threads", "2",
        "-y",
        "-threads:v", "2", "-i", "input.mp4",
        "-threads:v", "2", "-i", "logo.png",
        "-filter_complex", "[0:v][1:v]overlay",
        "-c:v", "libx264", "out.mp4",
    ]


def test_prepare_preserves_existing_thread_options(monkeypatch):
    monkeypatch.setenv("FFMPEG_THREADS", "2")
    command = [
        "ffmpeg",
        "-filter_threads", "1",
        "-threads", "5", "-i", "input.mp4",
        "-filter_complex_threads", "1",
        "-i", "logo.png",
        "-threads", "4", "out.mp4",
    ]

    prepared = ffmpeg_threads.prepare_ffmpeg_command(command)
    assert prepared.count("-filter_threads") == 1
    assert prepared.count("-filter_complex_threads") == 1
    assert prepared[prepared.index("-i") - 2:prepared.index("-i")] == ["-threads", "5"]

    second_input = prepared.index("-i", prepared.index("-i") + 1)
    assert prepared[second_input - 2:second_input] == ["-threads:v", "2"]
    assert prepared[-3:] == ["-threads", "4", "out.mp4"]


def test_prepare_ignores_ffprobe_and_non_ffmpeg_commands(monkeypatch):
    monkeypatch.setenv("FFMPEG_THREADS", "2")
    probe = ["ffprobe", "-v", "error", "-i", "input.mp4"]
    other = ["python", "worker.py", "input.mp4"]
    assert ffmpeg_threads.prepare_ffmpeg_command(probe) == probe
    assert ffmpeg_threads.prepare_ffmpeg_command(other) == other


def test_prepare_supports_absolute_windows_executable_and_bytes(monkeypatch):
    monkeypatch.setenv("FFMPEG_THREADS", "1")
    command = [b"C:\\Clippy\\runtime\\ffmpeg\\bin\\ffmpeg.exe", b"-i", b"input.mp4"]
    prepared = ffmpeg_threads.prepare_ffmpeg_command(command)
    assert prepared[:5] == [
        command[0],
        b"-filter_threads", b"1",
        b"-filter_complex_threads", b"1",
    ]
    assert prepared[5:8] == [b"-threads:v", b"1", b"-i"]



def test_x264_encoder_gets_video_thread_cap_but_nvenc_does_not(monkeypatch):
    monkeypatch.setenv("CLIPPY_DESKTOP_MODE", "1")
    monkeypatch.setenv("FFMPEG_THREADS", "2")
    monkeypatch.setenv("FFMPEG_ENCODER", "x264")
    x264_args = ffmpeg_utils.video_encode_args(ffmpeg_utils.QUALITY)
    assert x264_args[-2:] == ["-threads:v", "2"]

    monkeypatch.setenv("FFMPEG_ENCODER", "nvenc")
    monkeypatch.setattr(ffmpeg_utils, "nvenc_available", lambda: True)
    nvenc_args = ffmpeg_utils.video_encode_args(ffmpeg_utils.QUALITY)
    assert "-threads:v" not in nvenc_args



def test_non_desktop_override_keeps_historical_encoder_threading(monkeypatch):
    monkeypatch.delenv("CLIPPY_DESKTOP_MODE", raising=False)
    monkeypatch.setenv("FFMPEG_THREADS", "2")
    monkeypatch.setenv("FFMPEG_ENCODER", "x264")
    assert "-threads:v" not in ffmpeg_utils.video_encode_args(ffmpeg_utils.QUALITY)



def test_prepare_is_idempotent(monkeypatch):
    monkeypatch.setenv("FFMPEG_THREADS", "2")
    command = ["ffmpeg", "-i", "input.mp4", "-f", "null", "-"]
    once = ffmpeg_threads.prepare_ffmpeg_command(command)
    assert ffmpeg_threads.prepare_ffmpeg_command(once) == once


def test_thread_policy_logs_sanitized_settings_and_command_counts(monkeypatch, capsys):
    _enable_desktop(monkeypatch, cpus=16, workers=6)
    monkeypatch.setattr(ffmpeg_threads, "_LOG_STATS", {
        "policy_logged": False,
        "commands_seen": 0,
        "commands_limited": 0,
        "decoder_limits_added": 0,
        "decoder_limits_preserved": 0,
        "filter_limits_added": 0,
        "complex_filter_limits_added": 0,
        "encoder_limits_requested": 0,
    })

    ffmpeg_threads.prepare_ffmpeg_command([
        "C:\\Clippy\\runtime\\ffmpeg.exe",
        "-i", "private-video-name.mp4",
        "-filter_complex", "[0:v]crop=...",
        "output.mp4",
    ])
    output = capsys.readouterr().out

    assert "[ffmpeg-threads] policy mode=desktop source=auto threads=1" in output
    assert "[ffmpeg-threads] command number=1 inputs=1 limit=1 decoder_added=1" in output
    assert "private-video-name.mp4" not in output
    assert "crop=..." not in output

    ffmpeg_threads._log_summary()
    summary = capsys.readouterr().out
    assert "[ffmpeg-threads] summary" in summary
    assert "commands_seen=1" in summary
    assert "commands_limited=1" in summary
    assert "decoder_limits_added=1" in summary


def test_run_ffmpeg_passes_normalized_argv_to_subprocess(monkeypatch):
    monkeypatch.setenv("FFMPEG_THREADS", "2")
    captured = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured["kwargs"] = kwargs
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(ffmpeg_threads.subprocess, "run", fake_run)
    ffmpeg_threads.run_ffmpeg(["ffmpeg", "-i", "input.mp4", "-f", "null", "-"],
                              capture_output=True)
    assert captured["command"][1:5] == [
        "-filter_threads", "2", "-filter_complex_threads", "2"
    ]
    assert captured["kwargs"] == {"capture_output": True}
