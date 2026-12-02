import asyncio
from types import SimpleNamespace

import pytest


@pytest.mark.parametrize("status", ["completed", "failed"])
def test_managed_job_alert_still_records_outcome(monkeypatch, status):
    import app

    calls = []

    async def record(ok, error):
        calls.append((ok, error))

    monkeypatch.setattr(app, "BILLING_ENABLED", True)
    monkeypatch.setattr(app, "_alerts", SimpleNamespace(record_job_outcome=record), raising=False)
    monkeypatch.setattr(app, "jobs", {"job": {"user_id": "u", "status": status, "logs": ["error"]}})
    asyncio.run(app._record_job_alert("job"))
    assert calls == [(status == "completed", "" if status == "completed" else "error")]
    assert not hasattr(app, "_track_job_outcome")
