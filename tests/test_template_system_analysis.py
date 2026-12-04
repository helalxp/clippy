from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest

import template_system.analysis as analysis_module
from template_system.models import TemplateDocument
from template_system.ingest import cleanup_staged_reference, stage_reference_video
from template_system.storage import LocalTemplateStorage
from template_system.analysis import (
    FrameSample,
    FrameVisualMeasurement,
    MediaProbe,
    ReferenceAnalysisCancelled,
    ReferenceAnalysisError,
    ReferenceAnalysisResult,
    choose_sample_timestamps,
    detect_scene_boundaries,
    extract_sample_frames,
    probe_media,
)


def _probe_payload(*, audio=True, duration="12.5"):
    streams = [{
        "codec_type": "video",
        "codec_name": "h264",
        "width": 1920,
        "height": 1080,
        "avg_frame_rate": "30000/1001",
        "sample_aspect_ratio": "1:1",
        "pix_fmt": "yuv420p",
        "side_data_list": [{"rotation": 90}],
    }]
    if audio:
        streams.append({
            "codec_type": "audio",
            "codec_name": "aac",
            "channels": 2,
            "sample_rate": "48000",
        })
    return {"streams": streams, "format": {"duration": duration}}


def _png(width=320, height=180):
    return (
        b"\x89PNG\r\n\x1a\n"
        + b"\x00\x00\x00\rIHDR"
        + width.to_bytes(4, "big")
        + height.to_bytes(4, "big")
        + b"\x08\x02\x00\x00\x00"
    )


def test_probe_media_returns_stream_facts_and_content_fingerprint(tmp_path, monkeypatch):
    source = tmp_path / "reference.mp4"
    source.write_bytes(b"fixture-video")
    payload = _probe_payload()

    def fake_run(command, **kwargs):
        assert command[0] == "ffprobe"
        return subprocess.CompletedProcess(command, 0, json.dumps(payload), "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = probe_media(source)

    assert result.source_name == "reference.mp4"
    assert result.source_fingerprint == hashlib.sha256(b"fixture-video").hexdigest()
    assert result.duration_seconds == 12.5
    assert (result.width, result.height) == (1920, 1080)
    assert result.frame_rate == pytest.approx(29.97002997)
    assert result.has_audio is True
    assert result.audio_codec == "aac"
    assert result.video_stream_count == 1
    assert result.audio_stream_count == 1
    assert result.other_stream_types == ()
    assert result.rotation_degrees == 90


def test_probe_media_supports_video_without_audio(tmp_path, monkeypatch):
    source = tmp_path / "silent.mp4"
    source.write_bytes(b"video")

    monkeypatch.setattr(subprocess, "run", lambda command, **kwargs:
        subprocess.CompletedProcess(command, 0, json.dumps(_probe_payload(audio=False)), ""))

    result = probe_media(source)
    assert result.has_audio is False
    assert result.audio_codec is None
    assert result.audio_channels is None


def test_probe_rejects_file_without_video_stream(tmp_path, monkeypatch):
    source = tmp_path / "audio.mp4"
    source.write_bytes(b"audio")
    payload = {"streams": [{"codec_type": "audio"}], "format": {"duration": "2"}}
    monkeypatch.setattr(subprocess, "run", lambda command, **kwargs:
        subprocess.CompletedProcess(command, 0, json.dumps(payload), ""))

    with pytest.raises(ReferenceAnalysisError, match="no video stream"):
        probe_media(source)


def test_probe_rejects_invalid_duration(tmp_path, monkeypatch):
    source = tmp_path / "bad.mp4"
    source.write_bytes(b"video")
    monkeypatch.setattr(subprocess, "run", lambda command, **kwargs:
        subprocess.CompletedProcess(command, 0, json.dumps(_probe_payload(duration="NaN")), ""))

    with pytest.raises(ReferenceAnalysisError, match="positive finite"):
        probe_media(source)


def test_probe_rejects_oversized_source(tmp_path):
    source = tmp_path / "large.mp4"
    source.write_bytes(b"12345")

    with pytest.raises(ReferenceAnalysisError, match="size limit"):
        probe_media(source, max_file_size_bytes=4)


def test_probe_rejects_symlink_source(tmp_path):
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    link = tmp_path / "link.mp4"
    try:
        link.symlink_to(source)
    except (OSError, NotImplementedError):
        pytest.skip("file symlinks are unavailable in this environment")

    with pytest.raises(ReferenceAnalysisError, match="symbolic link"):
        probe_media(link)


def test_scene_detection_parses_and_bounds_cut_timestamps(tmp_path, monkeypatch):
    source = tmp_path / "reference.mp4"
    source.write_bytes(b"video")
    stderr = (
        "[Parsed_showinfo] n:0 pts_time:0.000\n"
        "[Parsed_showinfo] n:1 pts_time:2.500\n"
        "[Parsed_showinfo] n:2 pts_time:2.520\n"
        "[Parsed_showinfo] n:3 pts_time:8.000\n"
        "[Parsed_showinfo] n:4 pts_time:12.500\n"
    )
    monkeypatch.setattr(subprocess, "run", lambda command, **kwargs:
        subprocess.CompletedProcess(command, 0, b"", stderr))

    assert detect_scene_boundaries(source, 12.5) == [2.5, 8.0]


def test_scene_detection_reports_ffmpeg_failure(tmp_path, monkeypatch):
    source = tmp_path / "reference.mp4"
    source.write_bytes(b"video")
    monkeypatch.setattr(subprocess, "run", lambda command, **kwargs:
        subprocess.CompletedProcess(command, 1, b"", b"decode error"))

    with pytest.raises(ReferenceAnalysisError, match="decode error"):
        detect_scene_boundaries(source, 12.5)


def test_choose_samples_uses_uniform_bounded_fallback():
    samples = choose_sample_timestamps(60, [], max_samples=6)

    assert len(samples) == 6
    assert samples[0] <= 1.0
    assert samples[-1] >= 50.0


def test_samples_opening_and_both_sides_of_cut_without_losing_broad_coverage():
    samples = choose_sample_timestamps(60, [20, 20, 20.0], max_samples=12)
    assert samples == choose_sample_timestamps(60, [20], max_samples=12)
    assert len(samples) <= 12
    assert samples == sorted(samples)
    assert len({round(value * 1000) for value in samples}) == len(samples)
    assert samples[0] <= 1.0
    assert any(19.7 <= value < 20 for value in samples)
    assert any(20 < value <= 20.3 for value in samples)
    assert any(value >= 50 for value in samples)


def test_short_reference_samples_have_distinct_millisecond_timestamps():
    samples = choose_sample_timestamps(0.01, [0.005, 0.005], max_samples=24)
    assert samples
    assert len(samples) <= 24
    assert all(0 < value < 0.01 for value in samples)
    assert len({round(value * 1000) for value in samples}) == len(samples)


def test_choose_samples_prioritizes_scene_midpoints_and_stays_bounded():
    samples = choose_sample_timestamps(20, [3, 7, 12, 16], max_samples=5)

    assert len(samples) == 5
    assert samples == sorted(samples)
    assert all(0 < value < 20 for value in samples)


def test_choose_samples_rejects_unbounded_request():
    with pytest.raises(ValueError, match="max_samples"):
        choose_sample_timestamps(10, [], max_samples=1000)


def test_extract_sample_frames_writes_hash_checked_png_evidence(tmp_path, monkeypatch):
    source = tmp_path / "reference.mp4"
    source.write_bytes(b"video")
    output = tmp_path / "evidence"
    payload = _png()

    def fake_run(command, **kwargs):
        assert "-ss" in command
        return subprocess.CompletedProcess(command, 0, payload, b"")

    monkeypatch.setattr(subprocess, "run", fake_run)
    samples = extract_sample_frames(source, [2.25], output)

    assert len(samples) == 1
    sample = samples[0]
    assert sample.timestamp_ms == 2250
    assert sample.width == 320 and sample.height == 180
    assert sample.sha256 == hashlib.sha256(payload).hexdigest()
    assert (output / sample.relative_path).read_bytes() == payload


def test_extract_sample_frames_rejects_invalid_png(tmp_path, monkeypatch):
    source = tmp_path / "reference.mp4"
    source.write_bytes(b"video")
    monkeypatch.setattr(subprocess, "run", lambda command, **kwargs:
        subprocess.CompletedProcess(command, 0, b"not-png", b""))

    with pytest.raises(ReferenceAnalysisError, match="valid PNG"):
        extract_sample_frames(source, [1.0], tmp_path / "evidence")


def test_extract_sample_frames_rejects_oversized_frame(tmp_path, monkeypatch):
    source = tmp_path / "reference.mp4"
    source.write_bytes(b"video")
    payload = _png()

    monkeypatch.setattr(subprocess, "run", lambda command, **kwargs:
        subprocess.CompletedProcess(command, 0, payload, b""))

    with pytest.raises(ReferenceAnalysisError, match="byte limit"):
        extract_sample_frames(
            source, [1.0], tmp_path / "evidence", max_frame_bytes=len(payload) - 1
        )


def test_extract_sample_frames_refuses_to_overwrite_existing_evidence(tmp_path, monkeypatch):
    source = tmp_path / "reference.mp4"
    source.write_bytes(b"video")
    output = tmp_path / "evidence"
    output.mkdir()
    (output / "frame_001_0000001000ms.png").write_bytes(b"previous")
    monkeypatch.setattr(subprocess, "run", lambda command, **kwargs:
        subprocess.CompletedProcess(command, 0, _png(), b""))

    with pytest.raises(ReferenceAnalysisError, match="already exists"):
        extract_sample_frames(source, [1.0], output)



def _fake_probe():
    return MediaProbe(
        source_name="reference.mp4",
        source_fingerprint="a" * 64,
        file_size_bytes=100,
        duration_seconds=10.0,
        width=1920,
        height=1080,
        frame_rate=30.0,
        pixel_aspect_ratio=1.0,
        video_codec="h264",
        pixel_format="yuv420p",
        has_audio=False,
        audio_codec=None,
        audio_channels=None,
        audio_sample_rate=None,
        rotation_degrees=0,
    )


def test_analyze_reference_video_returns_evidence_and_coverage(tmp_path, monkeypatch):
    monkeypatch.setattr(analysis_module, "probe_media", lambda *args, **kwargs: _fake_probe())
    monkeypatch.setattr(analysis_module, "detect_scene_boundaries", lambda *args, **kwargs: [5.0])
    monkeypatch.setattr(analysis_module, "choose_sample_timestamps", lambda *args, **kwargs: [2.5, 7.5])

    def fake_extract(video_path, timestamps, output_dir, **kwargs):
        timestamp = int(timestamps[0] * 1000)
        filename = f"frame_001_{timestamp:010d}ms.png"
        (Path(output_dir) / filename).write_bytes(_png())
        return (FrameSample(
            timestamp_ms=timestamp,
            relative_path=filename,
            sha256=hashlib.sha256(_png()).hexdigest(),
            size_bytes=len(_png()),
            width=320,
            height=180,
        ),)

    monkeypatch.setattr(analysis_module, "extract_sample_frames", fake_extract)
    monkeypatch.setattr(
        analysis_module,
        "measure_visual_samples",
        lambda samples, root: tuple(
            FrameVisualMeasurement(
                timestamp_ms=sample.timestamp_ms,
                dominant_colors=(),
                mean_luminance=0.5,
                luminance_stddev=0.1,
                mean_saturation=0.2,
                edge_density=0.3,
                inter_sample_visual_change=None,
            )
            for sample in samples
        ),
    )
    progress = []
    result = analysis_module.analyze_reference_video(
        "unused.mp4",
        tmp_path / "frames",
        progress_callback=lambda stage, value: progress.append((stage, value)),
        cancel_check=lambda: False,
    )

    assert progress[0] == ("probing", 0.02)
    assert progress[-1] == ("complete", 1.0)
    assert [value for _, value in progress] == sorted(value for _, value in progress)
    assert result.status == "complete"
    assert any("brief" in item.lower() and "frames" in item.lower() for item in result.limitations)
    assert result.coverage == {
        "media_probe": 1.0,
        "scene_detection": 1.0,
        "frame_sampling": 1.0,
        "visual_measurements": 1.0,
    }
    assert [sample.relative_path for sample in result.samples] == [
        "frame_001_0000002500ms.png",
        "frame_002_0000007500ms.png",
    ]


def test_analyze_reference_video_preserves_partial_results(tmp_path, monkeypatch):
    monkeypatch.setattr(analysis_module, "probe_media", lambda *args, **kwargs: _fake_probe())

    def scene_failure(*args, **kwargs):
        raise ReferenceAnalysisError("scene detector unavailable")

    monkeypatch.setattr(analysis_module, "detect_scene_boundaries", scene_failure)
    monkeypatch.setattr(analysis_module, "choose_sample_timestamps", lambda *args, **kwargs: [2.5, 7.5])
    calls = []

    def fake_extract(video_path, timestamps, output_dir, **kwargs):
        calls.append(timestamps[0])
        if len(calls) == 2:
            raise ReferenceAnalysisError("decode failed")
        timestamp = int(timestamps[0] * 1000)
        filename = f"frame_001_{timestamp:010d}ms.png"
        (Path(output_dir) / filename).write_bytes(_png())
        return (FrameSample(
            timestamp_ms=timestamp,
            relative_path=filename,
            sha256=hashlib.sha256(_png()).hexdigest(),
            size_bytes=len(_png()),
            width=320,
            height=180,
        ),)

    monkeypatch.setattr(analysis_module, "extract_sample_frames", fake_extract)
    result = analysis_module.analyze_reference_video("unused.mp4", tmp_path / "frames")

    assert result.status == "partial"
    assert result.coverage["scene_detection"] == 0.0
    assert result.coverage["frame_sampling"] == 0.5
    assert len(result.samples) == 1
    assert len(result.limitations) == 4
    assert any("brief captions" in item for item in result.limitations)



def test_analysis_result_builds_valid_template_evidence_and_assets():
    sample = FrameSample(
        timestamp_ms=2500,
        relative_path="frame_001_0000002500ms.png",
        sha256="b" * 64,
        size_bytes=1234,
        width=320,
        height=180,
    )
    result = ReferenceAnalysisResult(
        probe=_fake_probe(),
        scene_boundaries_seconds=(5.0,),
        samples=(sample,),
        coverage={"media_probe": 1.0, "scene_detection": 1.0, "frame_sampling": 1.0},
        limitations=(),
        status="complete",
        visual_measurements=(FrameVisualMeasurement(
            timestamp_ms=2500,
            dominant_colors=(),
            mean_luminance=0.5,
            luminance_stddev=0.1,
            mean_saturation=0.2,
            edge_density=0.3,
            inter_sample_visual_change=None,
        ),),
    )

    analysis, assets = result.to_template_parts()
    document = TemplateDocument.model_validate({
        "id": "tpl_analysis123",
        "name": "Analyzed reference",
        "origin": {
            "kind": "reference_video",
            "source_name": result.probe.source_name,
            "source_fingerprint": f"sha256:{result.probe.source_fingerprint}",
        },
        "analysis": analysis.model_dump(),
        "assets": [asset.model_dump() for asset in assets],
    })

    assert len(document.assets) == 1
    assert document.analysis.status == "complete"
    frame_evidence = next(item for item in document.analysis.evidence if item.asset_id)
    assert frame_evidence.asset_id == document.assets[0].id
    assert frame_evidence.source_timestamp_ms == 2500
    assert any(
        item.property_path == "reference.color_palette"
        for item in document.analysis.evidence
    )



def test_analyze_reference_video_can_be_cancelled_before_probe(tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(
        analysis_module,
        "probe_media",
        lambda *args, **kwargs: called.append(True),
    )

    with pytest.raises(ReferenceAnalysisCancelled, match="cancelled"):
        analysis_module.analyze_reference_video(
            "unused.mp4",
            tmp_path / "frames",
            cancel_check=lambda: True,
        )

    assert called == []



@pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="real-media integration requires FFmpeg and FFprobe",
)
def test_real_ffmpeg_reference_analysis_pipeline(tmp_path):
    source = tmp_path / "two-scene-reference.mp4"
    command = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "color=c=red:s=320x240:r=24:d=1",
        "-f", "lavfi", "-i", "color=c=blue:s=320x240:r=24:d=1",
        "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]",
        "-map", "[v]", "-c:v", "libx264", "-pix_fmt", "yuv420p",
        str(source),
    ]
    built = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False)
    assert built.returncode == 0, built.stderr

    staging_root = tmp_path / "staging"
    staged = stage_reference_video(source, staging_root)
    evidence_dir = tmp_path / "evidence"
    try:
        result = analysis_module.analyze_reference_video(
            staged.path,
            evidence_dir,
            max_samples=4,
            scene_threshold=0.2,
        )
    finally:
        cleanup_staged_reference(staged, staging_root)

    assert not staged.path.exists()
    assert result.status == "complete"
    assert result.probe.duration_seconds == pytest.approx(2.0, abs=0.15)
    assert result.probe.width == 320
    assert result.probe.height == 240
    assert any(abs(boundary - 1.0) <= 0.2 for boundary in result.scene_boundaries_seconds)
    assert result.samples
    assert len(result.visual_measurements) == len(result.samples)
    assert result.coverage["visual_measurements"] == 1.0
    analysis, assets = result.to_template_parts()
    assert analysis.status == "complete"
    assert len(assets) == len(result.samples)

    document = TemplateDocument.model_validate({
        "id": "tpl_realffmpeg01",
        "name": "Real FFmpeg fixture",
        "origin": {
            "kind": "reference_video",
            "source_name": staged.original_name,
            "source_fingerprint": f"sha256:{staged.sha256}",
        },
        "analysis": analysis.model_dump(),
        "assets": [asset.model_dump() for asset in assets],
    })
    storage = LocalTemplateStorage(tmp_path / "template-library")
    payloads = {
        asset.id: (evidence_dir / asset.path).read_bytes()
        for asset in assets
    }
    storage.create(document, asset_payloads=payloads)
    persisted = storage.get(document.id)
    assert persisted.analysis.status == "complete"
    assert len(persisted.assets) == len(result.samples)
