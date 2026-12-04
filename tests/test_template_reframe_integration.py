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
                        lambda _: (240, 0, 80, 60) if has_camera else None)
    monkeypatch.setattr(reframe_v2.camera_inset, 'confirm_webcam', lambda *args: True)
    monkeypatch.setattr(reframe_v2.camera_inset, 'present_in_scene', lambda *args: True)

    assert reframe_v2.render(str(source), str(output), 9 / 16,
                             template_layout=ReferenceLayout(camera_on_top=True, camera_ratio=0.4))
    ranges = layout_ranges.read(str(output))
    assert ranges[0]['layout'] == ('inset' if has_camera else 'general')
    if has_camera:
        pixels = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(output), '-frames:v', '1',
                                 '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-'],
                                check=True, capture_output=True).stdout
        def pixel(x, y):
            return pixels[(y * 180 + x) * 3:(y * 180 + x + 1) * 3]
        camera, screen = pixel(90, 80), pixel(30, 200)
        assert camera[2] > camera[0] * 2
        assert screen[0] > screen[2] * 2
