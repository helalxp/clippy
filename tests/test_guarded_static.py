from starlette.applications import Starlette
from starlette.testclient import TestClient

from guarded_static import GuardedStaticFiles


def test_local_media_is_guarded_and_supports_ranges(tmp_path):
    (tmp_path / "clip.mp4").write_bytes(bytes(range(100)))
    (tmp_path / "secret.json").write_text("private", encoding="utf-8")
    app = Starlette()
    app.mount("/videos", GuardedStaticFiles(directory=str(tmp_path), guard=lambda path: path.endswith(".mp4")))
    client = TestClient(app)
    assert client.get("/videos/secret.json").status_code == 404
    assert client.get("/videos/missing.mp4").status_code == 404
    response = client.get("/videos/clip.mp4", headers={"Range": "bytes=10-19"})
    assert response.status_code == 206
    assert response.content == bytes(range(10, 20))
