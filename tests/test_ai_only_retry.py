from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from template_system.analysis import FrameSample, MediaProbe, ReferenceAnalysisResult
from template_system.jobs import AnalysisJobStore, execute_reference_analysis_job
from template_system.providers.reference_video import GeminiReferenceAnalysisError
from template_system.reference_report import ReferenceStyleReport

def analysis_fixture(tmp_path, monkeypatch):
    store=AnalysisJobStore(tmp_path / "analysis")
    staged=store.new_upload_path(".mp4")
    staged.write_bytes(b"video data")
    item=store.create(staged, original_filename="video.mp4", name="test", category="", gemini_consent=True)
    probe=MediaProbe("video.mp4","a"*64,10,1.0,50,100,24.0,1.0,"h264","yuv420p",False,None,None,None,0)
    sample=FrameSample(200,"frame_001_0000000200ms.png","a"*64,9,50,100)
    mocked_probe=Mock()
    def run_local(_src, target, **kwargs):
        mocked_probe()
        (target / sample.relative_path).write_bytes(b"local png")
        return ReferenceAnalysisResult(probe,(),(sample,),{},(),"complete")
    monkeypatch.setattr("template_system.analysis.analyze_reference_video",run_local)
    evidence=[{"asset_id":"reference_frame_001","timestamp_ms":200}]
    old=ReferenceStyleReport(summary="saved layout",overview_evidence=evidence)
    fail=GeminiReferenceAnalysisError("The text and graphics pass did not finish.")
    fail.partial_report=old
    fail.completed_passes=("composition and palette",)
    analyze=Mock(side_effect=fail)
    factory=lambda **kwargs: SimpleNamespace(analyze=analyze)
    execute_reference_analysis_job(store,item["id"],analyzer_factory=factory)
    return store,item["id"],old,analyze,factory,mocked_probe

def test_retry_keeps_local_report_and_skips_completed_passes(tmp_path, monkeypatch):
    store,job,old,analyze,factory,local=analysis_fixture(tmp_path,monkeypatch)
    before=store.get_report(job)
    frame=store.evidence_path(job,"reference_frame_001")
    timestamp=frame.stat().st_mtime_ns
    assert store.queue_ai_retry(job)["status"]=="queued"
    with pytest.raises(ValueError,match="incomplete"):
        store.queue_ai_retry(job)
    analyze.side_effect=None
    analyze.return_value=old
    execute_reference_analysis_job(store,job,analyzer_factory=factory)
    assert analyze.call_args.kwargs["completed_passes"]==["composition and palette"]
    assert analyze.call_args.kwargs["resume_report"]["summary"]=="saved layout"
    assert store.get_report(job)["deterministic"]==before["deterministic"]
    assert store.get(job)["status"]=="completed"
    assert frame.stat().st_mtime_ns==timestamp
    assert local.call_count==1

def test_cancel_retry_retains_previous_report(tmp_path,monkeypatch):
    store,job,old,analyze,factory,local=analysis_fixture(tmp_path,monkeypatch)
    store.queue_ai_retry(job)
    store.request_cancel(job)
    execute_reference_analysis_job(store,job,analyzer_factory=factory)
    assert store.get(job)["status"]=="cancelled"
    assert store.get_report(job)["ai_report"]["summary"]=="saved layout"
    assert local.call_count==1



def test_layout_selection_is_persisted_without_rewriting_raw_evidence(tmp_path, monkeypatch):
    store,job,old,analyze,factory,local=analysis_fixture(tmp_path,monkeypatch)
    report=store.get_report(job)
    citations=[{"asset_id":"reference_frame_001","timestamp_ms":200}]
    report["ai_report"]["compositions"]=[
      {"id":"full","kind":"single_subject","description":"Full frame","confidence":"high","evidence":citations},
      {"id":"stack","kind":"stacked","description":"Stacked","confidence":"high","evidence":citations},
    ]
    store.save_report(job,report)
    with pytest.raises(KeyError):
        store.choose_composition(job,"missing")
    first=store.choose_composition(job,"stack")
    assert first["preferred_composition_id"]=="stack"
    second=store.choose_composition(job,"full")
    assert second["preferred_composition_id"]=="full"
    assert store.get_review(job)["preferred_composition_id"]=="full"
    assert store.get_report(job)==report
