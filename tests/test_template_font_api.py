import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import app
from template_system import font_classifier


def test_font_analysis_uses_only_reported_region_and_evidence(monkeypatch, tmp_path):
    report = {'ai_report': {'text_regions': [{'id': 'caption', 'box': {'x': 0, 'y': 0, 'width': 1, 'height': 1},
        'evidence': [{'asset_id': 'reference_frame_001'}]}]}}
    store = SimpleNamespace(get=lambda _: {}, get_report=lambda _: report,
        evidence_path=lambda job, asset: tmp_path / (asset + '.png'))
    monkeypatch.setattr(app, '_template_analysis_store', lambda: store)
    monkeypatch.setattr(app, '_reference_templates_local_only', lambda: None)
    monkeypatch.setattr(app, '_assert_data_storage_available', lambda: None)
    seen = []
    monkeypatch.setattr(font_classifier, 'find_fonts', lambda path, box, model_dir: seen.append((path, box)) or [{'label': 'Example-Bold', 'score': 0.9}])
    result = asyncio.run(app.analyze_template_font('job', 'caption'))
    assert result == {'suggestions': [{'label': 'Example-Bold'}]}
    assert seen[0][0].name == 'reference_frame_001.png'
    with pytest.raises(HTTPException) as error:
        asyncio.run(app.analyze_template_font('job', '../untrusted'))
    assert error.value.status_code == 404


def test_font_label_resolution_returns_only_verified_catalog_match(monkeypatch):
    from template_system.adapters import google_fonts
    monkeypatch.setattr(app, '_reference_templates_local_only', lambda: None)
    monkeypatch.setattr(app, '_assert_data_storage_available', lambda: None)
    monkeypatch.setattr(google_fonts, 'resolve_model_label', lambda label: {'family': 'Example', 'weight': 700, 'style': 'normal', 'license': 'OFL'} if label == 'Example-Bold' else None)
    assert asyncio.run(app.resolve_template_font_label(app.TemplateFontLabelRequest(label='Example-Bold')))['family'] == 'Example'
    with pytest.raises(HTTPException) as error:
        asyncio.run(app.resolve_template_font_label(app.TemplateFontLabelRequest(label='unknown')))
    assert error.value.status_code == 404


def test_public_terminal_analysis_exposes_recovered_boundary(monkeypatch):
    from template_system import layout_measurement
    store = SimpleNamespace(get_report=lambda _: {'deterministic': {}}, get_review=lambda _: {})
    monkeypatch.setattr(layout_measurement, 'report_with_boundary', lambda store, job_id, report: {'deterministic': {'horizontal_boundary': {'top_percent': 29}}})
    result = app._public_template_analysis_job(store, {'id': 'job', 'status': 'completed'}, include_report=True)
    assert result['report']['deterministic']['horizontal_boundary']['top_percent'] == 29


def test_public_analysis_preselects_compatible_layout_and_keeps_override():
    report = {'ai_status': 'complete', 'deterministic': {'horizontal_boundary': {'top_percent': 29}},
        'ai_report': {'compositions': [{'id': 'game', 'kind': 'stacked', 'confidence': 'high',
            'catalog_kind': 'two_speakers_stacked', 'subject_regions': [],
            'description': 'A webcam on top and gameplay at the bottom.'}]}}
    review = {'items': []}
    store = SimpleNamespace(get_report=lambda _: report, get_review=lambda _: review)
    job = {'id': 'job', 'status': 'completed'}
    result = app._public_template_analysis_job(store, job, include_report=True)
    assert result['suggested_layout'] == {'kind': 'camera_above_content', 'top_percent': 29}
    review['layout'] = {'kind': 'full_frame', 'top_percent': None}
    updated = app._public_template_analysis_job(store, job, include_report=True)
    assert updated['review']['layout'] == review['layout']
    assert updated['suggested_layout'] == result['suggested_layout']
