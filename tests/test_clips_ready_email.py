"""Legacy API-key classification regression checks."""
from types import SimpleNamespace

import app


def _req(headers):
    return SimpleNamespace(headers=headers)


def test_api_key_detection():
    assert app.request_uses_api_key(_req({"Authorization": "Bearer osk_abc"}))
    assert app.request_uses_api_key(_req({"X-API-Key": "osk_abc"}))
    assert not app.request_uses_api_key(_req({"Authorization": "Bearer eyJhbGciOi"}))
    assert not app.request_uses_api_key(_req({}))
