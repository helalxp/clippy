from types import SimpleNamespace

import pytest
from google.genai import errors

from template_system.analysis import ReferenceAnalysisCancelled
from template_system.providers.reference_video import GeminiReferenceAnalyzer, GeminiReferenceAnalysisError


def _server_error(code):
    return errors.ServerError(code, {"error": {"code": code, "message": "unavailable"}})


def test_transient_503_retries_same_model_and_recovers(monkeypatch):
    calls = []
    sleeps = []

    def generate_content(**kwargs):
        calls.append(kwargs)
        if len(calls) < 3:
            raise _server_error(503)
        return "success"

    monkeypatch.setattr("template_system.providers.reference_video.time.sleep", sleeps.append)
    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    analyzer = GeminiReferenceAnalyzer(client=client, model="chosen-model", consent_confirmed=True)

    assert analyzer._generate_with_retry(contents=["frame"], config="config") == "success"
    assert len(calls) == 3
    assert all(call["model"] == "chosen-model" for call in calls)
    assert sum(sleeps) == 6


def test_503_stops_after_three_attempts(monkeypatch):
    calls = []

    def generate_content(**kwargs):
        calls.append(kwargs)
        raise _server_error(503)

    monkeypatch.setattr("template_system.providers.reference_video.time.sleep", lambda _: None)
    analyzer = GeminiReferenceAnalyzer(
        client=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)),
        consent_confirmed=True,
    )
    with pytest.raises(errors.ServerError):
        analyzer._generate_with_retry(contents=[], config=None)
    assert len(calls) == 3


def test_client_errors_are_not_retried():
    calls = []

    def generate_content(**kwargs):
        calls.append(kwargs)
        raise errors.ClientError(400, {"error": {"code": 400, "message": "bad request"}})

    analyzer = GeminiReferenceAnalyzer(
        client=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)),
        consent_confirmed=True,
    )
    with pytest.raises(errors.ClientError):
        analyzer._generate_with_retry(contents=[], config=None)
    assert len(calls) == 1


def test_cancel_during_backoff_stops_retry(monkeypatch):
    calls = []
    cancelled = [False]

    def generate_content(**kwargs):
        calls.append(kwargs)
        raise _server_error(503)

    def cancel_on_sleep(_):
        cancelled[0] = True

    monkeypatch.setattr("template_system.providers.reference_video.time.sleep", cancel_on_sleep)
    analyzer = GeminiReferenceAnalyzer(
        client=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)),
        consent_confirmed=True,
    )
    with pytest.raises(ReferenceAnalysisCancelled):
        analyzer._generate_with_retry(contents=[], config=None, cancel_check=lambda: cancelled[0])
    assert len(calls) == 1


def test_analysis_reports_exhausted_503_without_raw_server_details(monkeypatch):
    def unavailable(**kwargs):
        raise _server_error(503)

    monkeypatch.setattr("template_system.providers.reference_video.time.sleep", lambda _: None)
    monkeypatch.setattr("template_system.interpretation._load_interpretation_frames", lambda *args, **kwargs: [SimpleNamespace(asset_id='reference_frame_001', timestamp_ms=1000, image_bytes=b'png', media_type='image/png')])
    monkeypatch.setattr(GeminiReferenceAnalyzer, "_prompt", staticmethod(lambda *args: "test"))
    analyzer = GeminiReferenceAnalyzer(
        client=SimpleNamespace(models=SimpleNamespace(generate_content=unavailable)),
        consent_confirmed=True,
    )
    result = SimpleNamespace(samples=(), to_template_parts=lambda: (None, []), scene_boundaries_seconds=())
    with pytest.raises(GeminiReferenceAnalysisError, match="temporarily unavailable after three attempts"):
        analyzer.analyze(result, "unused")


def test_analysis_explains_404_and_identifies_requested_model(monkeypatch):
    def not_found(**kwargs):
        raise errors.ClientError(404, {"error": {"code": 404, "message": "Requested entity was not found."}})

    monkeypatch.setattr("template_system.interpretation._load_interpretation_frames", lambda *args, **kwargs: [SimpleNamespace(asset_id='reference_frame_001', timestamp_ms=1000, image_bytes=b'png', media_type='image/png')])
    monkeypatch.setattr(GeminiReferenceAnalyzer, "_prompt", staticmethod(lambda *args: "test"))
    analyzer = GeminiReferenceAnalyzer(
        client=SimpleNamespace(models=SimpleNamespace(generate_content=not_found)),
        model="configured-model", consent_confirmed=True,
    )
    result = SimpleNamespace(samples=(), to_template_parts=lambda: (None, []), scene_boundaries_seconds=())
    with pytest.raises(GeminiReferenceAnalysisError, match="configured-model.*404.*access"):
        analyzer.analyze(result, "unused")


def test_visual_template_default_uses_current_flash_lite(monkeypatch):
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    calls = []

    def generate_content(**kwargs):
        calls.append(kwargs["model"])
        return "ok"

    analyzer = GeminiReferenceAnalyzer(
        client=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)),
        consent_confirmed=True,
    )
    assert analyzer._generate_with_retry(contents=[], config=None) == "ok"
    assert calls == ["gemini-3.5-flash-lite"]
