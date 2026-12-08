import json
from types import SimpleNamespace

import pytest

from template_system.analysis import ReferenceAnalysisCancelled
from template_system.providers.reference_video import GeminiReferenceAnalysisError, GeminiReferenceAnalyzer


def test_prompt_lists_only_frames_sent_to_gemini():
    assets = [
        SimpleNamespace(id="reference_frame_001", source_timestamp_ms=1000, width=10, height=10),
        SimpleNamespace(id="reference_frame_002", source_timestamp_ms=2000, width=10, height=10),
    ]
    result = SimpleNamespace(
        to_template_parts=lambda: (None, assets), visual_measurements=(),
        probe=SimpleNamespace(to_dict=lambda: {}), scene_boundaries_seconds=(), limitations=(),
    )
    prompt = GeminiReferenceAnalyzer._prompt(result, [SimpleNamespace(asset_id="reference_frame_001", timestamp_ms=1000)])
    assert "reference_frame_001" in prompt
    assert "reference_frame_002" not in prompt


@pytest.fixture
def reference(monkeypatch):
    monkeypatch.setattr("template_system.interpretation._load_interpretation_frames", lambda *args, **kwargs: [SimpleNamespace(asset_id="reference_frame_001", timestamp_ms=1000, image_bytes=b"png", media_type="image/png")])
    monkeypatch.setattr(GeminiReferenceAnalyzer, "_prompt", staticmethod(lambda *args: "reference prompt"))
    return SimpleNamespace(samples=(SimpleNamespace(timestamp_ms=1000),), to_template_parts=lambda: (None, []), scene_boundaries_seconds=())


def test_analysis_uses_separate_contracts_and_combines_evidence(reference):
    calls = []
    evidence = [{"asset_id": "reference_frame_001", "timestamp_ms": 1000}]
    responses = [
        {"summary": "An opening", "overview_evidence": evidence},
        {"text_regions": [{"id": "caption", "role": "caption", "box": {"x": 0.1, "y": 0.7, "width": 0.8, "height": 0.1}, "typography": {}, "evidence": evidence, "confidence": "high"}]},
        {},
    ]

    def generate_content(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(parsed=None, text=json.dumps(responses[len(calls) - 1]))

    analyzer = GeminiReferenceAnalyzer(client=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)), consent_confirmed=True)
    report = analyzer.analyze(reference, "unused")

    assert len(calls) == 3
    assert report.summary == "An opening"
    assert report.text_regions[0].id == "caption"
    assert report.effects == []
    assert all(call["config"].response_schema is None for call in calls)
    assert all('"properties"' in call["contents"][-1].text for call in calls)


def test_analysis_accepts_common_thick_outline_synonym(reference):
    evidence = [{"asset_id": "reference_frame_001", "timestamp_ms": 1000}]
    responses = iter([{}, {"text_regions": [{"id": "caption", "role": "caption",
        "box": {"x": 0.1, "y": 0.7, "width": 0.8, "height": 0.1},
        "typography": {"outline_strength": "thick"}, "evidence": evidence,
        "confidence": "high"}]}, {}])
    client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **_: SimpleNamespace(
        parsed=None, text=json.dumps(next(responses)))))
    report = GeminiReferenceAnalyzer(client=client, consent_confirmed=True).analyze(reference, "unused")
    assert report.text_regions[0].typography.outline_strength == "heavy"


def test_analysis_rejects_evidence_not_in_sampled_frames(reference):
    responses = [{}, {"text_regions": [{"id": "bad", "role": "caption", "box": {"x": 0, "y": 0, "width": 0.5, "height": 0.5}, "typography": {}, "evidence": [{"asset_id": "invented", "timestamp_ms": 1000}], "confidence": "high"}]}, {}]
    def generate_content(**kwargs):
        return SimpleNamespace(parsed=None, text=json.dumps(responses.pop(0)))
    analyzer = GeminiReferenceAnalyzer(client=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)), consent_confirmed=True)
    with pytest.raises(GeminiReferenceAnalysisError, match="evidence"):
        analyzer.analyze(reference, "unused")


def test_analysis_rejects_sampled_evidence_not_sent_to_gemini(reference):
    reference.samples += (SimpleNamespace(timestamp_ms=2000),)
    responses = [{}, {"text_regions": [{"id": "bad", "role": "caption", "box": {"x": 0, "y": 0, "width": 0.5, "height": 0.5}, "typography": {}, "evidence": [{"asset_id": "reference_frame_002", "timestamp_ms": 2000}], "confidence": "high"}]}, {}]
    def generate_content(**kwargs):
        return SimpleNamespace(parsed=None, text=json.dumps(responses.pop(0)))
    analyzer = GeminiReferenceAnalyzer(client=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)), consent_confirmed=True)
    with pytest.raises(GeminiReferenceAnalysisError, match="evidence"):
        analyzer.analyze(reference, "unused")


def test_analysis_cancellation_between_passes_stops_additional_requests(reference):
    calls = []
    def generate_content(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(parsed=None, text="{}")
    analyzer = GeminiReferenceAnalyzer(client=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)), consent_confirmed=True)
    with pytest.raises(ReferenceAnalysisCancelled):
        analyzer.analyze(reference, "unused", cancel_check=lambda: len(calls) >= 1)
    assert len(calls) == 1


def test_analysis_rejects_fields_outside_the_current_pass(reference):
    def generate_content(**kwargs):
        return SimpleNamespace(parsed=None, text='{"effects": []}')
    analyzer = GeminiReferenceAnalyzer(client=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)), consent_confirmed=True)
    with pytest.raises(GeminiReferenceAnalysisError, match="fields outside"):
        analyzer.analyze(reference, "unused")


def test_analysis_rejects_malformed_json(reference):
    def generate_content(**kwargs):
        return SimpleNamespace(parsed=None, text="not json")
    analyzer = GeminiReferenceAnalyzer(client=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)), consent_confirmed=True)
    with pytest.raises(GeminiReferenceAnalysisError, match="does not match the report schema"):
        analyzer.analyze(reference, "unused")


def test_three_empty_passes_do_not_report_success(reference):
    def generate_content(**kwargs):
        return SimpleNamespace(parsed=None, text="{}")

    analyzer = GeminiReferenceAnalyzer(
        client=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)),
        consent_confirmed=True,
    )
    with pytest.raises(GeminiReferenceAnalysisError, match="no evidence-backed findings"):
        analyzer.analyze(reference, "unused")


def test_inline_payload_remains_below_gemini_wire_limit(reference, monkeypatch):
    import httpx
    from google import genai

    frames = [
        SimpleNamespace(asset_id=f"reference_frame_{i:03}", timestamp_ms=i * 100,
                        image_bytes=b"x" * 1_250_000, media_type="image/png")
        for i in range(24)
    ]
    monkeypatch.setattr("template_system.interpretation._load_interpretation_frames",
                        lambda *args, **kwargs: frames)
    evidence_sets = []

    def provider(request):
        assert len(request.content) <= 20_000_000
        parts = json.loads(request.content)["contents"][0]["parts"]
        evidence_sets.append([p["text"] for p in parts if p.get("text", "").startswith("Evidence frame")])
        response = {"summary": "Centered layout", "overview_evidence": [
            {"asset_id": "reference_frame_000", "timestamp_ms": 0}
        ]} if len(evidence_sets) == 1 else {}
        return httpx.Response(200, json={"candidates": [
            {"content": {"role": "model", "parts": [{"text": json.dumps(response)}]}, "finishReason": "STOP"}
        ]})

    with genai.Client(api_key="test-fixture", http_options={"httpx_client": httpx.Client(
        transport=httpx.MockTransport(provider), trust_env=False
    ), "client_args": {"trust_env": False}, "async_client_args": {"trust_env": False}}) as client:
        report = GeminiReferenceAnalyzer(client=client, consent_confirmed=True).analyze(reference, "unused")
    assert report.summary == "Centered layout"
    assert [len(batch) for batch in evidence_sets] == [4, 8, 8]
    assert evidence_sets[0] != evidence_sets[1]
    assert "reference_frame_000" in evidence_sets[0][0]
    assert "reference_frame_023" in evidence_sets[0][-1]


def test_mixed_pass_keeps_valid_graphics_without_overwriting_the_overview(reference):
    evidence = [{"asset_id": "reference_frame_001", "timestamp_ms": 1000}]
    responses = iter([
        {"summary": "Original composition", "overview_evidence": evidence},
        {"schema_version": 1, "summary": "Unrequested replacement",
         "text_regions": [{"id": "caption", "role": "caption", "box": {"x": 0.1, "y": 0.7, "width": 0.8, "height": 0.1}, "typography": {}, "evidence": evidence, "confidence": "high"}]},
        {},
    ])
    client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **_: SimpleNamespace(
        parsed=None, text=json.dumps(next(responses)),
    )))
    report = GeminiReferenceAnalyzer(client=client, consent_confirmed=True).analyze(reference, "unused")
    assert report.summary == "Original composition"
    assert [finding.id for finding in report.text_regions] == ["caption"]


def test_pass_rejects_unknown_fields_even_with_a_valid_requested_field(reference):
    client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **_: SimpleNamespace(
        parsed=None, text='{"summary":"","not_a_schema_field":[]}',
    )))
    with pytest.raises(GeminiReferenceAnalysisError, match="fields outside this analysis pass"):
        GeminiReferenceAnalyzer(client=client, consent_confirmed=True).analyze(reference, "unused")


@pytest.mark.parametrize("corrected", [True, False])
def test_pixel_box_retries_only_the_invalid_pass(reference, corrected):
    evidence = [{"asset_id": "reference_frame_001", "timestamp_ms": 1000}]
    text_region = {"id": "caption", "role": "caption", "typography": {}, "confidence": "high",
                   "evidence": evidence}
    bad_box = {"x": 0.1, "y": 280.0, "width": 0.8, "height": 0.1}
    good_box = {**bad_box, "y": 0.28}
    answers = iter([
        {"summary": "Composition", "overview_evidence": evidence},
        {"text_regions": [{**text_region, "box": bad_box}]},
        {"text_regions": [{**text_region, "box": good_box if corrected else bad_box}]},
        {},
    ])
    prompts = []

    def generate_content(**kwargs):
        prompts.append(kwargs["contents"][-1].text)
        return SimpleNamespace(parsed=None, text=json.dumps(next(answers)))

    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    analyzer = GeminiReferenceAnalyzer(client=client, consent_confirmed=True)
    if corrected:
        report = analyzer.analyze(reference, "unused")
        assert report.text_regions[0].box.y == 0.28
        assert report.summary == "Composition"
        assert len(prompts) == 4
    else:
        with pytest.raises(GeminiReferenceAnalysisError) as problem:
            analyzer.analyze(reference, "unused")
        assert problem.value.partial_report.summary == "Composition"
        assert not problem.value.partial_report.text_regions
        assert len(prompts) == 3
    assert "Analyze only text and graphics" in prompts[1] and "Analyze only text and graphics" in prompts[2]
    assert "do not use pixel coordinates" in prompts[2]


@pytest.mark.parametrize("second", ["bad", "omitted", "fixed"])
def test_mixed_invalid_boxes_keep_valid_findings_and_partial_truth(reference, second, monkeypatch):
    # Stub the transport SDK as well as the provider: these tests need no SDK
    # installation or network access.
    import sys
    from types import ModuleType
    fake = ModuleType('google.genai')
    fake.errors = SimpleNamespace(ServerError=type('ServerError', (Exception,), {}), ClientError=type('ClientError', (Exception,), {}))
    fake.types = SimpleNamespace(
        GenerateContentConfig=lambda **kwargs: SimpleNamespace(**kwargs),
        Part=SimpleNamespace(from_text=lambda text: SimpleNamespace(text=text),
                             from_bytes=lambda **kwargs: SimpleNamespace(**kwargs)),
    )
    monkeypatch.setitem(sys.modules, 'google.genai', fake)
    monkeypatch.setattr('template_system.providers.reference_video._gemini_report_schema',
                        lambda fields: SimpleNamespace(model_dump=lambda **kwargs: {'properties': {}}))
    evidence = [{"asset_id": "reference_frame_001"}]
    base = {"role": "caption", "typography": {}, "confidence": "high", "evidence": evidence}
    good = {**base, "id": "good", "box": {"x": .1, "y": .2, "width": .5, "height": .1}}
    bad = {**base, "id": "bad", "box": {"x": .1, "y": 200, "width": .5, "height": .1}}
    fixed = {**bad, "box": {**bad["box"], "y": .3}}
    correction = {"text_regions": ([bad] if second == "bad" else [fixed] if second == "fixed" else [])}
    answers = iter([{}, {"text_regions": [good, bad]}, correction, {}])
    client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **_: SimpleNamespace(
        parsed=None, text=json.dumps(next(answers)))))
    analyzer = GeminiReferenceAnalyzer(client=client, consent_confirmed=True)
    if second == "fixed":
        report = analyzer.analyze(reference, "unused")
        assert {item.id for item in report.text_regions} == {"good", "bad"}
    else:
        with pytest.raises(GeminiReferenceAnalysisError) as problem:
            analyzer.analyze(reference, "unused")
        assert [item.id for item in problem.value.partial_report.text_regions] == ["good"]
        assert "text and graphics" not in problem.value.completed_passes
