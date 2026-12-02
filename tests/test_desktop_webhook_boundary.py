import asyncio

import httpx


def test_desktop_rejects_webhook_submission(monkeypatch):
    import app

    monkeypatch.setattr(app, '_DESKTOP_MODE', True)
    monkeypatch.setenv('GEMINI_API_KEY', 'local-test-key')

    async def run():
        transport = httpx.ASGITransport(app=app.app)
        async with httpx.AsyncClient(transport=transport, base_url='http://test') as client:
            return await client.post('/api/process', json={
                'url': 'https://example.com/video.mp4', 'acknowledged': True,
                'webhook_url': 'https://example.com/callback',
            })

    response = asyncio.run(run())
    assert response.status_code == 400
    assert 'webhook' in response.json()['detail'].lower()


def test_desktop_does_not_deliver_resumed_job_webhook(monkeypatch):
    import app

    monkeypatch.setattr(app, '_DESKTOP_MODE', True)
    job = {'status': 'failed', 'webhook_url': 'https://example.com/callback'}
    monkeypatch.setattr(app, 'jobs', {'job': job})

    async def unexpected_delivery(*args):
        raise AssertionError('desktop must not send a webhook')

    monkeypatch.setattr(app, '_deliver_webhook', unexpected_delivery)
    asyncio.run(app._notify_job_webhook('job'))
    assert 'webhook_sent' not in job
