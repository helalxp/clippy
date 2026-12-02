"""The hourly sweeps must never delete a job that is still queued or running.

22-sep-2026: with the queue backed up, free jobs waited over an hour and the
age-only sweep removed their dir (and source upload) under the worker. The
user got no clips and the minute reservation stayed held for 3 hours.
"""
import asyncio
import json
import os
import time
import types

import pytest

app_module = pytest.importorskip("app")

OLD = 2 * 3600  # older than JOB_RETENTION_SECONDS in cloud (1 h)


@pytest.fixture
def disk(tmp_path, monkeypatch):
    out = tmp_path / "output"
    up = tmp_path / "uploads"
    out.mkdir()
    up.mkdir()
    monkeypatch.setattr(app_module, "OUTPUT_DIR", str(out))
    monkeypatch.setattr(app_module, "UPLOAD_DIR", str(up))
    monkeypatch.setattr(app_module, "THUMBNAILS_DIR", str(out / "thumbnails"))
    monkeypatch.setattr(app_module, "JOB_RETENTION_SECONDS", 3600)
    monkeypatch.setattr(app_module, "_running_jobs", set())
    monkeypatch.setattr(app_module, "jobs", {})
    return out, up


def _age(path, seconds):
    t = time.time() - seconds
    os.utime(path, (t, t))


def _job_dir(out, job_id, manifest=False, age=OLD):
    d = out / job_id
    d.mkdir()
    if manifest:
        m = d / app_module._RESUME_FILE
        m.write_text("{}")
        _age(m, age)
    _age(d, age)
    return d


def _upload(up, job_id, age=OLD):
    f = up / f"{job_id}_video.mp4"
    f.write_bytes(b"x")
    _age(f, age)
    return f


class TestJobDirSweep:
    def test_finished_old_job_is_purged(self, disk):
        out, _ = disk
        d = _job_dir(out, "done")
        app_module.jobs["done"] = {"status": "completed"}
        app_module._sweep_expired_job_dirs(time.time())
        assert not d.exists()
        assert "done" not in app_module.jobs

    def test_queued_old_job_survives(self, disk):
        out, _ = disk
        d = _job_dir(out, "waiting")
        app_module.jobs["waiting"] = {"status": "queued"}
        app_module._sweep_expired_job_dirs(time.time())
        assert d.exists() and "waiting" in app_module.jobs

    def test_running_old_job_survives(self, disk):
        out, _ = disk
        d = _job_dir(out, "busy")
        app_module.jobs["busy"] = {"status": "processing"}
        app_module._running_jobs.add("busy")
        app_module._sweep_expired_job_dirs(time.time())
        assert d.exists() and "busy" in app_module.jobs

    def test_manifest_of_other_instance_survives(self, disk):
        out, _ = disk
        # Not in this instance's memory, but a fresh manifest says it is live.
        d = _job_dir(out, "handover", manifest=True, age=30)
        _age(d, OLD)
        app_module._sweep_expired_job_dirs(time.time())
        assert d.exists()

    def test_abandoned_manifest_does_not_pin_forever(self, disk):
        out, _ = disk
        d = _job_dir(out, "ghost", manifest=True,
                     age=app_module.ACTIVE_JOB_MAX_SECONDS + 60)
        app_module._sweep_expired_job_dirs(time.time())
        assert not d.exists()

    def test_size_cap_skips_live_jobs(self, disk, monkeypatch):
        out, _ = disk
        live = _job_dir(out, "live")
        (live / "clip.mp4").write_bytes(b"x" * 2048)
        app_module.jobs["live"] = {"status": "queued"}
        dead = _job_dir(out, "dead")
        (dead / "clip.mp4").write_bytes(b"x" * 2048)
        monkeypatch.setattr(app_module, "OUTPUT_MAX_GB", 1 / 1024 ** 3)  # 1 byte
        app_module._enforce_output_size_cap()
        assert live.exists() and not dead.exists()

    def test_unarchived_output_survives_expiry_after_restart(self, disk):
        out, _ = disk
        d = _job_dir(out, "unarchived")
        (d / app_module._UNARCHIVED_JOB_MARKER).touch()
        (d / "clip.mp4").write_bytes(b"clip")
        _age(d, OLD)
        app_module._sweep_expired_job_dirs(time.time())
        assert (d / "clip.mp4").read_bytes() == b"clip"

    def test_size_cap_preserves_unarchived_output(self, disk, monkeypatch):
        out, _ = disk
        d = _job_dir(out, "unarchived")
        (d / app_module._UNARCHIVED_JOB_MARKER).touch()
        (d / "clip.mp4").write_bytes(b"clip")
        monkeypatch.setattr(app_module, "OUTPUT_MAX_GB", 1 / 1024 ** 3)
        app_module._enforce_output_size_cap()
        assert (d / "clip.mp4").read_bytes() == b"clip"


@pytest.mark.parametrize("archive_fails", [False, True])
def test_render_protection_released_only_after_archive(disk, monkeypatch, archive_fails):
    out, _ = disk
    d = _job_dir(out, "job")
    (d / "job_metadata.json").write_text(json.dumps({"shorts": [{}]}))
    (d / "clip.mp4").write_bytes(b"clip")
    marker = d / app_module._UNARCHIVED_JOB_MARKER
    app_module.jobs["job"] = {"status": "queued", "logs": []}
    monkeypatch.setattr(app_module, "BILLING_ENABLED", False)
    monkeypatch.setattr(app_module, "_update_community_candidate_generation", lambda *args: None)
    monkeypatch.setattr(app_module, "_clips_actually_rendered", lambda *args: ([{"video_url": "clip.mp4"}], 0))

    def archive(*args):
        assert marker.is_file()
        if archive_fails:
            raise OSError("archive failed")
        return {"clip_count": 1}

    monkeypatch.setattr(app_module, "local_library", types.SimpleNamespace(
        update_project_status=lambda *args: None, archive_job=archive))

    def start_process(*args, **kwargs):
        assert marker.is_file()
        return types.SimpleNamespace(stdout=None, poll=lambda: 0, returncode=0)

    monkeypatch.setattr(app_module.subprocess, "Popen", start_process)
    monkeypatch.setattr(app_module.threading, "Thread", lambda **kwargs: types.SimpleNamespace(start=lambda: None))
    asyncio.run(app_module.run_job("job", {"cmd": [], "env": {}, "output_dir": str(d)}))
    assert app_module.jobs["job"]["status"] == "completed"
    assert marker.exists() is archive_fails


def test_sync_retries_marked_job_even_if_library_reports_no_changes(disk, monkeypatch):
    out, _ = disk
    d = _job_dir(out, "job")
    marker = d / app_module._UNARCHIVED_JOB_MARKER
    marker.touch()
    app_module.jobs["job"] = {"status": "completed", "output_dir": str(d)}
    monkeypatch.setattr(app_module, "BILLING_ENABLED", False)
    library = types.SimpleNamespace(is_deleted=lambda _: False, needs_sync=lambda *args: False)
    monkeypatch.setattr(app_module, "local_library", library)

    def failed_archive(*args):
        raise OSError("retry failed")

    library.archive_job = failed_archive
    with pytest.raises(app_module.HTTPException):
        asyncio.run(app_module.sync_local_library_project("job"))
    assert marker.exists()
    library.archive_job = lambda *args: {"clip_count": 1}
    assert asyncio.run(app_module.sync_local_library_project("job")) == {"clip_count": 1}
    assert not marker.exists()


def test_requested_source_retention_keeps_protection_until_retry(disk, monkeypatch):
    out, up = disk
    d = _job_dir(out, "job")
    marker = d / app_module._UNARCHIVED_JOB_MARKER
    marker.touch()
    source = _upload(up, "job")
    app_module.jobs["job"] = {"status": "completed", "output_dir": str(d)}
    monkeypatch.setattr(app_module, "BILLING_ENABLED", False)
    library = types.SimpleNamespace(is_deleted=lambda _: False, needs_sync=lambda *args: False)
    monkeypatch.setattr(app_module, "local_library", library)
    library.archive_job = lambda *args: {"source_video": {"retention_requested": True, "retained": False}}
    asyncio.run(app_module.sync_local_library_project("job"))
    app_module._sweep_expired_uploads(time.time())
    assert marker.exists() and source.exists()
    library.archive_job = lambda *args: {"source_video": {"retention_requested": True, "retained": True}}
    asyncio.run(app_module.sync_local_library_project("job"))
    assert not marker.exists()


def test_archive_does_not_copy_internal_marker(tmp_path):
    from local_library import LocalLibrary

    job_id = "12345678-1234-5678-9abc-1234567890ab"
    d = tmp_path / job_id
    d.mkdir()
    (d / app_module._UNARCHIVED_JOB_MARKER).touch()
    (d / "video_clip_1.mp4").write_bytes(b"clip")
    (d / "video_metadata.json").write_text(json.dumps({"shorts": [{}]}))
    library = LocalLibrary(tmp_path / "library")
    library.archive_job(job_id, d, {}, {"clips": [{"video_url": f"/videos/{job_id}/video_clip_1.mp4"}]})
    assert not list(library._project_dir(job_id).rglob(app_module._UNARCHIVED_JOB_MARKER))


class TestUploadSweep:
    def test_source_of_queued_job_survives(self, disk):
        _, up = disk
        f = _upload(up, "waiting")
        app_module.jobs["waiting"] = {"status": "queued"}
        app_module._sweep_expired_uploads(time.time())
        assert f.exists()

    def test_source_of_finished_job_is_removed(self, disk):
        _, up = disk
        f = _upload(up, "done")
        app_module.jobs["done"] = {"status": "failed"}
        app_module._sweep_expired_uploads(time.time())
        assert not f.exists()

    def test_size_cap_skips_live_sources(self, disk, monkeypatch):
        _, up = disk
        live = _upload(up, "live")
        app_module._running_jobs.add("live")
        dead = _upload(up, "dead")
        monkeypatch.setattr(app_module, "UPLOADS_MAX_GB", 1 / 1024 ** 3)
        app_module._enforce_uploads_size_cap()
        assert live.exists() and not dead.exists()


class TestSettleWithoutEntry:
    def test_reservation_released_when_entry_vanished(self, monkeypatch):
        calls = []

        class FakeMetering:
            @staticmethod
            async def commit_reservation(rid):
                calls.append(("commit", rid))

            @staticmethod
            async def release_reservation(rid):
                calls.append(("release", rid))

        monkeypatch.setattr(app_module, "BILLING_ENABLED", True)
        monkeypatch.setattr(app_module, "cloud", types.SimpleNamespace(metering=FakeMetering), raising=False)
        monkeypatch.setattr(app_module, "jobs", {})
        job = {"status": "processing", "reservation_id": "res-1"}
        asyncio.run(app_module._settle_reservation("gone", job))
        assert calls == [("release", "res-1")]
