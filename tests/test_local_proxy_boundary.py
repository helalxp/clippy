import builtins
import io


def test_proxy_output_stays_local(monkeypatch):
    import app

    original_import = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        if name == 'cloud':
            raise AssertionError('local proxy diagnostics must not import cloud')
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, '__import__', guarded_import)
    monkeypatch.setattr(app, 'jobs', {'job': {'logs': []}})
    app.enqueue_output(io.BytesIO(b'PROXY_ROUTE={}\nPROXY_BYTES=42\n'), 'job')
    assert app.jobs['job']['proxy_bytes'] == 42
    assert app.jobs['job']['logs'] == []
