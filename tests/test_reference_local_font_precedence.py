from datetime import datetime, timezone

from template_system.reference_drafts import _make_claim_candidates
from template_system.reference_report import ReferenceStyleReport
from template_system.reviews import ReviewDocument, ReviewItem


def test_local_corroboration_and_confirmed_font_precedence():
    report = ReferenceStyleReport.model_validate({'text_regions': [{
        'id': 'caption', 'role': 'caption', 'box': {'x': 0, 'y': .7, 'width': .9, 'height': .1},
        'typography': {'font_candidates': [{'family': 'Arial', 'confidence': 'high'},
                                           {'family': 'Bebas Neue', 'confidence': 'low'}]},
        'evidence': [{'asset_id': 'frame', 'timestamp_ms': 0}], 'confidence': 'high'}]})
    item = ReviewItem(target_type='text_regions', target_id='caption', decision='accepted',
                      reviewed_at=datetime.now(timezone.utc))
    review = ReviewDocument(job_id='tjob_' + 'a' * 32, items=[item])
    def family(local):
        return _make_claim_candidates(report, review, local)['captions.font_family'][0]['value']
    assert family({'caption': 'Bebas Neue'}) == 'Bebas Neue'
    assert family({'caption': 'Unknown'}) == 'Arial'
    item.correction = {'typography': {'font_family': 'Montserrat'}}
    assert family({'caption': 'Bebas Neue'}) == 'Montserrat'
