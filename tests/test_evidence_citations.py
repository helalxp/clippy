import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from template_system.providers.reference_video import GeminiReferenceAnalyzer, GeminiReferenceAnalysisError

fid = 'reference_frame_001'
frame = SimpleNamespace(asset_id=fid, timestamp_ms=1234, image_bytes=b'png', media_type='image/png')
asset = SimpleNamespace(id=fid, source_timestamp_ms=1234, width=360, height=640)
result = SimpleNamespace(to_template_parts=lambda: (None, [asset]), visual_measurements=[],
    scene_boundaries_seconds=[], limitations=[], samples=[], probe=SimpleNamespace(to_dict=lambda: {'duration_seconds':8}))
def evidence(ref=fid, timestamp=None):
    return [{'asset_id':ref, **({'timestamp_ms':timestamp} if timestamp is not None else {})}]
def caption(refs):
    return {'id':'caption1', 'role':'caption', 'confidence':'high', 'evidence':refs,
            'box':{'x':.1,'y':.2,'width':.4,'height':.1}, 'typography':{}}
def analyze(*payloads):
    responses = iter(payloads)
    prompts=[]
    def generate_content(**kw):
        prompts.append(kw['contents'][-1].text)
        return SimpleNamespace(parsed=None,text=json.dumps(next(responses)))
    api=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    analyzer=GeminiReferenceAnalyzer(client=api,consent_confirmed=True)
    with patch('template_system.interpretation._load_interpretation_frames', return_value=[frame]):
        return analyzer.analyze(result,'.'), prompts

def test_exact_frame_id_attaches_local_timestamp_without_extra_call():
    report, prompts = analyze({'summary':'Stacked layout','overview_evidence':evidence()},
                              {'text_regions':[caption(evidence(timestamp=1200))]})
    assert report.overview_evidence[0].timestamp_ms == 1234
    assert report.text_regions[0].evidence[0].timestamp_ms == 1234
    assert len(prompts) == 2


def test_invalid_citation_only_marks_partial_and_keeps_other_passes():
    with pytest.raises(GeminiReferenceAnalysisError, match='could not verify') as err:
        analyze({'summary':'Not supported','overview_evidence':evidence('reference_frame_999',1234)},
                {'text_regions':[caption(evidence())]})
    partial = err.value.partial_report
    assert partial is not None and not partial.summary
    assert partial.text_regions[0].id == 'caption1'
    assert partial.text_regions[0].evidence[0].timestamp_ms == 1234


def test_all_invalid_stays_not_complete():
    with pytest.raises(GeminiReferenceAnalysisError, match='could not verify') as err:
        analyze({'summary':'Not supported','overview_evidence':evidence('reference_frame_999')},{})
    assert err.value.partial_report is None


@pytest.mark.parametrize('corrected', [True, False])
def test_malformed_caption_json_retries_once_and_preserves_layout(corrected):
    layout = {'summary':'Stacked layout','overview_evidence':evidence()}
    fixed = {'text_regions':[caption(evidence())]}
    payloads = iter([json.dumps(layout),'{bad',json.dumps(fixed) if corrected else '{bad2'])
    calls = []
    def generate_content(**kw):
        calls.append(kw['contents'][-1].text)
        return SimpleNamespace(parsed=None,text=next(payloads))
    api=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    with patch('template_system.interpretation._load_interpretation_frames', return_value=[frame]):
        analyzer = GeminiReferenceAnalyzer(client=api,consent_confirmed=True)
        if corrected:
            report = analyzer.analyze(result,'.')
            assert report.text_regions[0].id == 'caption1'
        else:
            with pytest.raises(GeminiReferenceAnalysisError, match='invalid JSON after one correction') as err:
                analyzer.analyze(result,'.')
            report = err.value.partial_report
            assert not report.text_regions
    assert report.summary == 'Stacked layout'
    assert len(calls) == 3
    assert all('Prioritize spoken-dialogue captions' in prompt for prompt in calls[1:])
