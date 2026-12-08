from camera_inset import (
    INSET_ASPECT,
    inset_box,
    inset_filtergraph,
    is_cornered,
    nearest_corner,
    usable,
)
import shutil
import subprocess
import pytest

HD = (1920, 1080)


def test_inset_detection_looks_for_small_corner_face_before_largest_subject(monkeypatch):
    import sys
    from types import SimpleNamespace
    import numpy as np
    import camera_inset
    import cv2
    import screencast_layout
    class Capture:
        def isOpened(self): return True
        def get(self, key):
            return {cv2.CAP_PROP_FRAME_COUNT: 3, cv2.CAP_PROP_FRAME_WIDTH: 400,
                    cv2.CAP_PROP_FRAME_HEIGHT: 200}.get(key, 0)
        def set(self, *args): pass
        def read(self): return True, np.zeros((200, 400, 3), dtype=np.uint8)
        def release(self): pass
    monkeypatch.setattr(cv2, 'VideoCapture', lambda _: Capture())
    monkeypatch.setattr(screencast_layout, 'detect_faces_full_res', lambda frame: [
        {'box': [150, 20, 80, 80], 'score': 6400},
        {'box': [5, 5, 40, 40], 'score': 1600}])
    monkeypatch.setitem(sys.modules, 'main', SimpleNamespace(detect_person_yolo=lambda frame: None))
    box = camera_inset.detect('clip.mp4', samples=3)
    assert box is not None and box[0] == 0


def test_corner_search_maps_crop_face_to_source_coordinates():
    import numpy as np
    from camera_inset import _corner_faces
    frame = np.zeros((200, 400, 3), dtype=np.uint8)
    def detect(crop):
        return [{'box': [20, 10, 35, 35], 'score': 1225}]
    faces = _corner_faces(frame, detect)
    assert [20, 10, 35, 35] in [face['box'] for face in faces]
    assert [260, 130, 35, 35] in [face['box'] for face in faces]


def test_inset_border_refines_small_face_to_stable_panel():
    import numpy as np
    from camera_inset import _refine_inset_border
    frames = []
    for color in (70, 80, 90):
        frame = np.full((200, 400, 3), 200, dtype=np.uint8)
        frame[:60, :100] = color
        frames.append(frame)
    assert _refine_inset_border(frames, (0, 0, 40, 30), 400, 200) == (0, 0, 100, 60)


def test_inset_border_detects_panel_amid_noisy_gameplay():
    import numpy as np
    from camera_inset import _refine_inset_border
    rng = np.random.default_rng(7)
    frames = [np.clip(rng.normal(100, 15, (200, 400, 3)), 0, 255).astype('uint8') for _ in range(7)]
    for frame in frames:
        frame[:60, :100] = np.clip(frame[:60, :100].astype('int16') + 55, 0, 255)
    assert _refine_inset_border(frames, (0, 0, 40, 30), 400, 200) == (0, 0, 100, 60)


def test_scene_presence_checks_the_candidate_panel_for_small_faces(monkeypatch):
    import sys
    from types import SimpleNamespace
    import numpy as np
    import cv2
    import screencast_layout
    from camera_inset import present_in_scene
    class Capture:
        def isOpened(self): return True
        def set(self, *args): pass
        def read(self): return True, np.zeros((200, 400, 3), dtype=np.uint8)
        def release(self): pass
    monkeypatch.setattr(cv2, 'VideoCapture', lambda _: Capture())
    monkeypatch.setattr(screencast_layout, 'detect_faces_full_res', lambda frame:
                        [] if frame.shape[1] == 400 else [{'box': [20, 20, 30, 30], 'score': 900}])
    monkeypatch.setitem(sys.modules, 'main', SimpleNamespace(detect_person_yolo=lambda frame: None))
    assert present_in_scene('clip.mp4', (0, 0, 100, 80), 0, 30)


class TestNearestCorner:
    def test_reads_the_quadrant(self):
        assert nearest_corner([10, 10, 100, 100], *HD) == ("left", "top")
        assert nearest_corner([1800, 980, 100, 100], *HD) == ("right", "bottom")
        assert nearest_corner([1800, 10, 100, 100], *HD) == ("right", "top")
        assert nearest_corner([10, 980, 100, 100], *HD) == ("left", "bottom")


class TestIsCornered:
    def test_small_subject_against_an_edge_qualifies(self):
        # A webcam pinned to the bottom-right: the exact case YOLO reports as a
        # short, wide upper-body box.
        assert is_cornered([1500, 900, 350, 120], *HD)

    def test_a_presenter_filling_the_shot_is_rejected(self):
        assert not is_cornered([600, 100, 700, 900], *HD)

    def test_a_small_but_centred_subject_is_rejected(self):
        assert not is_cornered([900, 500, 150, 100], *HD)

    def test_box_not_touching_the_bottom_still_counts(self):
        # Measured failure: an inset pinned to the right edge sat 18% clear of
        # the bottom because the detector stopped at the chest. Requiring two
        # edges threw it away.
        assert is_cornered([991 * 1.5, 502 * 1.5, 246 * 1.5, 86 * 1.5], *HD)

    def test_a_tall_subject_is_never_an_inset(self):
        assert not is_cornered([1700, 100, 200, 800], *HD)


class TestInsetBox:
    def test_box_stays_inside_the_frame(self):
        for box in ([0, 980, 200, 100], [1800, 0, 120, 120],
                    [1850, 1000, 70, 80]):
            x, y, w, h = inset_box(box, *HD)
            assert 0 <= x and x + w <= 1920
            assert 0 <= y and y + h <= 1080

    def test_bottom_anchored_inset_reaches_the_bottom_edge(self):
        # The head sits above the detection, so the box must extend upward
        # while staying pinned to the edge the inset actually touches.
        x, y, w, h = inset_box([1500, 950, 300, 100], *HD)
        assert y + h == 1080
        assert y < 950

    def test_height_follows_the_16_9_assumption(self):
        # A wide, flat torso detection must still yield a webcam-shaped box.
        _x, _y, w, h = inset_box([1000, 800, 300, 80], *HD)
        assert h >= w / INSET_ASPECT - 1

    def test_box_grows_around_the_subject(self):
        x, y, w, h = inset_box([1600, 900, 200, 120], *HD)
        assert w >= 200 and h >= 120


class TestUsable:
    def test_rejects_a_speck(self):
        assert not usable((0, 0, 40, 20), 1080)

    def test_rejects_something_that_fills_the_frame(self):
        assert not usable((0, 0, 1920, 900), 1080)

    def test_accepts_a_normal_webcam(self):
        assert usable((1500, 850, 350, 200), 1080)


def test_webcam_confirmation_rejects_uncertain_or_low_confidence_answers():
    from camera_inset import parse_webcam_confirmation
    assert parse_webcam_confirmation('{"webcam": "yes", "confidence": 0.95}') is True
    assert parse_webcam_confirmation('{"webcam": "no", "confidence": 0.95}') is False
    assert parse_webcam_confirmation('{"webcam": "yes", "confidence": 0.5}') is None
    assert parse_webcam_confirmation('{"webcam": "uncertain", "confidence": 0.95}') is None
    assert parse_webcam_confirmation('not json') is None


@pytest.mark.parametrize('verdict,expected', [
    ('{"webcam":"yes","confidence":0.95}', True),
    ('{"webcam":"no","confidence":0.95}', False),
    ('{"webcam":"uncertain","confidence":0.95}', None),
])
def test_webcam_verifier_focuses_on_candidate_and_retains_guard(monkeypatch, verdict, expected):
    import sys
    import types as pytypes
    import numpy as np
    import cv2
    genai = pytest.importorskip('google.genai')
    import camera_inset

    class Capture:
        def __init__(self, _path): pass
        def get(self, _prop): return 100
        def set(self, *_args): pass
        def read(self): return True, np.zeros((100, 200, 3), dtype=np.uint8)
        def release(self): pass

    calls = []
    class Models:
        def generate_content(self, **kwargs):
            calls.append(kwargs)
            return pytypes.SimpleNamespace(text=verdict)

    monkeypatch.setenv('GEMINI_API_KEY', 'test-only')
    monkeypatch.setattr(cv2, 'VideoCapture', Capture)
    monkeypatch.setattr(genai, 'Client', lambda **kwargs: pytypes.SimpleNamespace(models=Models()))
    monkeypatch.setitem(sys.modules, 'gemini_worker', pytypes.SimpleNamespace(raise_if_blocked=lambda _r: None))
    assert camera_inset.confirm_webcam('fixture.mp4', (0, 0, 50, 50)) is expected
    content = calls[0]['contents']
    assert 'Judge only the candidate close-up' in content[0]
    assert content[1] == 'Candidate close-up:'
    assert content[3] == 'Full frame for context:'


class TestInsetFiltergraph:
    def test_reference_solid_background_is_used_for_camera_layout(self):
        graph = inset_filtergraph(1920, 1080, 1080, 1920, (1500, 880, 356, 200),
                                  template_background={"mode": "solid", "color": "#123456"})
        assert "drawbox=color=0x123456" in graph

    @pytest.mark.skipif(not shutil.which("ffmpeg"), reason="FFmpeg is required")
    def test_reference_camera_above_gameplay_renders_the_expected_regions(self, tmp_path):
        source = tmp_path / "gameplay.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                        "color=red:s=320x180:r=24:d=1,drawbox=x=240:y=0:w=80:h=60:color=blue:t=fill",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(source)], check=True)
        graph = inset_filtergraph(320, 180, 180, 320, (240, 0, 80, 60),
                                  camera_ratio=0.4, camera_on_top=True)
        frame = subprocess.run(["ffmpeg", "-v", "error", "-i", str(source),
                                "-filter_complex", graph, "-map", "[v]", "-frames:v", "1",
                                "-pix_fmt", "rgb24", "-f", "rawvideo", "-"],
                               check=True, capture_output=True).stdout
        pixel = lambda x, y: frame[(y * 180 + x) * 3:(y * 180 + x + 1) * 3]
        camera = pixel(90, 80)
        screen = pixel(30, 200)
        assert camera[2] > camera[0] * 2
        assert screen[0] > screen[2] * 2

    def test_camera_can_be_placed_above_screen_for_a_reference_layout(self):
        graph = inset_filtergraph(1920, 1080, 1080, 1920, (1500, 880, 356, 200),
                                  camera_on_top=True)
        assert "[bg][cam]overlay=x=0:y=353[withcamera]" in graph
        assert "[withcamera][screen]overlay=x=0:y=959" in graph

    def test_explicit_reference_camera_ratio_can_fill_half_the_canvas(self):
        graph = inset_filtergraph(1920, 1080, 1080, 1920, (1500, 880, 356, 200),
                                  camera_ratio=0.5, camera_on_top=True)
        cam = graph.split("[ca]")[-1].split("[cam]")[0]
        assert "crop=w=356:h=200:x=1500:y=880" in cam
        assert "scale=1080:606" in cam

    def test_large_reference_camera_does_not_stretch_gameplay(self):
        graph = inset_filtergraph(1920, 1080, 1080, 1920, (1500, 880, 356, 200),
                                  camera_ratio=0.75, camera_on_top=True)
        screen = graph.split("[sa]")[-1].split("[screen]")[0]
        width, height = (int(v) for v in screen.split("scale=")[1].split(":")[:2])
        assert abs(width / height - 1920 / 1080) < 0.01

    def test_graph_places_screen_and_camera(self):
        graph = inset_filtergraph(1920, 1080, 1080, 1920, (1500, 880, 350, 200))
        assert "split=3" in graph
        assert "[screen]" in graph and "[cam]" in graph
        assert graph.endswith("[v]")

    def test_screen_band_is_never_cropped(self):
        # The whole point: a game HUD or a desktop keeps its edges.
        graph = inset_filtergraph(1920, 1080, 1080, 1920, (1500, 880, 350, 200))
        screen = graph.split("[sa]")[-1].split("[screen]")[0]
        assert "crop" not in screen
        assert "scale=1080:608" in screen

    def test_camera_band_keeps_the_inset_aspect(self):
        # A 16:9 inset must not be stretched into a wider band; that shows up
        # instantly on a face.
        graph = inset_filtergraph(1920, 1080, 1080, 1920, (1500, 880, 356, 200))
        cam = graph.split("[ca]")[-1].split("[cam]")[0]
        crop_w = int(cam.split("w=")[1].split(":")[0])
        crop_h = int(cam.split("h=")[1].split(":")[0])
        band_h = int(cam.split("scale=1080:")[1].split("[")[0])
        assert abs((crop_w / crop_h) - (1080 / band_h)) < 0.05

    def test_camera_band_is_capped(self):
        # A near-square inset would otherwise claim most of the frame.
        graph = inset_filtergraph(1920, 1080, 1080, 1920, (1500, 700, 300, 290))
        band_h = int(graph.split("[cam]")[0].split("scale=1080:")[-1])
        assert band_h <= 1920 * 0.40 + 2

    def test_crop_coordinates_stay_inside_the_source(self):
        graph = inset_filtergraph(1920, 1080, 1080, 1920, (1850, 1000, 70, 80))
        cam = graph.split("[ca]")[-1].split("[cam]")[0]
        x = int(cam.split("x=")[1].split(":")[0])
        w = int(cam.split("w=")[1].split(":")[0])
        assert x >= 0 and x + w <= 1920

    def test_every_dimension_is_even(self):
        graph = inset_filtergraph(1920, 1080, 1080, 1920, (1501, 881, 351, 201))
        cam = graph.split("[ca]")[-1].split("[cam]")[0]
        for key in ("w=", "h=", "x=", "y="):
            assert int(cam.split(key)[1].split(":")[0].split(",")[0]) % 2 == 0


def test_explicit_camera_ratio_places_seam_at_requested_position():
    import camera_inset
    top = camera_inset.inset_filtergraph(320, 180, 180, 320, (240, 0, 80, 60), camera_ratio=0.2, camera_on_top=True)
    bottom = camera_inset.inset_filtergraph(320, 180, 180, 320, (240, 0, 80, 60), camera_ratio=0.2, camera_on_top=False)
    assert "crop=w=80:h=60:x=240:y=0,scale=84:64[cam]" in top
    assert "[bg][cam]overlay=x=48:y=0" in top
    assert "[bg][cam]overlay=x=48:y=256" in bottom
