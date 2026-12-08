from template_system.adapters import google_fonts


class Response:
    status_code = 200

    def __init__(self, data):
        self.data = data

    def iter_content(self, chunk_size):
        yield self.data

    def close(self):
        pass


def test_download_requires_exact_family_and_trusted_font_url(monkeypatch):
    from test_template_system_font_assets import make_sfnt
    calls = []
    font = make_sfnt()

    def get(url, **kwargs):
        calls.append((url, kwargs))
        if len(calls) == 1:
            return Response(b"@font-face { font-family: 'Bebas Neue'; src: url(https://fonts.gstatic.com/s/bebas/v1/font.ttf) format('truetype'); }")
        return Response(font)

    monkeypatch.setattr(google_fonts.requests, 'get', get)
    assert google_fonts.download_font('Bebas Neue') == (font, 'font/ttf', 'ttf')
    assert calls[1][0] == 'https://fonts.gstatic.com/s/bebas/v1/font.ttf'
    assert all(call[1]['allow_redirects'] is False for call in calls)


def test_rejects_wrong_family_and_untrusted_host(monkeypatch):
    for css in (
        b"@font-face { font-family: 'Other'; src: url(https://fonts.gstatic.com/s/font.ttf); }",
        b"@font-face { font-family: 'Bebas Neue'; src: url(https://evil.example/font.ttf); }",
    ):
        monkeypatch.setattr(google_fonts.requests, 'get', lambda *a, **k: Response(css))
        assert google_fonts.download_font('Bebas Neue') is None


def test_reviewed_font_is_saved_as_portable_template_asset(tmp_path, monkeypatch):
    from test_template_reference_drafts import _create_reviewable_job
    from test_template_system_font_assets import make_sfnt
    from template_system.reference_drafts import save_reviewed_reference_template
    from template_system.reviews import ReviewDecisionRequest, apply_review_decision
    from template_system.storage import LocalTemplateStorage

    payload = make_sfnt()
    monkeypatch.setattr(google_fonts, 'download_font_bounded', lambda family, **kwargs: (payload, 'font/ttf', 'ttf'))
    store, job, _ = _create_reviewable_job(tmp_path)
    apply_review_decision(store, job['id'], ReviewDecisionRequest(
        target_type='text_regions', target_id='caption-main', decision='accepted',
        correction={'typography': {'font_family': 'Bebas Neue'}}))
    library = LocalTemplateStorage(tmp_path / 'templates')
    template = save_reviewed_reference_template(store, library, job['id'])
    asset_id = template.recipe.captions.font_asset_id
    assert asset_id
    assert library.get_asset(template.id, asset_id)[1].read_bytes() == payload


def test_font_style_suffix_resolves_to_weighted_family(monkeypatch):
    from test_template_system_font_assets import make_sfnt
    calls = []
    def get(url, **kwargs):
        calls.append((url, kwargs))
        if len(calls) == 1:
            response = Response(b''); response.status_code = 400; return response
        if len(calls) == 2:
            return Response(b"@font-face { font-family: 'Montserrat'; font-weight: 900; src: url(https://fonts.gstatic.com/s/montserrat/font.ttf); }")
        return Response(make_sfnt())
    monkeypatch.setattr(google_fonts.requests, 'get', get)
    assert google_fonts.download_font('Montserrat Black') is not None
    assert calls[1][1]['params']['family'] == 'Montserrat:wght@900'


def test_bounded_lookup_does_not_block_save_or_start_multiple_workers(monkeypatch):
    import threading
    started = threading.Event()
    release = threading.Event()
    def blocked(_):
        started.set()
        release.wait(2)
        return None
    monkeypatch.setattr(google_fonts, 'download_font', blocked)
    try:
        assert google_fonts.download_font_bounded('Test', timeout=0.05) is None
        assert started.is_set()
        assert google_fonts.download_font_bounded('Test', timeout=0.05) is None
    finally:
        release.set()


def test_google_metadata_exact_label_maps_family_and_variant(monkeypatch):
    from template_system.adapters import google_fonts
    metadata = b'name: "Montserrat Subrayada"\nlicense: "OFL"\nfonts {\n  name: "Montserrat Subrayada"\n  style: "normal"\n  weight: 700\n  filename: "MontserratSubrayada-Bold.ttf"\n}\n'
    monkeypatch.setattr(google_fonts, '_read', lambda url, *a, **k: metadata if '/ofl/' in url else None)
    assert google_fonts.resolve_model_label('MontserratSubrayada-Bold') == {
        'family': 'Montserrat Subrayada', 'weight': 700, 'style': 'normal', 'license': 'OFL'}


def test_variable_font_metadata_resolves_known_weight_and_style(monkeypatch):
    metadata = b'''name: "Roboto"
license: "OFL"
fonts {
  style: "normal"
  weight: 400
  filename: "Roboto[wdth,wght].ttf"
}
fonts {
  style: "italic"
  weight: 400
  filename: "Roboto-Italic[wdth,wght].ttf"
}
axes {
  tag: "wght"
  min_value: 100.0
  max_value: 900.0
}
'''
    monkeypatch.setattr(google_fonts, '_read', lambda url, *a, **k: metadata if '/ofl/' in url else None)
    assert google_fonts.resolve_model_label('Roboto-Bold') == {
        'family': 'Roboto', 'weight': 700, 'style': 'normal', 'license': 'OFL'}
    assert google_fonts.resolve_model_label('Roboto-BlackItalic') == {
        'family': 'Roboto', 'weight': 900, 'style': 'italic', 'license': 'OFL'}
    without_italic = metadata.replace(b'style: "italic"', b'style: "normal"')
    monkeypatch.setattr(google_fonts, '_read', lambda url, *a, **k: without_italic if '/ofl/' in url else None)
    assert google_fonts.resolve_model_label('Roboto-BlackItalic') is None
    metadata = metadata.replace(b'max_value: 900.0', b'max_value: 600.0')
    monkeypatch.setattr(google_fonts, '_read', lambda url, *a, **k: metadata if '/ofl/' in url else None)
    assert google_fonts.resolve_model_label('Roboto-Bold') is None


def test_google_metadata_rejects_wrong_variant_and_conflicts(monkeypatch):
    from template_system.adapters import google_fonts
    metadata = b'name: "Montserrat Subrayada"\nlicense: "OFL"\nfonts {\n  style: "normal"\n  weight: 700\n  filename: "MontserratSubrayada-Regular.ttf"\n}\n'
    monkeypatch.setattr(google_fonts, '_read', lambda *a, **k: metadata)
    assert google_fonts.resolve_model_label('MontserratSubrayada-Bold') is None
    metadata = metadata.replace(b'Regular.ttf', b'Bold.ttf')
    monkeypatch.setattr(google_fonts, '_read', lambda url, *a, **k: metadata.replace(b'"OFL"', b'"APACHE2"') if '/apache/' in url else metadata if '/ofl/' in url else None)
    assert google_fonts.resolve_model_label('MontserratSubrayada-Bold') is None
    assert google_fonts.resolve_model_label('../../passwd') is None


def test_font_italic_weight_uses_exact_google_variant(monkeypatch):
    from test_template_system_font_assets import make_sfnt
    calls = []
    def get(url, **kwargs):
        calls.append((url, kwargs))
        if len(calls) == 1:
            response = Response(b''); response.status_code = 400; return response
        if len(calls) == 2:
            return Response(b"@font-face { font-family: 'Ubuntu'; font-weight: 700; font-style: italic; src: url(https://fonts.gstatic.com/s/ubuntu/font.ttf); }")
        return Response(make_sfnt())
    monkeypatch.setattr(google_fonts.requests, 'get', get)
    assert google_fonts.download_font('Ubuntu Bold Italic') is not None
    assert calls[1][1]['params']['family'] == 'Ubuntu:ital,wght@1,700'
