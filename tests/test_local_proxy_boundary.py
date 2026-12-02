import builtins
import io
from types import SimpleNamespace

import pytest


@pytest.mark.parametrize("billing", [False, True])
def test_proxy_route_only_uses_cloud_ledger_in_billing_mode(monkeypatch, billing):
    import app

    calls = []
    original_import = builtins.__import__
    ledger = SimpleNamespace(parse_route_line=lambda line: {"route": "paid"})

    def guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "cloud" and "proxy_ledger" in fromlist:
            calls.append(name)
            return SimpleNamespace(proxy_ledger=ledger)
        return original_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    monkeypatch.setattr(app, "BILLING_ENABLED", billing)
    monkeypatch.setattr(app, "jobs", {"job": {"logs": []}})
    app.enqueue_output(io.BytesIO(b'PROXY_ROUTE={}\nPROXY_BYTES=42\n'), "job")
    assert bool(calls) is billing
    assert app.jobs["job"].get("proxy_route") == ({"route": "paid"} if billing else None)
    assert app.jobs["job"]["proxy_bytes"] == 42
    assert app.jobs["job"]["logs"] == []
