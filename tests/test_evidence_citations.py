import json
from types import SimpleNamespace
from unittest.mock import patch
from template_system.providers.reference_video import GeminiReferenceAnalyzer, GeminiReferenceAnalysisError

fid = 'reference_frame_001'
frame = SimpleNamespace(asset_id=fid, timestamp_ms=1234, image_bytes=b'png', media_type='image/png')
asset = SimpleNamespace(id=fid, source_timestamp_ms=1234, width=360, height=640)
result = SimpleNamespace(to_template_parts=lambda: (None, [asset]), visual_measurements=[],
    scene_boundaries_seconds=[], limitations=[], samples=[], probe=SimpleNamespace(to_dict=lambda: {'duration_seconds':8}))
def evidence(ref=fid, timestamp=None):
    return [{'asset_id':ref, **({'timestamp_ms':timestamp} if timestamp is not None else {})}]
def palette(hex_code, refs):
    return {'hex_color':hex_code, 'confidence':'high', 'evidence':refs}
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
    report, prompts = analyze({'color_palette':[palette('#FFFFFF',evidence()),palette('#000000',evidence(timestamp=1200))]}, {}, {})
    assert [c.evidence[0].timestamp_ms for c in report.color_palette] == [1234,1234]
    assert len(prompts) == 3
    assert 'do not return timestamp_ms' in prompts[0]

def test_invalid_citation_only_marks_partial_and_keeps_other_passes():
    boxes={'x':0.1,'y':0.2,'width':0.4,'height':0.1}
    text={'id':'caption1','role':'caption','box':boxes,'typography':{},'confidence':'high','evidence':evidence()}
    try:
        analyze({'summary':'Not supported','overview_evidence':evidence('reference_frame_999',1234),
                 'color_palette':[palette('#101010',evidence('reference_frame_999',1234)),
                                  palette('#FFFFFF',evidence(timestamp=1234))]},
                {'text_regions':[text]}, {})
    except GeminiReferenceAnalysisError as exc:
        assert exc.partial_report is not None
        assert 'could not verify' in str(exc)
        assert [c.hex_color for c in exc.partial_report.color_palette] == ['#FFFFFF']
        assert not exc.partial_report.summary
        assert exc.partial_report.text_regions[0].id == 'caption1'
        assert exc.partial_report.text_regions[0].evidence[0].timestamp_ms == 1234
    else:
        raise AssertionError('unverified citations must not be called complete')

def test_all_invalid_stays_not_complete():
    try:
        analyze({'color_palette':[palette('#101010',evidence('reference_frame_999',1234))]}, {}, {})
    except GeminiReferenceAnalysisError as exc:
        assert exc.partial_report is None
        assert 'could not verify' in str(exc)
    else:
        raise AssertionError('no supported findings')

def test_malformed_timing_json_retries_only_the_timing_pass():
    class Raw(str): pass
    payloads=iter([
        {'color_palette':[palette('#FFFFFF',evidence())]}, {},
        Raw('{bad'), {'scenes':[{'index':0,'start_ms':0,'end_ms':1500,
            'description':'Opening scene','confidence':'high','evidence':evidence()}]}
    ])
    calls=[]
    def generate_content(**kw):
        calls.append(kw['contents'][-1].text)
        value=next(payloads)
        return SimpleNamespace(parsed=None,text=value if isinstance(value,Raw) else json.dumps(value))
    api=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    with patch('template_system.interpretation._load_interpretation_frames', return_value=[frame]):
        report=GeminiReferenceAnalyzer(client=api,consent_confirmed=True).analyze(result,'.')
    assert len(calls)==4
    assert 'Analyze only motion and timing' in calls[2] and 'Analyze only motion and timing' in calls[3]
    assert report.color_palette[0].hex_color=='#FFFFFF' and report.scenes[0].description=='Opening scene'

def test_malformed_timing_json_twice_leaves_good_evidence_partial():
    payloads=iter([json.dumps({'color_palette':[palette('#FFFFFF',evidence())]}),'{}','{bad','{bad2'])
    calls=[]
    def generate_content(**kw):
        calls.append(kw)
        return SimpleNamespace(parsed=None,text=next(payloads))
    api=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    with patch('template_system.interpretation._load_interpretation_frames', return_value=[frame]):
        try:
            GeminiReferenceAnalyzer(client=api,consent_confirmed=True).analyze(result,'.')
        except GeminiReferenceAnalysisError as exc:
            assert 'invalid JSON after one correction' in str(exc)
            assert exc.partial_report.color_palette[0].hex_color=='#FFFFFF'
        else:
            raise AssertionError('malformed pass incorrectly marked complete')
    assert len(calls)==4
