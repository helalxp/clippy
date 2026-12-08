from pathlib import Path
import pytest
from template_system import font_classifier


def test_local_font_requires_strong_match_and_agreement():
    candidates = [{'family': 'Arial'}, {'family': 'Bebas Neue'}]
    assert font_classifier.corroborated_family([
        {'label': 'BebasNeue-Bold', 'score': .92}, {'label': 'Other-Bold', 'score': .04}], candidates) == 'Bebas Neue'
    assert font_classifier.corroborated_family([
        {'label': 'BebasNeue-Bold', 'score': .4}, {'label': 'Other-Bold', 'score': .1}], candidates) is None
    assert font_classifier.corroborated_family([
        {'label': 'Unrelated-Bold', 'score': .99}, {'label': 'Other-Bold', 'score': .01}], candidates) is None


def test_concurrent_model_install_does_not_start_a_second_download(tmp_path, monkeypatch):
    import threading
    calls = []
    started, release = threading.Event(), threading.Event()
    class Response:
        status_code = 200
        def raise_for_status(self): pass
        def iter_content(self, size): yield b'invalid model'
        def close(self): pass
    def get(*args, **kwargs):
        calls.append(args)
        started.set()
        assert release.wait(5)
        return Response()
    monkeypatch.setattr(font_classifier.requests, 'get', get)
    def first_install():
        try:
            font_classifier.install_model(tmp_path)
        except ValueError:
            pass
    worker = threading.Thread(target=first_install)
    worker.start()
    try:
        assert started.wait(5)
        with pytest.raises(RuntimeError, match='already in progress'):
            font_classifier.install_model(tmp_path)
    finally:
        release.set()
        worker.join(5)
    assert not worker.is_alive()
    assert len(calls) == 1


def test_font_classifier_rejects_unverified_model(tmp_path):
    (tmp_path / 'font-classifier.onnx').write_bytes(b'not a model')
    assert font_classifier.model_status(tmp_path)['ready'] is False


def test_font_classifier_rejects_invalid_crop(tmp_path):
    from PIL import Image
    image = tmp_path / 'image.png'
    Image.new('RGB', (32, 32), 'white').save(image)
    with pytest.raises(ValueError):
        font_classifier.find_fonts(image, {'x': 0.9, 'y': 0, 'width': 0.5, 'height': 1}, tmp_path)


def test_font_classifier_uses_pinned_model_labels():
    labels = font_classifier._class_names()
    assert len(labels) == 3473
    assert labels[0] == 'ABeeZee-Italic'


def test_model_download_rejects_untrusted_redirect(tmp_path, monkeypatch):
    class Response:
        status_code = 302
        headers = {'Location': 'https://127.0.0.1/private'}
        def close(self): pass
    monkeypatch.setattr(font_classifier.requests, 'get', lambda *a, **k: Response())
    with pytest.raises(ValueError, match='not trusted'):
        font_classifier.install_model(tmp_path)
    assert not (tmp_path / 'font-classifier.onnx').exists()


def test_model_download_never_publishes_wrong_hash(tmp_path, monkeypatch):
    class Response:
        status_code = 200
        def raise_for_status(self): pass
        def iter_content(self, size): yield b'fake weights'
        def close(self): pass
    monkeypatch.setattr(font_classifier.requests, 'get', lambda *a, **k: Response())
    with pytest.raises(ValueError, match='integrity'):
        font_classifier.install_model(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_classifier_processes_full_wide_crop(tmp_path, monkeypatch):
    import numpy as np
    import cv2
    from PIL import Image
    image_path = tmp_path / 'wide.png'
    image = Image.new('RGB', (2048, 100), 'black')
    image.paste('white', (1024, 0, 2048, 100))
    image.save(image_path)
    captured = {}
    class Net:
        def setInput(self, tensor): captured['tensor'] = tensor
        def forward(self): return np.array([[1.0, 0.0]], dtype=np.float32)
    monkeypatch.setattr(cv2.dnn, 'readNetFromONNX', lambda _: Net())
    monkeypatch.setattr(font_classifier, 'model_status', lambda _: {'ready': True})
    monkeypatch.setattr(font_classifier, '_class_names', lambda: ['first', 'second'])
    font_classifier.find_fonts(image_path, {'x': 0, 'y': 0, 'width': 1, 'height': 1}, tmp_path)
    center_row = captured['tensor'][0, 0, 160]
    assert center_row[:100].mean() < -1
    assert center_row[-100:].mean() > 1


def test_model_download_stops_when_total_deadline_is_exceeded(tmp_path, monkeypatch):
    class Response:
        status_code = 200
        def raise_for_status(self): pass
        def iter_content(self, size): yield b'partial'
        def close(self): pass
    clock = iter([0, 1, 181])
    monkeypatch.setattr(font_classifier.time, 'monotonic', lambda: next(clock))
    monkeypatch.setattr(font_classifier.requests, 'get', lambda *a, **k: Response())
    with pytest.raises(TimeoutError):
        font_classifier.install_model(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_classifier_labels_accept_windows_checkout_line_endings(monkeypatch):
    from pathlib import Path
    original = Path.read_bytes
    def windows_lines(path):
        data = original(path)
        return data.replace(b'\r\n', b'\n').replace(b'\n', b'\r\n') if path.name == 'font_classifier_labels.yaml' else data
    monkeypatch.setattr(Path, 'read_bytes', windows_lines)
    assert len(font_classifier._class_names()) == 3473
