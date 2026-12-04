import json
from types import SimpleNamespace
from template_system.providers.reference_video import GeminiReferenceAnalyzer

def test_retries_box_whose_valid_components_overflow_and_drops_unsupported_motion(monkeypatch):
    frames=[SimpleNamespace(asset_id=f"reference_frame_{i:03}",timestamp_ms=i*750,
                            image_bytes=b"png",media_type="image/png")
            for i in range(1,5)]
    monkeypatch.setattr("template_system.interpretation._load_interpretation_frames", lambda *a,**k: frames)
    monkeypatch.setattr(GeminiReferenceAnalyzer,"_prompt",staticmethod(lambda *a:"Prompt"))
    result=SimpleNamespace(samples=(),scene_boundaries_seconds=(),to_template_parts=lambda:(None,[]))
    evidence=[{"asset_id":"reference_frame_001"}]
    text={"id":"caption","role":"caption","box":{"x":0.9,"width":0.6,"y":0.5,"height":0.1},
          "typography":{},"evidence":evidence,"confidence":"high","animation":"pop"}
    answers=iter([{"summary":"Layout","overview_evidence":evidence},
                  {"text_regions":[text]},
                  {"text_regions":[{**text,"box":{**text["box"],"x":0.2}}]},
                  {"transitions":[{"id":"phantom_cut","kind":"cut","at_ms":750,"evidence":evidence,
                                   "confidence":"high"}]}])
    prompts=[]
    def generate_content(**kwargs):
        prompts.append(kwargs["contents"][-1].text)
        return SimpleNamespace(parsed=None,text=json.dumps(next(answers)))
    analyzer=GeminiReferenceAnalyzer(client=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)),
                                     consent_confirmed=True)
    actual=analyzer.analyze(result,"unused")
    assert len(prompts)==4 and "Correct this pass" in prompts[2]
    assert actual.text_regions[0].box.x==0.2
    assert actual.text_regions[0].animation=="unknown"
    assert actual.transitions==[]



def test_bad_transition_window_does_not_fail_the_whole_pass(monkeypatch):
    frame=[SimpleNamespace(asset_id="reference_frame_001",timestamp_ms=750,
                           image_bytes=b"png",media_type="image/png")]
    monkeypatch.setattr("template_system.interpretation._load_interpretation_frames",lambda *a,**k:frame)
    monkeypatch.setattr(GeminiReferenceAnalyzer,"_prompt",staticmethod(lambda *a:"Prompt"))
    source=SimpleNamespace(samples=(),scene_boundaries_seconds=(),to_template_parts=lambda:(None,[]))
    evidence=[{"asset_id":"reference_frame_001"}]
    ans=iter([{"summary":"Layout","overview_evidence":evidence}, {},
              {"transitions":[{"id":"wrong","kind":"uncertain","at_ms":850,"evidence":evidence,
                                "confidence":"uncertain"}]}])
    client=SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kw:SimpleNamespace(
       parsed=None,text=json.dumps(next(ans)))))
    output=GeminiReferenceAnalyzer(client=client,consent_confirmed=True).analyze(source,"unused")
    assert output.summary=="Layout"
    assert output.transitions==[]
