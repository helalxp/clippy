"""Regression checks for partial source processing and recovery."""
import asyncio
import json
import os
import shutil
import subprocess

import httpx
import pytest

app_module = pytest.importorskip("app")


# Endpoint and recovery: new jobs run whole; old partial jobs keep their cut.
# --------------------------------------------------------------------------- #
def _post_process(json_body):
    async def _do():
        transport = httpx.ASGITransport(app=app_module.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.post("/api/process", json=json_body,
                                     headers={"X-Gemini-Key": "test-key"})
    return asyncio.run(_do())




@pytest.fixture()
def dirs(tmp_path, monkeypatch):
    out_root = tmp_path / "output"
    up_root = tmp_path / "uploads"
    out_root.mkdir()
    up_root.mkdir()
    monkeypatch.setattr(app_module, "OUTPUT_DIR", str(out_root))
    monkeypatch.setattr(app_module, "UPLOAD_DIR", str(up_root))
    monkeypatch.setattr(app_module, "jobs", {})
    monkeypatch.setattr(app_module, "job_queue", asyncio.PriorityQueue())

    async def allow_test_url(url):
        return url

    # URL rules have independent negative tests; these cases exercise the next stage.
    monkeypatch.setattr(app_module, "_validate_source_url", allow_test_url)

    async def _probe(url):
        return {"max_height": 1080, "duration": 45 * 60}
    monkeypatch.setattr(app_module, "_probe_youtube_quality", _probe)
    return out_root, up_root






def test_whole_video_job_is_untouched(dirs, monkeypatch):
    resp = _post_process({"url": "https://www.youtube.com/watch?v=ok", "acknowledged": True})
    assert resp.status_code == 200
    job = app_module.jobs[resp.json()["job_id"]]
    assert "MAX_SOURCE_MINUTES" not in job["env"]
    assert "SOURCE_CAP_MINUTES" not in job["env"]
    assert resp.json()["partial"] is None
    assert job["partial"] is None
    manifest = json.loads((dirs[0] / resp.json()["job_id"] / app_module._RESUME_FILE).read_text(encoding="utf-8"))
    assert "reservation_id" not in manifest
    assert "source_cap_minutes" not in manifest
    assert "via_api_key" not in manifest


def test_resumed_partial_job_keeps_its_cut(dirs, monkeypatch):
    out_root, _ = dirs
    monkeypatch.setattr(app_module, "INSTANCE_ID", "me")
    monkeypatch.setattr(app_module, "_draining", False)
    monkeypatch.setattr(app_module, "_running_jobs", set())
    d = out_root / "cut"
    d.mkdir()
    (d / app_module._RESUME_FILE).write_text(json.dumps({
        "cmd": ["python", "main.py"], "priority": 2, "user_id": None,
        "reservation_id": "res-cut", "watermark": False, "attempts": 0,
        "partial": {"processed_minutes": 20, "total_minutes": 45},
    }))
    (out_root / "whole").mkdir()
    (out_root / "whole" / app_module._RESUME_FILE).write_text(json.dumps({
        "cmd": ["python", "main.py"], "priority": 2, "user_id": None,
        "reservation_id": "res-whole", "watermark": False, "attempts": 0,
    }))
    monkeypatch.setenv("MAX_SOURCE_MINUTES", "3")  # a stale value must not leak in
    app_module._resume_interrupted_jobs()
    assert app_module.jobs["cut"]["env"]["MAX_SOURCE_MINUTES"] == "20"
    assert app_module.jobs["cut"]["partial"]["processed_minutes"] == 20
    assert "MAX_SOURCE_MINUTES" not in app_module.jobs["whole"]["env"]
    assert app_module.jobs["whole"]["partial"] is None


# --------------------------------------------------------------------------- #
# main.cap_source_duration: the cut itself
# --------------------------------------------------------------------------- #
@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
                    reason="needs ffmpeg")
class TestCapSourceDuration:
    @pytest.fixture()
    def source(self, tmp_path):
        main = pytest.importorskip("main")
        path = tmp_path / "src.mp4"
        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100",
            "-t", "150", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest",
            str(path)], check=True)
        return main, str(path)

    @staticmethod
    def _seconds(path):
        out = subprocess.check_output([
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=nw=1:nk=1", path]).decode().strip()
        return float(out)

    def test_cuts_in_place_to_the_first_minutes(self, source):
        main, path = source
        assert main.cap_source_duration(path, 2) == path
        assert 119 <= self._seconds(path) <= 122
        assert not os.path.exists(path.replace(".mp4", ".capped.mp4"))

    def test_shorter_source_is_left_alone(self, source):
        main, path = source
        before = os.path.getsize(path)
        main.cap_source_duration(path, 3)
        assert os.path.getsize(path) == before
        assert 149 <= self._seconds(path) <= 151
