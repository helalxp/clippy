from template_system.layout_catalog import suggested_layout


def test_accepted_single_observation_produces_structured_layout_and_split():
    report = {'compositions': [{'id': 'one', 'catalog_kind': 'camera_above_content',
                                'confidence': 'high', 'subject_regions': [
                                    {'x': 0, 'y': 0, 'width': 1, 'height': .4},
                                    {'x': 0, 'y': .4, 'width': 1, 'height': .6}]}]}
    review = {'items': [{'target_type': 'compositions', 'target_id': 'one', 'decision': 'accepted'}]}
    assert suggested_layout(report, review) == {'kind': 'camera_above_content', 'top_percent': 40}


def test_explicit_selection_wins_and_uncertain_or_multiple_findings_are_not_guessed():
    explicit = {'kind': 'full_frame', 'top_percent': None}
    report = {'compositions': [{'id': 'one', 'catalog_kind': 'camera_above_content', 'confidence': 'low'}]}
    review = {'layout': explicit, 'items': [{'target_type': 'compositions', 'target_id': 'one', 'decision': 'accepted'}]}
    assert suggested_layout(report, review) == explicit
    del review['layout']
    assert suggested_layout(report, review) is None
    report['compositions'][0]['confidence'] = 'high'
    report['compositions'].append({'id': 'two', 'catalog_kind': 'full_frame', 'confidence': 'high'})
    review['items'].append({'target_type': 'compositions', 'target_id': 'two', 'decision': 'accepted'})
    assert suggested_layout(report, review) is None


def test_preferred_composition_resolves_among_previously_accepted_findings():
    report = {'compositions': [
        {'id': 'one', 'catalog_kind': 'full_frame', 'confidence': 'high'},
        {'id': 'two', 'catalog_kind': 'camera_above_content', 'confidence': 'high'},
    ]}
    review = {'preferred_composition_id': 'two', 'items': [
        {'target_type': 'compositions', 'target_id': 'one', 'decision': 'accepted'},
        {'target_type': 'compositions', 'target_id': 'two', 'decision': 'accepted'},
    ]}
    assert suggested_layout(report, review) == {'kind': 'camera_above_content', 'top_percent': None}
    review['items'][1]['decision'] = 'rejected'
    assert suggested_layout(report, review) is None
    review['preferred_composition_id'] = 'missing'
    assert suggested_layout(report, review) is None


def test_missing_or_non_panel_regions_do_not_make_up_a_split():
    report = {'compositions': [{'id': 'one', 'catalog_kind': 'camera_below_content',
                                'confidence': 'medium', 'subject_regions': []}]}
    review = {'items': [{'target_type': 'compositions', 'target_id': 'one', 'decision': 'accepted'}]}
    assert suggested_layout(report, review) == {'kind': 'camera_below_content', 'top_percent': None}


def test_measured_boundary_applies_only_to_an_unambiguous_stacked_observation():
    report = {'compositions': [{'id': 'one', 'kind': 'stacked', 'catalog_kind': 'camera_above_content',
                                'confidence': 'high', 'subject_regions': []}]}
    review = {'items': [{'target_type': 'compositions', 'target_id': 'one', 'decision': 'accepted'}]}
    assert suggested_layout(report, review, {'top_percent': 42})['top_percent'] == 42
    report['compositions'][0]['kind'] = 'single_subject'
    assert suggested_layout(report, review, {'top_percent': 42})['top_percent'] is None


def test_legacy_pip_label_with_stacked_panels_and_clear_roles_uses_panel_geometry():
    report = {'compositions': [{'id': 'comp_pip', 'kind': 'picture_in_picture', 'confidence': 'high',
        'description': 'Stacked vertical layout with streamer webcam feed in the upper half and game footage in the lower half.',
        'subject_regions': [{'x': 0, 'y': 0, 'width': 1, 'height': .45},
                            {'x': 0, 'y': .45, 'width': 1, 'height': .55}]}]}
    review = {'items': [{'target_type': 'compositions', 'target_id': 'comp_pip', 'decision': 'accepted'}]}
    assert suggested_layout(report, review) == {'kind': 'camera_above_content', 'top_percent': 45}
    assert suggested_layout(report, review, {'top_percent': 29}) == {'kind': 'camera_above_content', 'top_percent': 29}
    review['items'][0]['correction'] = {'subject_regions': report['compositions'][0]['subject_regions']}
    assert suggested_layout(report, review, {'top_percent': 29})['top_percent'] == 45
    del review['items'][0]['correction']
    # A new model can explicitly repeat the same wrong PiP classification.
    report['compositions'][0]['catalog_kind'] = 'picture_in_picture'
    assert suggested_layout(report, review) == {'kind': 'camera_above_content', 'top_percent': 45}
    report['compositions'][0]['description'] = 'Two subjects on screen.'
    assert suggested_layout(report, review) is None


def test_gaming_stacked_mislabel_uses_measured_split_but_respects_human_choices():
    report = {'compositions': [{'id': 'game', 'kind': 'stacked',
        'catalog_kind': 'two_speakers_stacked', 'confidence': 'high',
        'description': 'A webcam view of a person in the upper half and gameplay in the lower half.',
        'subject_regions': []}]}
    review = {'items': []}
    boundary = {'top_percent': 29}
    expected = {'kind': 'camera_above_content', 'top_percent': 29}
    assert suggested_layout(report, review, boundary) is None
    assert suggested_layout(report, review, boundary, include_unreviewed=True) == expected
    review['items'].append({'target_type': 'compositions', 'target_id': 'game', 'decision': 'accepted'})
    assert suggested_layout(report, review, boundary) == expected
    review['items'][0]['correction'] = {'subject_regions': [
        {'x': 0, 'y': 0, 'width': 1, 'height': .35},
        {'x': 0, 'y': .35, 'width': 1, 'height': .65}]}
    assert suggested_layout(report, review, boundary)['top_percent'] == 35
    review['layout'] = {'kind': 'full_frame', 'top_percent': None}
    assert suggested_layout(report, review, boundary, include_unreviewed=True) == review['layout']
    del review['layout']
    review['items'][0]['decision'] = 'rejected'
    assert suggested_layout(report, review, boundary, include_unreviewed=True) is None
