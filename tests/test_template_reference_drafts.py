from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import datetime, timezone

import pytest
from PIL import Image

import app as app_module

from template_system.jobs import AnalysisJobStore
from template_system.packages import export_template_package, import_template_package
from template_system.reference_drafts import (
    ReferenceDraftError,
    save_reviewed_reference_template,
)
from template_system.reference_report import (
    CompositionObservation,
    EvidenceFrame,
    FontCandidate,
    NormalizedBox,
    ReferenceStyleReport,
    TextRegionObservation,
    TypographyObservation,
)
from template_system.reviews import ReviewDecisionRequest, apply_review_decision
from template_system.storage import LocalTemplateStorage


@pytest.fixture(autouse=True)
def no_font_network(monkeypatch):
    from template_system.adapters import google_fonts
    monkeypatch.setattr(google_fonts, "download_font_bounded", lambda _family, **kwargs: None)


def _create_reviewable_job(tmp_path):
    store = AnalysisJobStore(tmp_path / "analysis")
    staged = store.new_upload_path(".mp4")
    source_bytes = b"reference-video-placeholder"
    staged.write_bytes(source_bytes)
    job = store.create(
        staged,
        original_filename="reference.mp4",
        name="Podcast captions",
        category="Podcast",
        gemini_consent=True,
    )

    evidence_dir = store._job_dir(job["id"]) / "evidence"
    evidence_dir.mkdir()
    image_path = evidence_dir / "frame_001_0000001000ms.png"
    Image.new("RGB", (4, 4), (255, 255, 255)).save(image_path, format="PNG")
    frame_bytes = image_path.read_bytes()
    source_fingerprint = hashlib.sha256(source_bytes).hexdigest()

    report = ReferenceStyleReport(text_regions=[TextRegionObservation(
        id="caption-main",
        role="caption",
        visible_text="Original words",
        box=NormalizedBox(x=0.1, y=0.7, width=0.8, height=0.12),
        typography=TypographyObservation(
            size_ratio=0.05,
            fill_color="#FFFFFF",
            highlight_color="#FFCC00",
            outline_color="#111111",
            line_count=2,
        ),
        evidence=[EvidenceFrame(asset_id="reference_frame_001", timestamp_ms=1000)],
        confidence="high",
    )])
    store.save_report(job["id"], {
        "schema_version": 1,
        "deterministic": {
            "technical": {
                "source_name": "source.mp4",
                "source_fingerprint": "sha256:" + source_fingerprint,
                "file_size_bytes": len(source_bytes),
                "duration_seconds": 12.0,
                "width": 1920,
                "height": 1080,
                "frame_rate": 30.0,
                "pixel_aspect_ratio": 1.0,
                "video_codec": "h264",
                "pixel_format": "yuv420p",
                "has_audio": False,
                "audio_codec": None,
                "audio_channels": None,
                "audio_sample_rate": None,
                "rotation_degrees": 0,
                "video_stream_count": 1,
                "audio_stream_count": 0,
                "other_stream_types": [],
            },
            "scene_boundaries_seconds": [4.0, 8.0],
            "samples": [{
                "asset_id": "reference_frame_001",
                "timestamp_ms": 1000,
                "width": 4,
                "height": 4,
                "sha256": hashlib.sha256(frame_bytes).hexdigest(),
                "size_bytes": len(frame_bytes),
            }],
            "visual_measurements": [],
            "coverage": {"media_probe": 1.0, "frame_sampling": 1.0},
            "status": "complete",
            "limitations": [],
        },
        "ai_status": "complete",
        "ai_report": report.model_dump(mode="json"),
    })
    store.update(
        job["id"],
        status="completed",
        stage="completed",
        progress=100,
        ai_status="complete",
        completed_at=datetime.now(timezone.utc).isoformat(),
    )
    return store, job, report


def test_concurrent_finding_corrections_preserve_both_changes(tmp_path, monkeypatch):
    import threading
    store, job, _ = _create_reviewable_job(tmp_path)
    original_get_review = store.get_review
    first_read, second_done = threading.Event(), threading.Event()
    errors = []

    def coordinated_read(job_id):
        review = original_get_review(job_id)
        if threading.current_thread().name == 'first-correction':
            first_read.set()
            second_done.wait(0.5)
        return review

    monkeypatch.setattr(store, 'get_review', coordinated_read)
    def update(correction, done=None):
        try:
            apply_review_decision(store, job['id'], ReviewDecisionRequest(
                target_type='text_regions', target_id='caption-main', decision='accepted',
                correction={'typography': correction}))
        except Exception as error:
            errors.append(error)
        finally:
            if done:
                done.set()

    first = threading.Thread(target=update, args=({'font_family': 'Montserrat'},), name='first-correction')
    second = threading.Thread(target=update, args=({'fill_color': '#33AAFF'}, second_done))
    first.start()
    assert first_read.wait(5)
    second.start()
    first.join(5)
    second.join(5)
    assert not first.is_alive() and not second.is_alive() and not errors
    item = next(item for item in original_get_review(job['id'])['items'] if item['target_id'] == 'caption-main')
    assert item['correction']['typography'] == {'font_family': 'Montserrat', 'fill_color': '#33AAFF'}


def test_catalog_layout_alone_can_be_saved_and_reopened(tmp_path):
    store, job, _ = _create_reviewable_job(tmp_path)
    chosen = {"kind": "camera_above_content", "top_percent": 40}
    store.choose_catalog_layout(job["id"], chosen)
    storage = LocalTemplateStorage(tmp_path / "templates")
    document = save_reviewed_reference_template(store, storage, job["id"])
    _, report_path = storage.get_asset(storage.get(document.id).id, "reference_report")
    assert json.loads(report_path.read_text(encoding="utf-8"))["review"]["layout"] == {**chosen, "content_fit": "cover"}


def test_pip_geometry_survives_template_save_and_reopen(tmp_path):
    store, job, _ = _create_reviewable_job(tmp_path)
    chosen = {"kind": "picture_in_picture", "top_percent": None,
              "pip_corner": "top_left", "pip_width_percent": 35}
    store.choose_catalog_layout(job["id"], chosen)
    storage = LocalTemplateStorage(tmp_path / "templates")
    document = save_reviewed_reference_template(store, storage, job["id"])
    _, report_path = storage.get_asset(storage.get(document.id).id, "reference_report")
    assert json.loads(report_path.read_text(encoding="utf-8"))["review"]["layout"] == chosen


def test_manual_catalog_can_be_saved_when_ai_is_unavailable(tmp_path):
    store, job, _ = _create_reviewable_job(tmp_path)
    wrapper = store.get_report(job["id"])
    wrapper.update(ai_status="failed", ai_report=None)
    store.save_report(job["id"], wrapper)
    chosen = {"kind": "camera_above_content", "top_percent": 40}
    store.choose_catalog_layout(job["id"], chosen)
    storage = LocalTemplateStorage(tmp_path / "templates")
    document = save_reviewed_reference_template(store, storage, job["id"])
    _, report_path = storage.get_asset(document.id, "reference_report")
    archive = json.loads(report_path.read_text(encoding="utf-8"))
    assert archive["review"]["layout"] == {**chosen, "content_fit": "cover"}
    assert any("unavailable" in item.lower() for item in document.analysis.limitations)


def test_accepted_analysis_catalog_and_measured_split_survive_template_save(tmp_path):
    store, job, report = _create_reviewable_job(tmp_path)
    frame = EvidenceFrame(asset_id="reference_frame_001", timestamp_ms=1000)
    composition = CompositionObservation(id="layout", kind="stacked", catalog_kind="camera_above_content",
                                         description="Camera above game", evidence=[frame], confidence="high")
    wrapper = store.get_report(job["id"])
    wrapper["ai_report"] = report.model_copy(update={"compositions": [composition]}).model_dump(mode="json")
    wrapper["deterministic"]["horizontal_boundary"] = {"top_percent": 40}
    store.save_report(job["id"], wrapper)
    apply_review_decision(store, job["id"], ReviewDecisionRequest(
        target_type="compositions", target_id="layout", decision="accepted"))
    storage = LocalTemplateStorage(tmp_path / "templates")
    document = save_reviewed_reference_template(store, storage, job["id"])
    _, report_path = storage.get_asset(document.id, "reference_report")
    assert json.loads(report_path.read_text(encoding="utf-8"))["review"]["layout"] == {
        "kind": "camera_above_content", "top_percent": 40, "content_fit": "cover"}


def test_gaming_mislabel_and_measured_split_survive_save_and_reopen(tmp_path, monkeypatch):
    from template_system.generation import read_reference_layout
    monkeypatch.setattr('template_system.layout_measurement.infer_panel_fit', lambda *args: 'cover')
    store, job, report = _create_reviewable_job(tmp_path)
    frame = EvidenceFrame(asset_id='reference_frame_001', timestamp_ms=1000)
    composition = CompositionObservation(id='layout', kind='stacked', catalog_kind='two_speakers_stacked',
        description='A webcam view on top and gameplay on the bottom.', evidence=[frame], confidence='high')
    wrapper = store.get_report(job['id'])
    wrapper['ai_report'] = report.model_copy(update={'compositions': [composition]}).model_dump(mode='json')
    wrapper['deterministic']['horizontal_boundary'] = {'top_percent': 29}
    store.save_report(job['id'], wrapper)
    apply_review_decision(store, job['id'], ReviewDecisionRequest(
        target_type='compositions', target_id='layout', decision='accepted'))
    storage = LocalTemplateStorage(tmp_path / 'templates')
    document = save_reviewed_reference_template(store, storage, job['id'])
    _, report_path = storage.get_asset(document.id, 'reference_report')
    assert json.loads(report_path.read_text(encoding='utf-8'))['review']['layout'] == {
        'kind': 'camera_above_content', 'top_percent': 29, 'content_fit': 'cover'}
    layout = read_reference_layout(storage, document.id)
    assert layout.kind == 'camera_above_content'
    assert layout.content_fit == 'cover'
    assert layout.camera_ratio == .29


def test_selecting_analyzed_composition_replaces_older_manual_layout(tmp_path):
    from template_system.generation import read_reference_layout
    store, job, report = _create_reviewable_job(tmp_path)
    frame = EvidenceFrame(asset_id='reference_frame_001', timestamp_ms=1000)
    composition = CompositionObservation(id='selected', kind='single_subject', catalog_kind='full_frame',
        description='Full frame footage', evidence=[frame], confidence='high')
    wrapper = store.get_report(job['id'])
    wrapper['ai_report'] = report.model_copy(update={'compositions': [composition]}).model_dump(mode='json')
    store.save_report(job['id'], wrapper)
    store.choose_catalog_layout(job['id'], {'kind': 'camera_above_content', 'top_percent': 40})
    apply_review_decision(store, job['id'], ReviewDecisionRequest(
        target_type='compositions', target_id='selected', decision='accepted'))
    assert store.choose_composition(job['id'], 'selected')['layout'] is None
    library = LocalTemplateStorage(tmp_path / 'templates')
    template = save_reviewed_reference_template(store, library, job['id'])
    assert read_reference_layout(library, template.id).kind == 'full_frame'


def test_saves_reviewed_template_with_corrections_and_portable_evidence(tmp_path):
    store, job, original_report = _create_reviewable_job(tmp_path)
    apply_review_decision(
        store,
        job["id"],
        ReviewDecisionRequest(
            target_type="text_regions",
            target_id="caption-main",
            decision="accepted",
            note="Confirmed by editor.",
            correction={
                "visible_text": "Human-corrected words",
                "typography": {
                    "font_family": "Montserrat",
                    "fill_color": "#33AAFF",
                },
            },
        ),
    )
    template_storage = LocalTemplateStorage(tmp_path / "templates")
    store.choose_catalog_layout(job["id"], {"kind": "camera_above_content", "top_percent": 40})

    document = save_reviewed_reference_template(
        store,
        template_storage,
        job["id"],
    )

    assert document.name == "Podcast captions"
    assert document.origin.kind == "reference_video"
    assert document.recipe.captions.enabled is True
    assert document.recipe.captions.font_family == "Montserrat"
    assert document.recipe.captions.font_size_ratio == pytest.approx(0.05)
    assert document.recipe.captions.font_color == "#33AAFF"
    assert document.recipe.captions.highlight_color == "#FFCC00"
    assert document.recipe.captions.outline_color == "#111111"
    assert {asset.id for asset in document.assets} == {
        "reference_frame_001", "reference_report"
    }
    image_asset, image_path = template_storage.get_asset(document.id, "reference_frame_001")
    report_asset, report_path = template_storage.get_asset(document.id, "reference_report")
    assert image_asset.media_type == "image/png"
    assert image_path.read_bytes()
    assert report_asset.media_type == "application/json"

    archived = json.loads(report_path.read_text(encoding="utf-8"))
    assert archived["review"]["layout"] == {
        "kind": "camera_above_content", "top_percent": 40, "content_fit": "cover",
    }
    assert archived["ai_report"] == original_report.model_dump(mode="json")
    assert archived["reviewed_report"]["text_regions"][0]["visible_text"] == "Human-corrected words"
    assert archived["review"]["items"][0]["correction"]["typography"]["font_family"] == "Montserrat"
    assert store.get_report(job["id"])["ai_report"] == original_report.model_dump(mode="json")

    # The template is self-contained: deleting the source analysis job does not delete its assets.
    store.delete(job["id"])
    reloaded = template_storage.get(document.id)
    assert reloaded.id == document.id
    assert template_storage.get_asset(document.id, "reference_frame_001")[1].is_file()
    assert template_storage.get_asset(document.id, "reference_report")[1].is_file()


def test_accepted_caption_uses_the_best_estimated_font_with_a_warning(tmp_path):
    store, job, report = _create_reviewable_job(tmp_path)
    caption = report.text_regions[0]
    typography = caption.typography.model_copy(update={"font_candidates": [
        FontCandidate(family="Arial", confidence="low"),
        FontCandidate(family="Montserrat", confidence="high"),
    ]})
    revised = report.model_copy(update={"text_regions": [caption.model_copy(update={"typography": typography})]})
    wrapper = store.get_report(job["id"])
    wrapper["ai_report"] = revised.model_dump(mode="json")
    store.save_report(job["id"], wrapper)
    apply_review_decision(store, job["id"], ReviewDecisionRequest(
        target_type="text_regions", target_id="caption-main", decision="accepted"))
    document = save_reviewed_reference_template(store, LocalTemplateStorage(tmp_path / "templates"), job["id"])
    assert document.recipe.captions.font_family == "Montserrat"
    assert any("estimated" in note.lower() and "font" in note.lower() for note in document.analysis.limitations)


def test_accepted_hook_style_does_not_require_reading_reference_words(tmp_path):
    store, job, report = _create_reviewable_job(tmp_path)
    hook = TextRegionObservation(id='hook-main', role='hook', visible_text=None,
        box=NormalizedBox(x=0.1, y=0.05, width=0.8, height=0.15),
        typography=TypographyObservation(fill_color='#FFFF00'),
        evidence=[EvidenceFrame(asset_id='reference_frame_001', timestamp_ms=1000)], confidence='high')
    wrapper = store.get_report(job['id'])
    wrapper['ai_report'] = report.model_copy(update={'text_regions': [hook]}).model_dump(mode='json')
    store.save_report(job['id'], wrapper)
    apply_review_decision(store, job['id'], ReviewDecisionRequest(
        target_type='text_regions', target_id='hook-main', decision='accepted'))
    document = save_reviewed_reference_template(store, LocalTemplateStorage(tmp_path / 'templates'), job['id'])
    assert document.recipe.hook.enabled is True
    assert document.recipe.hook.text_source == 'generated'
    assert document.recipe.hook.text == ''
    assert document.recipe.hook.color == '#FFFF00'


def test_old_saved_draft_recovers_accepted_hook_style_from_its_archive(tmp_path):
    from template_system.generation import apply_saved_hook_style
    from template_system.models import HookRecipe
    store, job, report = _create_reviewable_job(tmp_path)
    hook = TextRegionObservation(id='hook-main', role='hook', visible_text=None,
        box=NormalizedBox(x=0.1, y=0.05, width=0.8, height=0.15),
        typography=TypographyObservation(fill_color='#FFFF00'),
        evidence=[EvidenceFrame(asset_id='reference_frame_001', timestamp_ms=1000)], confidence='high')
    wrapper = store.get_report(job['id'])
    wrapper['ai_report'] = report.model_copy(update={'text_regions': [hook]}).model_dump(mode='json')
    store.save_report(job['id'], wrapper)
    apply_review_decision(store, job['id'], ReviewDecisionRequest(
        target_type='text_regions', target_id='hook-main', decision='accepted'))
    storage = LocalTemplateStorage(tmp_path / 'templates')
    document = save_reviewed_reference_template(store, storage, job['id'])
    old = document.model_copy(update={
        'recipe': document.recipe.model_copy(update={'hook': HookRecipe()}),
        'analysis': document.analysis.model_copy(update={'limitations': [
            'Accepted hook finding hook-main had missing or overlong text; it was not enabled in the recipe.']})})
    adapted, warnings = apply_saved_hook_style(storage, old)
    assert adapted.recipe.hook.enabled is True
    assert adapted.recipe.hook.text_source == 'generated'
    assert adapted.recipe.hook.color == '#FFFF00'
    assert warnings


def test_reviewed_template_package_round_trips_reference_report_asset(tmp_path):
    store, job, _report = _create_reviewable_job(tmp_path)
    apply_review_decision(
        store,
        job["id"],
        ReviewDecisionRequest(
            target_type="text_regions",
            target_id="caption-main",
            decision="accepted",
        ),
    )
    storage = LocalTemplateStorage(tmp_path / "templates")
    document = save_reviewed_reference_template(store, storage, job["id"])

    package = export_template_package(storage, document.id)
    imported = import_template_package(storage, package)

    assert imported.origin.kind == "imported"
    assert {asset.media_type for asset in imported.assets} == {"image/png", "application/json"}
    _, report_path = storage.get_asset(imported.id, "reference_report")
    archive = json.loads(report_path.read_text(encoding="utf-8"))
    assert archive["schema"] == "clippy.reference-template-review"
    assert archive["ai_report"]["text_regions"][0]["id"] == "caption-main"


def test_draft_requires_an_accepted_finding(tmp_path):
    store, job, _report = _create_reviewable_job(tmp_path)
    storage = LocalTemplateStorage(tmp_path / "templates")

    with pytest.raises(ReferenceDraftError, match="accept at least one"):
        save_reviewed_reference_template(store, storage, job["id"])

    assert storage.list() == []


def test_saved_draft_warns_when_accepted_layout_cannot_be_recreated(tmp_path):
    store, job, report = _create_reviewable_job(tmp_path)
    composition = CompositionObservation(
        id="stacked-layout", kind="stacked", description="Camera above gameplay",
        evidence=[EvidenceFrame(asset_id="reference_frame_001", timestamp_ms=1000)],
        confidence="high",
    )
    wrapper = store.get_report(job["id"])
    wrapper["ai_report"] = report.model_copy(update={"compositions": [composition]}).model_dump(mode="json")
    store.save_report(job["id"], wrapper)
    apply_review_decision(store, job["id"], ReviewDecisionRequest(
        target_type="compositions", target_id="stacked-layout", decision="accepted",
    ))

    document = save_reviewed_reference_template(store, LocalTemplateStorage(tmp_path / "templates"), job["id"])
    assert any("not converted into a layout recipe" in item for item in document.analysis.limitations)


def test_draft_refuses_missing_or_tampered_evidence(tmp_path):
    store, job, report = _create_reviewable_job(tmp_path)
    apply_review_decision(
        store,
        job["id"],
        ReviewDecisionRequest(
            target_type="text_regions",
            target_id="caption-main",
            decision="accepted",
        ),
    )
    evidence_path = store.evidence_path(job["id"], "reference_frame_001")
    evidence_path.write_bytes(b"tampered")
    storage = LocalTemplateStorage(tmp_path / "templates")

    with pytest.raises(ReferenceDraftError, match="failed its size or checksum"):
        save_reviewed_reference_template(store, storage, job["id"])

    assert storage.list() == []


def test_api_saves_and_lists_local_template_drafts(tmp_path, monkeypatch):
    store, job, _report = _create_reviewable_job(tmp_path)
    apply_review_decision(
        store,
        job["id"],
        ReviewDecisionRequest(
            target_type="text_regions",
            target_id="caption-main",
            decision="accepted",
        ),
    )
    template_storage = LocalTemplateStorage(tmp_path / "templates")
    monkeypatch.setattr(app_module, "_template_analysis_store", lambda: store)
    monkeypatch.setattr(app_module, "_template_system_storage", lambda: template_storage)
    monkeypatch.setattr(app_module, "_assert_data_storage_available", lambda: None)
    monkeypatch.setattr(app_module, "_reference_templates_local_only", lambda: None)

    saved = asyncio.run(app_module.save_template_analysis_draft(
        job["id"],
        app_module.TemplateAnalysisDraftRequest(
            name="API-created template",
            description="A reviewed local draft.",
            category="Podcast",
        ),
    ))
    listed = asyncio.run(app_module.list_template_system_documents())

    assert saved["template"]["name"] == "API-created template"
    assert len(listed["templates"]) == 1
    assert listed["templates"][0]["id"] == saved["template"]["id"]
    assert listed["templates"][0]["analysis_limitations"] == template_storage.get(saved["template"]["id"]).analysis.limitations
    assert any("only supported, accepted findings" in item for item in listed["templates"][0]["analysis_limitations"])
