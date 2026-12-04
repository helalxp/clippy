import hashlib
import json
import os
import shutil
import subprocess
import threading
import pytest

from template_system.generation import (prepare_clip_template, snapshot_template,
                                        render_generated_template, render_generated_layers,
                                        caption_style_for_editor, read_reference_layout, watermark_clean_base,
                                        apply_saved_font_estimates, persist_generated_clip)
from template_system.models import TemplateAsset, TemplateDocument, TemplateRecipe
from template_system.storage import LocalTemplateStorage


def test_generated_clip_uses_its_own_hook_and_word_times():
    template = TemplateDocument(
        id="tpl_generation01", name="Reference",
        recipe=TemplateRecipe.model_validate({
            "captions": {"enabled": True, "font_color": "#FFFF00"},
            "hook": {"enabled": True, "text": "Reference words"},
        }),
    )
    transcript = {"language": "en", "segments": [{"words": [
        {"word": " hello", "start": 10.2, "end": 10.7},
        {"word": " outside", "start": 15.0, "end": 15.5},
    ]}]}
    plan = prepare_clip_template(template, transcript, 10, 12, "New clip hook")
    assert plan.recipe.captions.font_color == "#FFFF00"
    assert plan.recipe.hook.text == "New clip hook"
    assert plan.transcript["segments"][0]["words"] == [
        {"word": " hello", "start": 0.2, "end": 0.7}
    ]
    assert template.recipe.hook.text == "Reference words"


def test_caption_style_can_be_reused_by_clip_editor():
    style = caption_style_for_editor({"font_family": "Arial", "font_size_ratio": 0.05,
        "font_color": "#FFFF00", "highlight_color": "#FF0000", "outline_color": "#000000",
        "outline_ratio": 0.01, "shadow_ratio": 0, "position": "top", "max_lines": 2,
        "word_highlight": True, "uppercase": False, "reveal_by_word": True},
        {"safe_top": 0.1, "safe_bottom": 0.08})
    assert style["font_name"] == "Arial"
    assert style["font_color"] == "#FFFF00"
    assert style["font_size"] == 14
    assert style["position"] == "top"
    assert style["reveal"] is True
    assert style["margin_v"] == 29


def test_custom_watermark_is_kept_beneath_editable_caption_layers(tmp_path):
    source = tmp_path / "clip.mp4"
    source.write_bytes(b"clean")

    def watermarker(path, logo):
        output = tmp_path / "marked.mp4"
        output.write_bytes(b"marked")
        return str(output)

    watermark_clean_base(source, tmp_path / "logo.png", watermarker)
    assert source.read_bytes() == b"marked"
    assert next(tmp_path.glob("template_unmarked_*_clip.mp4")).read_bytes() == b"clean"


def test_failed_custom_watermark_preserves_the_original(tmp_path):
    source = tmp_path / "clip.mp4"
    source.write_bytes(b"clean")
    with pytest.raises(RuntimeError):
        watermark_clean_base(source, tmp_path / "logo.png", lambda *_: None)
    assert source.read_bytes() == b"clean"


def test_ready_clips_persist_without_overwriting_other_clip_updates(tmp_path):
    path = tmp_path / 'metadata.json'
    path.write_text(json.dumps({'shorts': [{'title': 'one'}, {'title': 'two'}]}))
    lock = threading.Lock()
    threads = [threading.Thread(target=persist_generated_clip,
        args=(path, i, {'title': str(i), 'template_application': {'template_id': 'tpl_1'}}, lock))
        for i in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    metadata = json.loads(path.read_text())
    assert [clip['title'] for clip in metadata['shorts']] == ['0', '1']
    assert all('template_application' in clip for clip in metadata['shorts'])


def test_reference_layout_uses_only_accepted_composition(tmp_path):
    archive = {"reviewed_report": {"compositions": [
        {"id": "one", "kind": "stacked", "description": "Camera above gameplay", "subject_regions": []}
    ]}, "review": {"items": [{"target_type": "compositions", "target_id": "one", "decision": "accepted"}]}}
    data = json.dumps(archive).encode()
    asset = TemplateAsset(id="reference_report", path="assets/report.json", media_type="application/json",
                          size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
    library = LocalTemplateStorage(tmp_path / "library")
    template = TemplateDocument(id="tpl_layout0001", name="Stacked", assets=[asset])
    library.create(template, asset_payloads={"reference_report": data})
    intent = read_reference_layout(library, template.id)
    assert intent.camera_on_top is True


def test_unreviewed_layout_is_not_applied(tmp_path):
    archive = {"reviewed_report": {"compositions": [
        {"id": "one", "kind": "stacked", "description": "Camera above gameplay", "subject_regions": []}
    ]}, "review": {"items": [{"target_type": "compositions", "target_id": "one", "decision": "rejected"}]}}
    data = json.dumps(archive).encode()
    asset = TemplateAsset(id="reference_report", path="assets/report.json", media_type="application/json",
                          size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
    library = LocalTemplateStorage(tmp_path / "library")
    library.create(TemplateDocument(id="tpl_layout0002", name="Rejected", assets=[asset]),
                   asset_payloads={"reference_report": data})
    assert read_reference_layout(library, "tpl_layout0002") is None


def test_existing_saved_template_uses_its_accepted_font_estimate(tmp_path):
    archive = {"reviewed_report": {"text_regions": [{"id": "c", "role": "caption",
        "typography": {"font_candidates": [{"family": "Montserrat", "confidence": "high"}]}}]},
        "review": {"items": [{"target_type": "text_regions", "target_id": "c", "decision": "accepted"}]}}
    data = json.dumps(archive).encode()
    asset = TemplateAsset(id="reference_report", path="assets/report.json", media_type="application/json",
                          size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
    library = LocalTemplateStorage(tmp_path / "library")
    template = TemplateDocument(id="tpl_oldfont001", name="Saved", assets=[asset],
        origin={"kind": "reference_video"}, recipe={"captions": {"enabled": True}})
    library.create(template, asset_payloads={"reference_report": data})
    adapted, warnings = apply_saved_font_estimates(library, template)
    assert adapted.recipe.captions.font_family == "Montserrat"
    assert library.get(template.id).recipe.captions.font_family == "Arial"
    assert any("estimated" in warning.lower() for warning in warnings)


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg required")
def test_existing_font_estimate_is_applied_during_generation(tmp_path):
    archive = {"reviewed_report": {"text_regions": [{"id": "c", "role": "caption",
        "typography": {"font_candidates": [{"family": "Arial", "confidence": "high"}]}}]},
        "review": {"items": [{"target_type": "text_regions", "target_id": "c", "decision": "accepted"}]}}
    data = json.dumps(archive).encode()
    asset = TemplateAsset(id="reference_report", path="assets/report.json", media_type="application/json",
                          size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
    library = LocalTemplateStorage(tmp_path / "library")
    template = TemplateDocument(id="tpl_oldfont002", name="Saved", assets=[asset],
        origin={"kind": "reference_video"}, recipe={"captions": {"enabled": True}})
    library.create(template, asset_payloads={"reference_report": data})
    source = tmp_path / 'clip.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
        'color=black:s=320x240:r=24:d=2', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(source)], check=True)
    transcript = {'segments': [{'words': [{'word': ' hello', 'start': 0.2, 'end': 1.5}]}]}
    result = render_generated_layers(library, template.id, source, transcript, 0, 2, '')
    assert any('estimated' in warning.lower() for warning in result.warnings)


@pytest.mark.parametrize("description,expected", [
    ("Webcam on top, gameplay below", True),
    ("Gameplay on top, facecam below", False),
    ("A webcam with gameplay", None),
])
def test_layout_direction_is_only_taken_from_clear_descriptions(tmp_path, description, expected):
    archive = {"reviewed_report": {"compositions": [
        {"id": "one", "kind": "stacked", "description": description, "subject_regions": []}
    ]}, "review": {"items": [{"target_type": "compositions", "target_id": "one", "decision": "accepted"}]}}
    data = json.dumps(archive).encode()
    asset = TemplateAsset(id="reference_report", path="assets/report.json", media_type="application/json",
                          size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
    library = LocalTemplateStorage(tmp_path / "library")
    library.create(TemplateDocument(id="tpl_layout0003", name="Layout", assets=[asset]),
                   asset_payloads={"reference_report": data})
    intent = read_reference_layout(library, "tpl_layout0003")
    assert (None if intent is None else intent.camera_on_top) is expected


def test_missing_generated_hook_does_not_copy_reference_words():
    template = TemplateDocument(
        id="tpl_generation02", name="Reference",
        recipe=TemplateRecipe.model_validate({"hook": {"enabled": True, "text": "Reference words"}}),
    )
    plan = prepare_clip_template(template, {}, 0, 2, "")
    assert not plan.recipe.hook.enabled
    assert any("hook" in warning.lower() for warning in plan.warnings)


def test_silent_clip_omits_captions_and_reports_why():
    template = TemplateDocument(id="tpl_silent0001", name="Captions",
        recipe=TemplateRecipe.model_validate({"captions": {"enabled": True}}))
    plan = prepare_clip_template(template, {}, 0, 2, "")
    assert not plan.recipe.captions.enabled
    assert any("caption" in warning.lower() for warning in plan.warnings)


def test_unsupported_caption_position_uses_nearest_anchor_with_warning():
    template = TemplateDocument(id="tpl_position01", name="Caption position",
        recipe=TemplateRecipe.model_validate({"captions": {"enabled": True, "position": "custom",
                                                            "anchor_y": 0.2}}))
    transcript = {"segments": [{"words": [{"word": " hi", "start": 0, "end": 1}]}]}
    plan = prepare_clip_template(template, transcript, 0, 2, "")
    assert plan.recipe.captions.position == "top"
    assert any("caption" in warning.lower() for warning in plan.warnings)


def test_unsupported_transition_is_reported_and_other_style_is_preserved():
    template = TemplateDocument(id="tpl_fallback01", name="Transition",
        recipe=TemplateRecipe.model_validate({
            "transitions": [{"kind": "fade", "at_seconds": 1}],
            "captions": {"enabled": True, "font_color": "#FFFF00"},
        }))
    transcript = {"segments": [{"words": [{"word": " hi", "start": 0, "end": 1}]}]}
    plan = prepare_clip_template(template, transcript, 0, 2, "")
    assert plan.recipe.transitions == []
    assert plan.recipe.captions.font_color == "#FFFF00"
    assert any("transition" in warning.lower() for warning in plan.warnings)


def test_effect_outside_shorter_clip_is_omitted():
    template = TemplateDocument(id="tpl_timing0001", name="Late effect",
        recipe=TemplateRecipe.model_validate({"motion": [
            {"kind": "punch_in", "start_seconds": 5, "end_seconds": 6}]}))
    plan = prepare_clip_template(template, {}, 0, 2, "")
    assert plan.recipe.motion == []
    assert any("motion" in warning.lower() for warning in plan.warnings)


def test_unsupported_effect_is_approximated_without_losing_color_adjustment():
    template = TemplateDocument(id="tpl_effect0001", name="Effect",
        recipe=TemplateRecipe.model_validate({"effects": [{"start_seconds": 0, "end_seconds": 2,
                                                              "zoom": 1.5, "saturation": 0.7}]}))
    plan = prepare_clip_template(template, {}, 0, 2, "")
    assert plan.recipe.effects[0].zoom == 1
    assert plan.recipe.effects[0].saturation == 0.7
    assert any("effect" in warning.lower() for warning in plan.warnings)


def test_job_snapshot_keeps_the_selected_revision_after_library_changes(tmp_path):
    library = LocalTemplateStorage(tmp_path / "library")
    template = TemplateDocument(id="tpl_snapshot01", name="Original")
    library.create(template)
    job_library = snapshot_template(library, template.id, template.revision, tmp_path / "job")
    library.update(template.model_copy(update={"name": "Changed", "revision": 2}), expected_revision=1)
    assert job_library.get(template.id).name == "Original"
    assert job_library.get(template.id).revision == 1


def test_snapshot_rejects_stale_selection(tmp_path):
    library = LocalTemplateStorage(tmp_path / "library")
    library.create(TemplateDocument(id="tpl_snapshot02", name="Current", revision=2))
    with pytest.raises(ValueError, match="revision"):
        snapshot_template(library, "tpl_snapshot02", 1, tmp_path / "job")


def test_snapshot_preserves_template_assets(tmp_path):
    data = b"font bytes for integrity verification"
    asset = TemplateAsset(id="font", path="fonts/test.ttf", media_type="font/ttf",
                          size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
    template = TemplateDocument(id="tpl_snapshot03", name="With font", assets=[asset],
                                recipe=TemplateRecipe.model_validate({"captions": {
                                    "enabled": True, "font_asset_id": "font"}}))
    library = LocalTemplateStorage(tmp_path / "library")
    library.create(template, asset_payloads={"font": data})
    job_library = snapshot_template(library, template.id, 1, tmp_path / "job")
    _, copied = job_library.get_asset(template.id, "font")
    assert copied.read_bytes() == data


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
                    reason="FFmpeg is required")
def test_generated_template_renders_new_clip_with_its_own_caption(tmp_path):
    source, output = tmp_path / "source.mp4", tmp_path / "styled.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    "color=c=black:s=320x240:r=24:d=2", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(source)], check=True)
    library = LocalTemplateStorage(tmp_path / "library")
    template = TemplateDocument(id="tpl_generation03", name="Yellow captions",
        recipe=TemplateRecipe.model_validate({"canvas": {"width": 320, "height": 240, "fps": 24},
                                             "captions": {"enabled": True, "font_color": "#FFFF00"}}))
    library.create(template)
    transcript = {"segments": [{"words": [{"word": " hello", "start": 10.2, "end": 11.5}]}]}
    result = render_generated_template(library, template.id, source, output, transcript, 10, 12, "")
    assert output.is_file()
    assert result.render.width == 320
    assert result.resolved_recipe.captions.font_color == "#FFFF00"
    assert source.is_file()
    frame = subprocess.run(["ffmpeg", "-v", "error", "-ss", "0.6", "-i", str(output),
                            "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                           check=True, capture_output=True).stdout
    assert any(value > 64 for value in frame)


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg is required")
def test_template_keeps_the_generation_pipeline_layout(tmp_path):
    source, output = tmp_path / "framed.mp4", tmp_path / "styled.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    "color=c=blue:s=320x240:r=24:d=1", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(source)], check=True)
    library = LocalTemplateStorage(tmp_path / "library")
    template = TemplateDocument(id="tpl_framed0001", name="Portrait",
        recipe=TemplateRecipe.model_validate({"canvas": {"width": 180, "height": 320}}))
    library.create(template)
    result = render_generated_template(library, template.id, source, output, {}, 0, 1, "", framed=True)
    assert (result.render.width, result.render.height) == (320, 240)


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg is required")
def test_generated_template_can_render_a_hook_on_windows(tmp_path):
    source, output = tmp_path / "source.mp4", tmp_path / "hook.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    "color=c=black:s=320x240:r=24:d=2", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(source)], check=True)
    library = LocalTemplateStorage(tmp_path / "library")
    template = TemplateDocument(id="tpl_hook000001", name="Hook",
        recipe=TemplateRecipe.model_validate({"canvas": {"width": 320, "height": 240, "fps": 24},
                                             "hook": {"enabled": True, "text": "Reference"}}))
    library.create(template)
    result = render_generated_template(library, template.id, source, output, {}, 0, 2, "New hook")
    assert result.resolved_recipe.hook.text == "New hook"
    assert output.is_file()


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg is required")
def test_template_caption_and_hook_remain_individually_editable(tmp_path):
    source = tmp_path / "video_clip_1.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    "color=c=black:s=320x240:r=24:d=2", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(source)], check=True)
    library = LocalTemplateStorage(tmp_path / "library")
    library.create(TemplateDocument(id="tpl_layers0001", name="Layers",
        recipe=TemplateRecipe.model_validate({"canvas": {"width": 320, "height": 240, "fps": 24},
            "captions": {"enabled": True}, "hook": {"enabled": True, "text": "Reference"}})))
    transcript = {"segments": [{"words": [{"word": " hi", "start": 0.2, "end": 1.5}]}]}
    result = render_generated_layers(library, "tpl_layers0001", source, transcript, 0, 2, "New hook")
    assert source.is_file()
    assert result.hook_path.is_file()
    assert result.output_path.is_file()
    assert result.hook_path.name.startswith("hooked_")
    assert result.output_path.name.endswith(result.hook_path.name)
    assert result.output_path.name.startswith("subtitled_")


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg is required")
def test_recut_can_reapply_template_hook_without_burning_captions_twice(tmp_path):
    source = tmp_path / "recut_1_video_clip_1.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    "color=black:s=320x240:r=24:d=2", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(source)], check=True)
    library = LocalTemplateStorage(tmp_path / "library")
    template = TemplateDocument(id="tpl_recut00001", name="Layers",
        recipe=TemplateRecipe.model_validate({"canvas": {"width": 320, "height": 240, "fps": 24},
            "captions": {"enabled": True}, "hook": {"enabled": True, "text": "Reference"}}))
    library.create(template)
    transcript = {"segments": [{"words": [{"word": " hi", "start": 0.2, "end": 1.5}]}]}
    result = render_generated_layers(library, template.id, source, transcript, 0, 2, "New hook",
                                     render_visuals=False, render_captions=False)
    assert result.output_path == result.hook_path
    assert result.output_path.name.startswith("hooked_")
    assert not list(tmp_path.glob("subtitled_*.mp4"))


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg is required")
def test_unsupported_safe_area_is_approximated_with_a_warning(tmp_path):
    source = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    "color=black:s=320x240:r=24:d=2", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(source)], check=True)
    library = LocalTemplateStorage(tmp_path / "library")
    library.create(TemplateDocument(id="tpl_safearea01", name="Safe area",
        recipe=TemplateRecipe.model_validate({"canvas": {"width": 320, "height": 240, "safe_left": 0.15},
            "hook": {"enabled": True, "text": "Reference"}})))
    result = render_generated_layers(library, "tpl_safearea01", source, {}, 0, 2, "New hook")
    assert result.output_path.is_file()
    assert any("safe" in warning.lower() for warning in result.warnings)


@pytest.mark.skipif(os.name != 'nt' or not shutil.which('ffmpeg') or not shutil.which('ffprobe'),
                    reason='Windows font fallback and FFmpeg required')
def test_unavailable_font_uses_a_named_bundled_fallback(tmp_path):
    source = tmp_path / 'clip.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                    'color=black:s=320x240:r=24:d=2', '-c:v', 'libx264',
                    '-pix_fmt', 'yuv420p', str(source)], check=True)
    library = LocalTemplateStorage(tmp_path / 'library')
    library.create(TemplateDocument(id='tpl_fontfallback', name='Missing font',
        recipe=TemplateRecipe.model_validate({'captions': {'enabled': True,
            'font_family': 'Definitely Missing Clippy Font'}})))
    transcript = {'segments': [{'words': [{'word': ' hello', 'start': 0.2, 'end': 1.5}]}]}
    result = render_generated_layers(library, 'tpl_fontfallback', source, transcript, 0, 2, '')
    assert result.metadata['resolved_recipe']['captions']['font_family'] == 'Montserrat'
    assert any('Montserrat' in warning for warning in result.warnings)
