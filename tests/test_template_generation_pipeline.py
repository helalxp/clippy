"""Exercise the generation worker with deterministic clip selection and real FFmpeg."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from template_system.models import TemplateDocument, TemplateRecipe
from template_system.storage import LocalTemplateStorage


@pytest.mark.skipif(
    not shutil.which('ffmpeg') or not shutil.which('ffprobe')
    or any(importlib.util.find_spec(name) is None for name in ('cv2', 'ultralytics', 'mediapipe', 'scenedetect')),
    reason='The packaged generation runtime and FFmpeg are required',
)
@pytest.mark.parametrize("source_mode", ["normal", "retry-file", "retry-url"])
def test_generation_worker_applies_selected_template_to_generated_clip(tmp_path, monkeypatch, source_mode):
    root = Path(__file__).resolve().parents[1]
    retry_provider = source_mode != 'normal'
    output = tmp_path / 'job'
    output.mkdir()
    source = (output if source_mode == 'retry-url' else tmp_path) / 'source.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                    'testsrc2=size=320x240:rate=24:duration=4', '-c:v', 'libx264',
                    '-pix_fmt', 'yuv420p', str(source)], check=True)
    template = TemplateDocument(id='tpl_pipeline001', name='Yellow captions',
        recipe=TemplateRecipe.model_validate({'canvas': {'width': 320, 'height': 240, 'fps': 24},
            'captions': {'enabled': True, 'font_color': '#FFFF00'},
            'hook': {'enabled': True, 'text': 'Reference words'}}))
    LocalTemplateStorage(output / 'templates').create(template)
    transcript = {'language': 'en', 'segments': [{'start': 0, 'end': 4, 'text': 'hello new clip',
        'words': [{'word': ' hello', 'start': 0.6, 'end': 1.0},
                  {'word': ' new', 'start': 1.1, 'end': 1.5},
                  {'word': ' clip', 'start': 1.6, 'end': 2.0}]}]}
    transcript_path = tmp_path / 'transcript.json'
    transcript_path.write_text(json.dumps(transcript), encoding='utf-8')
    wrapper = tmp_path / 'run_generation.py'
    wrapper.write_text('''
import builtins, json, os, runpy, sys
root, source, output, transcript = sys.argv[1:]
sys.path.insert(0, root)
os.chdir(root)
import ultralytics
ultralytics.YOLO = lambda *args, **kwargs: None
import mediapipe as mp
mp.solutions.face_detection.FaceDetection = lambda *args, **kwargs: None
real_print = builtins.print
def print_after_metadata(*args, **kwargs):
    if args and str(args[0]).startswith("CLIP_READY "):
        with open(os.path.join(output, "source_metadata.json"), encoding="utf-8") as handle:
            assert json.load(handle)["shorts"][0]["template_application"]["template_id"] == "tpl_pipeline001"
    return real_print(*args, **kwargs)
builtins.print = print_after_metadata
sys.argv = [os.path.join(root, "main.py"), "-o", output,
            "--format", "horizontal", "--template-id", "tpl_pipeline001"]
if os.environ.get("TEST_SOURCE_URL"):
    sys.argv.extend(["--url", "https://example.com/video", "--keep-original"])
else:
    sys.argv.extend(["-i", source])
if os.environ.get("TEST_RETRY_GEMINI"):
    sys.argv.append("--retry-gemini")
else:
    sys.argv.extend(["--transcript", transcript])

def fail_gemini(*args):
    from gemini_worker import TemporaryGenerationError
    raise TemporaryGenerationError("mocked Gemini outage")

def forbid_transcribing(*args):
    raise AssertionError("Retry must reuse existing transcript")

def pretend_download(*args, **kwargs):
    assert not os.environ.get("TEST_RETRY_GEMINI"), "Retry must not download again"
    return source, "source"
target_line = next(i for i, line in enumerate(open(os.path.join(root, "main.py"), encoding="utf-8"), 1)
                   if "args = parser.parse_args()" in line)
def trace(frame, event, arg):
    if event == "line" and frame.f_code.co_filename.endswith("main.py") and "args" not in frame.f_globals:
        if frame.f_lineno == target_line:
            frame.f_globals["speech_is_sparse"] = lambda *args: False
            frame.f_globals["transcribe_video"] = forbid_transcribing
            frame.f_globals["download_youtube_video"] = pretend_download
            if os.environ.get("TEST_GEMINI_UNAVAILABLE"):
                frame.f_globals["get_viral_clips"] = fail_gemini
            else:
                frame.f_globals["get_viral_clips"] = lambda *args: {"shorts": [
                    {"start": 0.5, "end": 2.5, "viral_hook_text": "New clip hook",
                     "video_title_for_youtube_short": "Generated"}]}
            sys.settrace(None)
    return trace
sys.settrace(trace)
runpy.run_path(os.path.join(root, "main.py"), run_name="__main__")
''', encoding='utf-8')
    env = {**os.environ, 'CLIPPY_DESKTOP_MODE': '1', 'AUTO_LAYOUT': '0', 'AUTO_CAPTIONS': '0',
           'CLIP_WORKERS': '1', 'YOLO_CONFIG_DIR': str(tmp_path / 'ultralytics')}
    cmd = [sys.executable, str(wrapper), str(root), str(source), str(output), str(transcript_path)]
    run_options = dict(capture_output=True, text=True, encoding='utf-8',
                       errors='replace', timeout=180)
    if source_mode == 'retry-url':
        env['TEST_SOURCE_URL'] = '1'
    if retry_provider:
        from generation_retry import EXIT_CODE
        failed = subprocess.run(cmd, env={**env, 'TEST_GEMINI_UNAVAILABLE': '1'}, **run_options)
        assert failed.returncode == EXIT_CODE, failed.stdout + failed.stderr
        assert not list(output.glob('*_metadata.json'))
        assert (output / '.transcript_checkpoint.json').exists()
        transcript_path.unlink()  # the retry must use its own saved transcript
        env['TEST_RETRY_GEMINI'] = '1'
    result = subprocess.run(cmd, env=env, **run_options)
    assert result.returncode == 0, result.stdout + result.stderr
    if retry_provider:
        assert "Reusing the prepared source for Gemini retry." in result.stdout
        assert "Reusing the transcript for Gemini retry." in result.stdout
        assert not (output / '.gemini-clip-retry.json').exists()
    metadata = json.loads((output / 'source_metadata.json').read_text())
    clip = metadata['shorts'][0]
    assert clip['template_application']['template_id'] == template.id
    assert clip['template_application']['resolved_recipe']['hook']['text'] == 'New clip hook'
    assert clip['caption_style']['font_color'] == '#FFFF00'
    ready = next(line.split(' ', 2)[2] for line in result.stdout.splitlines() if line.startswith('CLIP_READY '))
    assert (output / ready).is_file()
    assert ready.startswith('subtitled_') and 'hooked_' in ready

    # Exercise the real subtitle endpoint against the generated layers.
    import asyncio
    import httpx
    import app as app_module
    monkeypatch.setattr(app_module, 'OUTPUT_DIR', str(tmp_path))
    clip['video_url'] = f'/videos/job/{ready}'
    monkeypatch.setitem(app_module.jobs, 'job', {'status': 'completed', 'user_id': None,
                        'watermark': False, 'result': {'clips': [dict(clip)]}})

    async def edit_caption():
        transport = httpx.ASGITransport(app=app_module.app)
        async with httpx.AsyncClient(transport=transport, base_url='http://testserver') as client:
            return await client.post('/api/subtitle', json={
                'job_id': 'job', 'clip_index': 0, 'input_filename': ready,
                'style': 'karaoke', 'font_name': 'Arial', 'font_size': 18,
                'font_color': '#00FF00', 'effect': 'none'})

    response = asyncio.run(edit_caption())
    assert response.status_code == 200, response.text
    edited_name = response.json()['new_video_url'].split('/')[-1]
    assert edited_name.startswith('subtitled_') and 'hooked_' in edited_name
    assert ready not in edited_name  # the original captions were replaced
    assert (output / edited_name).is_file()
    updated = json.loads((output / 'source_metadata.json').read_text())['shorts'][0]
    assert updated['caption_style']['font_color'] == '#00FF00'

    async def trim_clip():
        transport = httpx.ASGITransport(app=app_module.app)
        async with httpx.AsyncClient(transport=transport, base_url='http://testserver') as client:
            return await client.post('/api/clip/rerender', json={
                'job_id': 'job', 'clip_index': 0, 'segments': [{'start': 0.7, 'end': 2.2}],
                'snap_to_words': False, 'reapply_captions': True})

    response = asyncio.run(trim_clip())
    assert response.status_code == 200, response.text
    trimmed = response.json()['new_video_url'].split('/')[-1]
    assert trimmed.startswith('subtitled_') and 'hooked_' in trimmed and 'recut_' in trimmed
    assert (output / trimmed).is_file()
    updated = json.loads((output / 'source_metadata.json').read_text())['shorts'][0]
    assert updated['caption_style']['font_color'] == '#00FF00'
