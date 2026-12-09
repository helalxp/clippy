from types import SimpleNamespace

import pytest

from gemini_worker import GeminiBlockedError, is_retryable_generation_error


@pytest.mark.parametrize("code", [408, 429, 500, 502, 503, 504])
def test_temporary_gemini_http_failures_can_retry(code):
    assert is_retryable_generation_error(SimpleNamespace(code=code))


@pytest.mark.parametrize("code", [400, 401, 403, 404, 413, 422])
def test_gemini_request_and_permission_errors_cannot_retry(code):
    assert not is_retryable_generation_error(SimpleNamespace(code=code))


def test_policy_blocks_and_incidental_numbers_are_not_outages():
    assert not is_retryable_generation_error(GeminiBlockedError("PROHIBITED_CONTENT"))
    assert not is_retryable_generation_error(ValueError("validation failed at timestamp 503"))


def test_timeout_can_retry():
    assert is_retryable_generation_error(TimeoutError())


import asyncio

from fastapi import HTTPException

import generation_retry


@pytest.fixture
def failed_job(tmp_path, monkeypatch):
    import app as backend

    video = tmp_path / "source.mp4"
    video.write_bytes(b"prepared video")
    (tmp_path / ".transcript_checkpoint.json").write_text("{}", encoding="utf-8")
    generation_retry.save(tmp_path, video, "Source", True, "split", 0.12)
    job = dict(status="failed", gemini_retryable=True, output_dir=str(tmp_path),
               cmd=["python", "main.py", "--url", "https://example.com/source"],
               logs=[], env={"GEMINI_API_KEY": "fake"}, result=None)
    queued = []
    monkeypatch.setattr(backend, "_DESKTOP_MODE", True)
    monkeypatch.setattr(backend, "_draining", False)
    monkeypatch.setattr(backend, "_running_jobs", set())
    monkeypatch.setattr(backend, "jobs", {"job": job})
    monkeypatch.setattr(backend, "_enqueue_job", queued.append)
    return backend, job, queued, video


def test_retry_queues_the_same_job_once_with_the_prepared_inputs(failed_job):
    backend, job, queued, video = failed_job
    assert backend._can_retry_gemini(job)
    assert not backend._should_auto_retry(job)
    assert asyncio.run(backend.retry_generation_gemini("job", None)) == {
        "job_id": "job", "status": "queued",
    }
    assert job["cmd"][-1] == "--retry-gemini"
    assert job["env"]["GEMINI_API_KEY"] == "fake"
    assert generation_retry.load(video.parent, None)["source"] == str(video)
    assert (video.parent / ".transcript_checkpoint.json").exists()
    with pytest.raises(HTTPException) as exc:
        asyncio.run(backend.retry_generation_gemini("job", None))
    assert exc.value.status_code == 409
    assert queued == ["job"]


def test_retry_rejects_modified_source(failed_job):
    backend, job, queued, video = failed_job
    video.write_bytes(b"a new video")
    assert not backend._can_retry_gemini(job)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(backend.retry_generation_gemini("job", None))
    assert exc.value.status_code == 409 and not queued


def test_source_identity_is_checked_for_imports_and_downloads(tmp_path):
    out = tmp_path / "job"
    out.mkdir()
    source = tmp_path / "upload.mp4"
    source.write_bytes(b"source")
    generation_retry.save(out, source, "Upload", False, None, None)
    assert generation_retry.load(out, source)
    assert generation_retry.load(out, None) is None


def test_invalid_checkpoint_does_not_break_job_status(failed_job):
    backend, job, _, video = failed_job
    (video.parent / ".gemini-clip-retry.json").write_text("[]", encoding="utf-8")
    assert not backend._can_retry_gemini(job)


@pytest.mark.parametrize("changed", ["replace", "missing"])
def test_retry_rejects_changed_transcript(failed_job, changed):
    backend, job, _, video = failed_job
    checkpoint = video.parent / ".transcript_checkpoint.json"
    if changed == "missing":
        checkpoint.unlink()
    else:
        checkpoint.write_text("{ truncated", encoding="utf-8")
    assert not backend._can_retry_gemini(job)
