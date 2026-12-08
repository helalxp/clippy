"""Real FFmpeg render of the template layout with deterministic detector results."""
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

import layout_ranges
import reframe_v2
from template_system.generation import ReferenceLayout


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'), reason='FFmpeg required')
@pytest.mark.parametrize('has_camera', [True, False])
def test_stacked_template_adapts_to_each_source(tmp_path, monkeypatch, has_camera):
    source, output = tmp_path / 'source.mp4', tmp_path / 'clip.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                    'color=red:s=320x180:r=24:d=2,drawbox=x=240:y=0:w=80:h=60:color=blue:t=fill',
                    '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(source)], check=True)
    timecode = lambda frame: SimpleNamespace(get_frames=lambda: frame)
    fake_main = SimpleNamespace(
        detect_scenes=lambda _: ([(timecode(0), timecode(48))], 24),
        get_video_resolution=lambda _: (320, 180),
        analyze_scenes_strategy=lambda *_: ['GENERAL'],
        SmoothedCameraman=lambda *args, **kwargs: SimpleNamespace(crop_width=100, crop_height=180),
        SpeakerTracker=lambda **kwargs: SimpleNamespace(),
        watermark_logo_path=lambda: None,
    )
    monkeypatch.setitem(sys.modules, 'main', fake_main)
    monkeypatch.setattr(reframe_v2, 'DELIVERY_MIN_WIDTH', 180)
    monkeypatch.setattr(reframe_v2, '_analyze_trajectory', lambda *args: [0] * 48)
    monkeypatch.setattr(reframe_v2.split_layout, 'detect_split_scenes', lambda *args: {})
    monkeypatch.setattr(reframe_v2.screencast_layout, 'ENABLED', False)
    monkeypatch.setattr(reframe_v2.punch_in, 'ENABLED', False)
    monkeypatch.setattr(reframe_v2.camera_inset, 'detect',
                        lambda _, **kwargs: (240, 0, 80, 60) if has_camera else None)
    monkeypatch.setattr(reframe_v2.camera_inset, 'confirm_webcam', lambda *args, **kwargs: True)
    monkeypatch.setattr(reframe_v2.camera_inset, 'present_in_scene', lambda *args: True)

    assert reframe_v2.render(str(source), str(output), 9 / 16,
                             template_layout=ReferenceLayout(camera_on_top=True, camera_ratio=0.4))
    ranges = layout_ranges.read(str(output))
    assert ranges[0]['layout'] == ('inset' if has_camera else 'wide')
    if has_camera:
        pixels = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(output), '-frames:v', '1',
                                 '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-'],
                                check=True, capture_output=True).stdout
        def pixel(x, y):
            return pixels[(y * 180 + x) * 3:(y * 180 + x + 1) * 3]
        camera, screen = pixel(90, 80), pixel(30, 200)
        assert camera[2] > camera[0] * 2
        assert screen[0] > screen[2] * 2


def test_template_layout_is_not_silently_dropped_when_v2_fails(monkeypatch):
    pytest.importorskip('scenedetect')
    import main
    monkeypatch.delenv('REFRAME_ENGINE', raising=False)
    def fail(*args, **kwargs):
        raise ValueError('render failure')
    monkeypatch.setattr(reframe_v2, 'render', fail)
    with pytest.raises(RuntimeError, match='requested framing needs the v2'):
        main.process_video_to_vertical('input.mp4', 'output.mp4',
            template_layout=ReferenceLayout(camera_on_top=True))


def test_template_layout_rejects_v1_engine(monkeypatch):
    pytest.importorskip('scenedetect')
    import main
    monkeypatch.setenv('REFRAME_ENGINE', 'v1')
    with pytest.raises(RuntimeError, match='requires the v2'):
        main.process_video_to_vertical('input.mp4', 'output.mp4',
            template_layout=ReferenceLayout(camera_on_top=True))


@pytest.mark.parametrize('kind', ['two_speakers_stacked', 'two_speakers_side_by_side'])
@pytest.mark.parametrize('detected', [True, False])
def test_speaker_template_uses_local_detector_or_preserves_frame(monkeypatch, detected, kind):
    timecode = lambda frame: SimpleNamespace(get_frames=lambda: frame)
    fake_main = SimpleNamespace(
        detect_scenes=lambda _: ([(timecode(0), timecode(48))], 24),
        get_video_resolution=lambda _: (320, 180),
        analyze_scenes_strategy=lambda *_: ['TRACK'],
        SmoothedCameraman=lambda *args, **kwargs: SimpleNamespace(crop_width=100, crop_height=180),
        SpeakerTracker=lambda **kwargs: SimpleNamespace(),
        watermark_logo_path=lambda: None,
    )
    monkeypatch.setitem(sys.modules, 'main', fake_main)
    monkeypatch.setattr(reframe_v2, '_analyze_trajectory', lambda *args: [0] * 48)
    monkeypatch.setattr(reframe_v2.screencast_layout, 'ENABLED', False)
    monkeypatch.setattr(reframe_v2.punch_in, 'ENABLED', False)
    calls = []
    def detector(video, scenes, strategies, samples=None, force=False):
        calls.append((strategies[:], force))
        return {0: ((80, 75), (240, 75))} if force and detected else {}
    monkeypatch.setattr(reframe_v2.split_layout, 'detect_split_scenes', detector)
    monkeypatch.setattr(reframe_v2, '_run_segment', lambda *args: None)
    monkeypatch.setattr(reframe_v2, '_run', lambda *args: None)
    seen = []
    monkeypatch.setattr(layout_ranges, 'write', lambda path, ranges, **kwargs: seen.extend(ranges))
    assert reframe_v2.render('source.mp4', 'output.mp4', 9 / 16,
        template_layout=ReferenceLayout(camera_on_top=False, kind=kind))
    assert (['GENERAL'], True) in calls
    expected = ('split' if kind == 'two_speakers_stacked' else 'side_by_side') if detected else 'wide'
    assert seen[0][2].lower() == expected


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'), reason='FFmpeg required')
@pytest.mark.parametrize('kind', ['two_speakers_stacked', 'two_speakers_side_by_side'])
def test_speaker_template_renders_equal_panels(tmp_path, monkeypatch, kind):
    source, output = tmp_path / 'source.mp4', tmp_path / 'stack.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
        'color=red:s=320x180:r=24:d=2,drawbox=x=160:y=0:w=160:h=180:color=blue:t=fill',
        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(source)], check=True)
    timecode = lambda frame: SimpleNamespace(get_frames=lambda: frame)
    fake_main = SimpleNamespace(
        detect_scenes=lambda _: ([(timecode(0), timecode(48))], 24),
        get_video_resolution=lambda _: (320, 180),
        analyze_scenes_strategy=lambda *_: ['TRACK'],
        SmoothedCameraman=lambda *a, **kw: SimpleNamespace(crop_width=100, crop_height=180),
        SpeakerTracker=lambda **kw: SimpleNamespace(), watermark_logo_path=lambda: None)
    monkeypatch.setitem(sys.modules, 'main', fake_main)
    monkeypatch.setattr(reframe_v2, 'DELIVERY_MIN_WIDTH', 180)
    monkeypatch.setattr(reframe_v2, '_analyze_trajectory', lambda *args: [0] * 48)
    monkeypatch.setattr(reframe_v2.screencast_layout, 'ENABLED', False)
    monkeypatch.setattr(reframe_v2.punch_in, 'ENABLED', False)
    monkeypatch.setattr(reframe_v2.split_layout, 'detect_split_scenes',
                        lambda *args, **kwargs: {0: ((65, 90), (255, 90))})
    assert reframe_v2.render(str(source), str(output), 9 / 16,
        template_layout=ReferenceLayout(camera_on_top=False, kind=kind))
    pixels = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(output), '-frames:v', '1',
                             '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-'],
                            check=True, capture_output=True).stdout
    pixel = lambda x, y: pixels[(y * 180 + x) * 3:(y * 180 + x + 1) * 3]
    first, second = ((pixel(90, 50), pixel(90, 270)) if kind == 'two_speakers_stacked'
                     else (pixel(45, 160), pixel(135, 160)))
    assert first[0] > 2 * first[2] and second[2] > 2 * second[0]
    assert layout_ranges.read(str(output))[0]['layout'] == ('split' if kind == 'two_speakers_stacked' else 'side_by_side')


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'), reason='FFmpeg required')
@pytest.mark.parametrize('has_camera', [True, False])
def test_picture_in_picture_respects_requested_corner_and_adapts(tmp_path, monkeypatch, has_camera):
    source, output = tmp_path / 'source.mp4', tmp_path / 'pip.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                    'color=red:s=320x180:r=24:d=2,drawbox=x=240:y=0:w=80:h=60:color=blue:t=fill',
                    '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(source)], check=True)
    timecode = lambda frame: SimpleNamespace(get_frames=lambda: frame)
    fake_main = SimpleNamespace(
        detect_scenes=lambda _: ([(timecode(0), timecode(48))], 24),
        get_video_resolution=lambda _: (320, 180), analyze_scenes_strategy=lambda *_: ['TRACK'],
        SmoothedCameraman=lambda *a, **kw: SimpleNamespace(crop_width=100, crop_height=180),
        SpeakerTracker=lambda **kw: SimpleNamespace(), watermark_logo_path=lambda: None)
    monkeypatch.setitem(sys.modules, 'main', fake_main)
    monkeypatch.setattr(reframe_v2, 'DELIVERY_MIN_WIDTH', 180)
    monkeypatch.setattr(reframe_v2, '_analyze_trajectory', lambda *args: [0] * 48)
    monkeypatch.setattr(reframe_v2.split_layout, 'detect_split_scenes', lambda *a: {})
    monkeypatch.setattr(reframe_v2.screencast_layout, 'ENABLED', False)
    monkeypatch.setattr(reframe_v2.punch_in, 'ENABLED', False)
    monkeypatch.setattr(reframe_v2.camera_inset, 'detect', lambda _, **kwargs: (240, 0, 80, 60) if has_camera else None)
    monkeypatch.setattr(reframe_v2.camera_inset, 'confirm_webcam', lambda *a, **kwargs: True)
    monkeypatch.setattr(reframe_v2.camera_inset, 'present_in_scene', lambda *a: True)
    assert reframe_v2.render(str(source), str(output), 9 / 16,
        template_layout=ReferenceLayout(camera_on_top=False, kind='picture_in_picture',
                                        pip_corner='top_left', pip_width_percent=40))
    assert layout_ranges.read(str(output))[0]['layout'] == ('picture_in_picture' if has_camera else 'wide')
    if has_camera:
        pixels = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(output), '-frames:v', '1',
                                 '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-'], check=True, capture_output=True).stdout
        pixel = lambda x, y: pixels[(y * 180 + x) * 3:(y * 180 + x + 1) * 3]
        assert pixel(30, 20)[2] > 2 * pixel(30, 20)[0]
        assert pixel(30, 170)[0] > 2 * pixel(30, 170)[2]


@pytest.mark.parametrize('corner,position', [
    ('top_left', 'x=3:y=3'), ('top_right', 'x=105:y=3'),
    ('bottom_left', 'x=3:y=263'), ('bottom_right', 'x=105:y=263')])
def test_picture_in_picture_corner_positions(corner, position):
    graph = reframe_v2.picture_in_picture_filtergraph(320, 180, 180, 320,
        (240, 0, 80, 60), corner, 40)
    assert f'overlay={position}' in graph
